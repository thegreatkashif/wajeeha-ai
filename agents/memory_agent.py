from __future__ import annotations

from typing import Awaitable, Callable
from agents.base_agent import BaseAgent
from memory.long_term import LongTermMemory


def _parse_parts(instruction: str, n: int) -> list[str] | None:
    """Split an instruction into exactly n parts. Small local models don't
    always follow the '<category> | <key>' format exactly, so accept a
    couple of reasonable variants before giving up:
      'user | name'   (preferred)
      'user.name'     (dot-separated)
      'user name'     (whitespace, only when n == 2 and there's no other separator)
    """
    text = instruction.strip()
    if "|" in text:
        # The third field is free-form data, not another delimiter-separated key.
        # Recall and forget still require exactly two fields.
        parts = [p.strip() for p in (text.split("|", 2) if n == 3 else text.split("|"))]
    elif "." in text and text.count(".") == n - 1:
        parts = [p.strip() for p in text.split(".")]
    elif n == 2 and len(text.split()) == 2:
        parts = text.split()
    else:
        return None
    return parts if len(parts) == n and parts[0] and parts[1] else None


class MemoryAgent(BaseAgent):
    """Lets the assistant explicitly save, recall, and list durable facts
    about the user's world (devices, servers, preferences, projects,
    schedules) — the structured long-term memory store, as opposed to
    short-term chat history or fuzzy semantic search."""

    name = "memory"
    description = "Remembers and recalls durable facts (devices, servers, preferences, projects)."

    def __init__(
        self, long_term: LongTermMemory, confirm_fn: Callable[[str], Awaitable[bool]] | None = None
    ) -> None:
        self._confirm = confirm_fn
        self._long_term = long_term
        super().__init__()

    def register_tools(self) -> None:
        self.add_tool(
            "search_facts", "Search category, key or value by substring.", self.search_facts
        )
        self.add_tool("pin", "category | key | yes or no", self.pin, True)
        self.add_tool(
            "remember_fact",
            "Save a fact. Instruction: '<category> | <key> | <value>', "
            "e.g. 'device | wifi_adapter | TP-Link Archer T3U'.",
            self.remember_fact,
            destructive=True,
        )
        self.add_tool(
            "recall_fact",
            "Look up a fact. Instruction: '<category> | <key>', e.g. 'device | wifi_adapter'.",
            self.recall_fact,
        )
        self.add_tool(
            "list_facts",
            "List all facts in a category. Instruction: category name, e.g. 'device'.",
            self.list_facts,
        )
        self.add_tool(
            "forget_fact",
            "Delete a fact. Instruction: '<category> | <key>'.",
            self.forget_fact,
            destructive=True,
        )

    async def search_facts(self, instruction: str) -> str:
        query = instruction.strip().casefold()
        matches = []
        for fact in self._long_term.all():
            if query not in f"{fact.category} {fact.key} {fact.value}".casefold():
                continue
            meta = self._long_term.metadata(fact.id)
            matches.append(
                (
                    meta["pinned"],
                    f"{fact.category}.{fact.key} = {fact.value} ({fact.updated_at.isoformat()}, {meta['source']}, confidence {meta['confidence']})",
                )
            )
        return (
            "\n".join(row for _, row in sorted(matches, key=lambda row: -row[0])[:30])
            or "No matching facts."
        )

    async def pin(self, instruction: str) -> str:
        parts = _parse_parts(instruction, 3)
        if not parts or parts[2] not in {"yes", "no"}:
            raise ValueError("Expected category | key | yes or no")
        fact = self._long_term.get(parts[0], parts[1])
        if fact is None:
            return "No such fact stored."
        self._long_term.pin(fact.id, parts[2] == "yes")
        return "Pin updated."

    async def remember_fact(self, instruction: str) -> str:
        parts = _parse_parts(instruction, 3)
        if parts is None:
            return "remember_fact expects '<category> | <key> | <value>'"
        category, key, value = parts
        fact = self._long_term.upsert(category, key, value)
        return f"Remembered: {fact.category}.{fact.key} = {fact.value}"

    async def recall_fact(self, instruction: str) -> str:
        parts = _parse_parts(instruction, 2)
        if parts is None:
            return "recall_fact expects '<category> | <key>'"
        category, key = parts
        fact = self._long_term.get(category, key)
        return f"{fact.category}.{fact.key} = {fact.value}" if fact else "No such fact stored."

    async def list_facts(self, instruction: str) -> str:
        category = instruction.strip()
        facts = self._long_term.list_by_category(category)
        if not facts:
            return f"No facts stored under '{category}'."
        return "\n".join(f"- {f.key} = {f.value}" for f in facts)

    async def forget_fact(self, instruction: str) -> str:
        parts = _parse_parts(instruction, 2)
        if parts is None:
            return "forget_fact expects '<category> | <key>'"
        category, key = parts
        fact = self._long_term.get(category, key)
        if fact is None:
            return "No such fact was stored."
        if not self._confirm or not await self._confirm(
            f"Forget {category!r}.{key!r} = {fact.value!r}?"
        ):
            return "Deletion cancelled."
        return (
            "Forgotten."
            if self._long_term.delete_current(fact)
            else "Deletion cancelled. Fact changed."
        )
