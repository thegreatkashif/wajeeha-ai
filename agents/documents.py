"""Workspace-only incremental search with citations and optional local vectors."""

import hashlib
import math
from pathlib import Path
import re
import sqlite3
import zipfile
from xml.etree import ElementTree

from agents.base_agent import BaseAgent

TEXT = {".txt", ".md", ".py", ".js", ".ts", ".rst", ".csv", ".json", ".html", ".go", ".rs"}


def extract(path):
    ext = path.suffix.lower()
    if ext in TEXT:
        return path.read_text(errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages[:100])
    pattern = {
        ".docx": "word/document.xml",
        ".pptx": "ppt/slides/slide",
        ".xlsx": "xl/sharedStrings.xml",
    }.get(ext)
    if not pattern:
        return ""
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 10000000:
            raise ValueError("Oversized office file")
        return "\n".join(
            " ".join(ElementTree.fromstring(z.read(name)).itertext())
            for name in sorted(z.namelist())
            if name.startswith(pattern) and name.endswith(".xml")
        )


def vector(text):
    values = [0] * 256
    for term in re.findall(r"\w+", text.casefold()):
        index = hashlib.sha256(term.encode()).digest()[0]
        values[index] += 1
    length = math.sqrt(sum(n * n for n in values)) or 1
    return [n / length for n in values]


class Documents(BaseAgent):
    name = "documents"
    description = "Search public-to-the-assistant workspace files with local citations."

    def __init__(self, root: Path, db: Path, embed=vector):
        self.root = root.resolve()
        self.embed = embed
        self.db = sqlite3.connect(db)
        self.db.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED,stamp UNINDEXED,line UNINDEXED,body)"
        )
        super().__init__()

    def register_tools(self):
        self.add_tool(
            "search", "Plain search terms. Results contain file and line citations.", self.search
        )

    def index(self):
        known = dict(self.db.execute("SELECT DISTINCT path,stamp FROM chunks"))
        with self.db:
            for path in self.root.rglob("*"):
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or not path.resolve().is_relative_to(self.root)
                ):
                    continue
                rel = path.relative_to(self.root)
                if any(
                    p.startswith(".") or p in {"node_modules", "voice_samples", "data", "logs"}
                    for p in rel.parts
                ):
                    continue
                if path.suffix.lower() not in TEXT | {".docx", ".pptx", ".xlsx", ".pdf"}:
                    continue
                stat = path.stat()
                key = str(rel)
                stamp = f"{stat.st_mtime_ns}-{stat.st_size}"
                if stat.st_size > 5_000_000:
                    continue
                if known.pop(key, None) == stamp:
                    continue
                self.db.execute("DELETE FROM chunks WHERE path=?", (key,))
                try:
                    lines = extract(path)[:500000].splitlines()
                except (
                    ImportError,
                    ValueError,
                    OSError,
                    zipfile.BadZipFile,
                    ElementTree.ParseError,
                ):
                    continue
                for i in range(0, len(lines), 25):
                    self.db.execute(
                        "INSERT INTO chunks VALUES(?,?,?,?)",
                        (key, stamp, i + 1, "\n".join(lines[i : i + 25])[:8000]),
                    )
            self.db.executemany("DELETE FROM chunks WHERE path=?", [(k,) for k in known])

    async def search(self, instruction):
        terms = re.findall(r"\w+", instruction)[:16]
        if not terms:
            return "Enter search terms."
        self.index()
        query = " OR ".join(f'"{word}"' for word in terms)
        target = self.embed(instruction)
        rows = self.db.execute(
            "SELECT path,line,body,bm25(chunks) FROM chunks WHERE chunks MATCH ? ORDER BY rank LIMIT 40",
            (query,),
        ).fetchall()
        scored = []
        for rank, (path, line, body, _) in enumerate(rows):
            sim = sum(a * b for a, b in zip(target, self.embed(body)))
            scored.append((sim + 1 / (rank + 1), f"[{path}:L{line}] {body[:600]}"))
        return "\n".join(t for _, t in sorted(scored, reverse=True)[:5]) or "No local matches."
