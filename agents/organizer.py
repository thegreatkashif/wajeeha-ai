"""Private, timezone-aware productivity store. Monetary amounts use integer cents."""

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo

from agents.base_agent import BaseAgent

KINDS = {"task", "event", "reminder", "habit", "expense", "budget", "draft", "project"}


class Organizer(BaseAgent):
    name = "organizer"
    description = "Local tasks, events, reminders, projects, daily habits, budgets, expenses and unsent drafts."

    def __init__(self, path: Path, zone: str | None):
        path.parent.mkdir(parents=True, exist_ok=True)
        if zone:
            self.zone = ZoneInfo(zone)
        elif Path("/etc/localtime").is_file():
            with open("/etc/localtime", "rb") as handle:
                self.zone = ZoneInfo.from_file(handle)
        else:
            self.zone = ZoneInfo("UTC")
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY, kind TEXT, label TEXT, group_name TEXT,
                amount INTEGER, due REAL, repeat TEXT, done INTEGER DEFAULT 0, created REAL
            );
            CREATE TABLE IF NOT EXISTS checkins (
                item INTEGER, day TEXT, PRIMARY KEY(item,day)
            );
            CREATE INDEX IF NOT EXISTS due_items ON items(done,due);
        """)
        super().__init__()

    def register_tools(self):
        self.add_tool(
            "add",
            "kind | title | ISO local datetime or +minutes | once/daily/weekly | category/project. For expense/budget use decimal amount instead of datetime. Kinds task,event,reminder,habit,project,expense,budget,draft. Drafts never send.",
            self.add,
            True,
        )
        self.add_tool("show", "Kind or all. Includes item IDs and due times.", self.show)
        self.add_tool(
            "finish", "Numeric item ID to complete or log a habit today.", self.finish, True
        )
        self.add_tool(
            "reschedule", "ID | ISO datetime or +minutes for snooze.", self.reschedule, True
        )
        self.add_tool(
            "briefing",
            "Summarize tasks, due reminders, habits and spending. Empty input.",
            self.briefing,
        )

    def date(self, value):
        if value.startswith("+") and value[1:].isdigit():
            return time.time() + int(value[1:]) * 60
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.zone)
            if datetime.fromtimestamp(dt.timestamp(), self.zone) != dt:
                raise ValueError("Nonexistent local time")
        return dt.timestamp()

    async def add(self, instruction):
        fields = [s.strip() for s in instruction.split("|")]
        if not 2 <= len(fields) <= 5:
            raise ValueError("Expected kind and title")
        kind, label, when, repeat, group = (fields + [""] * 5)[:5]
        repeat = repeat or "once"
        if (
            kind not in KINDS
            or not label
            or len(label) > 2000
            or repeat not in {"once", "daily", "weekly"}
        ):
            raise ValueError("Invalid item")
        amount = due = None
        if kind in {"expense", "budget"}:
            cents = Decimal(when) * 100
            if not cents.is_finite() or not 0 < cents <= 10**14 or cents != int(cents):
                raise ValueError("Enter a positive amount with up to two decimals")
            amount = int(cents)
            if kind == "budget" and not group:
                group = label
        elif when:
            due = self.date(when)
        elif kind in {"event", "reminder"} or repeat != "once":
            raise ValueError("A date is required")
        with self.db:
            row = self.db.execute(
                "INSERT INTO items(kind,label,group_name,amount,due,repeat,created) VALUES(?,?,?,?,?,?,?)",
                (kind, label, group, amount, due, repeat, time.time()),
            )
        return f"Saved {kind} #{row.lastrowid}."

    def rows(self, kind="all"):
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM items WHERE done=0 AND (kind=? OR ?='all') ORDER BY due IS NULL,due,id DESC LIMIT 200",
                (kind, kind),
            )
        ]

    async def show(self, instruction):
        lines = []
        for row in self.rows(instruction.strip() or "all"):
            details = ""
            if row["due"] is not None:
                details = datetime.fromtimestamp(row["due"], self.zone).isoformat()
            if row["amount"] is not None:
                details = f"{row['amount'] / 100:.2f}"
            if row["kind"] == "habit":
                days = {
                    r[0]
                    for r in self.db.execute("SELECT day FROM checkins WHERE item=?", (row["id"],))
                }
                day = datetime.now(self.zone).date()
                if str(day) not in days:
                    day -= timedelta(days=1)
                streak = 0
                while str(day) in days:
                    streak += 1
                    day -= timedelta(days=1)
                details = f"{streak} day streak"
            lines.append(
                f"#{row['id']} {row['kind']} {row['label']} {row['group_name']} {details}".strip()
            )
        return "\n".join(lines) or "No open items."

    async def finish(self, instruction):
        key = int(instruction)
        with self.db:
            row = self.db.execute("SELECT * FROM items WHERE id=? AND done=0", (key,)).fetchone()
            if not row or row["kind"] in {"expense", "budget"}:
                raise ValueError("Choose an open nonfinancial item")
            if row["kind"] == "habit":
                self.db.execute(
                    "INSERT OR IGNORE INTO checkins VALUES(?,?)",
                    (key, str(datetime.now(self.zone).date())),
                )
                return "Habit checked in."
            self.db.execute("UPDATE items SET done=1 WHERE id=?", (key,))
        return f"Completed #{key}."

    async def reschedule(self, instruction):
        key, when = instruction.split("|", 1)
        with self.db:
            cur = self.db.execute(
                "UPDATE items SET due=?,done=0 WHERE id=? AND kind IN ('reminder','task','event')",
                (self.date(when.strip()), int(key)),
            )
            if not cur.rowcount:
                raise ValueError("Unknown scheduled item")
        return f"Rescheduled #{int(key)}."

    def due(self, now):
        return self.db.execute(
            "SELECT * FROM items WHERE done=0 AND due<=? ORDER BY due LIMIT 10", (now,)
        ).fetchall()

    def delivered(self, row, now):
        next_due = None
        if row["repeat"] != "once":
            dt = datetime.fromtimestamp(row["due"], self.zone)
            interval = timedelta(days=7 if row["repeat"] == "weekly" else 1)
            local = datetime.fromtimestamp(now, self.zone)
            dt += interval * max(1, (local - dt) // interval)
            if dt.timestamp() <= now:
                dt += interval
            next_due = dt.timestamp()
        with self.db:
            self.db.execute(
                "UPDATE items SET due=?,done=? WHERE id=? AND due=?",
                (
                    next_due,
                    int(next_due is None and row["kind"] == "reminder"),
                    row["id"],
                    row["due"],
                ),
            )

    async def briefing(self, instruction):
        now = datetime.now(self.zone)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
        lines = [f"{now:%A %d %B}"]
        for kind in ["task", "event", "reminder", "habit"]:
            if self.rows(kind):
                lines.append(await self.show(kind))
        budgets = {}
        for r in self.db.execute(
            "SELECT group_name,amount FROM items WHERE kind='budget' ORDER BY id"
        ):
            budgets[r[0]] = r[1]
        for group, total in self.db.execute(
            "SELECT group_name,sum(amount) FROM items WHERE kind='expense' AND created>=? GROUP BY group_name",
            (start,),
        ):
            budget = budgets.get(group)
            line = f"{group or 'General'} spent {total / 100:.2f}"
            if budget:
                line += f" of {budget / 100:.2f}" + (" over budget" if total > budget else "")
            lines.append(line)
        return "\n".join(lines)[:8000]
