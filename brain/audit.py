"""Metadata-only local event chain. The same OS account remains trusted."""

import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import time


class Audit:
    def __init__(self, root: Path):
        root.mkdir(mode=0o700, exist_ok=True, parents=True)
        key = root / "audit.key"
        if not key.exists():
            with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                f.write(os.urandom(32))
        self.key = key.read_bytes()
        self.db = sqlite3.connect(root / "audit.sqlite3")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, body TEXT, tag TEXT)"
        )

    def _tag(self, previous, body):
        return hmac.new(self.key, (previous + body).encode(), hashlib.sha256).hexdigest()

    def log(self, event: str, tool: str = ""):
        body = json.dumps([time.time_ns(), event, tool])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT tag FROM events ORDER BY id DESC LIMIT 1").fetchone()
            self.db.execute(
                "INSERT INTO events(body,tag) VALUES(?,?)",
                (body, self._tag(row[0] if row else "", body)),
            )

    def verify(self):
        prev = ""
        for body, tag in self.db.execute("SELECT body,tag FROM events ORDER BY id"):
            if not hmac.compare_digest(self._tag(prev, body), tag):
                return False
            prev = tag
        return True
