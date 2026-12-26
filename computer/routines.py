"""Named sequences of direct commands. Store no page content, cookies or input fields."""

from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from computer.commands import parse
from computer.browser import SENSITIVE


class Routines:
    def __init__(self, path=Path("data/routines.sqlite3")):
        self.path = path

    def handle(self, goal):
        save = re.fullmatch(r"/save ([\w -]{1,48}) = (.+)", goal)
        run = re.fullmatch(r"(?:run routine|/routine) ([\w -]{1,48})", goal, re.I)
        remove = re.fullmatch(r"/forget routine ([\w -]{1,48})", goal)
        if not (save or run or remove or goal == "/routines"):
            return None, goal
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS routines(name TEXT PRIMARY KEY,source TEXT NOT NULL)"
            )
            if save:
                name, source = save[1].strip().casefold(), save[2]
                actions = parse(source)
                if not actions or not name:
                    raise ValueError("Expected an explicit computer command.")
                for item in actions:
                    if (
                        item.target == "browser"
                        and item.name == "click"
                        and not SENSITIVE.search(item.value)
                    ):
                        continue
                    if item.name in {
                        "type",
                        "fill",
                        "submit",
                        "press",
                        "click",
                        "connect",
                        "select",
                    }:
                        raise ValueError(
                            "Keep typing, desktop clicks and sensitive actions outside saved routines."
                        )
                    if item.name == "open" and (
                        urlsplit(item.value).query or urlsplit(item.value).fragment
                    ):
                        raise ValueError("Save only URLs without query strings or fragments.")
                with db:
                    cur = db.execute("INSERT OR IGNORE INTO routines VALUES(?,?)", (name, source))
                return (
                    "Saved routine " + name + "." if cur.rowcount else "Name already in use."
                ), None
            if run:
                row = db.execute(
                    "SELECT source FROM routines WHERE name=?", (run[1].strip().casefold(),)
                ).fetchone()
                if not row:
                    return "No such routine.", None
                return None, row[0]
            if remove:
                with db:
                    cur = db.execute(
                        "DELETE FROM routines WHERE name=?", (remove[1].strip().casefold(),)
                    )
                return ("Removed routine." if cur.rowcount else "No such routine."), None
            return "\n".join(
                f"{n} = {v}" for n, v in db.execute("SELECT * FROM routines ORDER BY name")
            ) or "No routines saved.", None
        finally:
            db.close()
