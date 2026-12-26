"""Session-local undo with conflict checks. No raw data enters audit logs."""

from agents.coding_agent import CodingAgent
from agents.memory_agent import MemoryAgent, _parse_parts


class Undo:
    def __init__(self):
        self.stack = []

    def capture(self, agent, tool, instruction):
        if isinstance(agent, CodingAgent) and tool == "write_file" and "|||" in instruction:
            name, text = instruction.split("|||", 1)
            path = agent._resolve(name)
            old = path.read_bytes() if path.exists() else None

            async def undo_file():
                if (
                    agent._resolve(name) != path
                    or not path.is_file()
                    or path.read_bytes() != text.encode()
                ):
                    raise ValueError("File has changed since this edit")
                if old is None:
                    path.unlink()
                else:
                    path.write_bytes(old)

            return undo_file
        if isinstance(agent, MemoryAgent) and tool in {"remember_fact", "forget_fact"}:
            parts = _parse_parts(instruction, 3 if tool == "remember_fact" else 2)
            if not parts:
                return None
            category, key = parts[:2]
            store = agent._long_term
            fact = store.get(category, key)

            async def undo_fact():
                with store._conn:
                    store._conn.execute("BEGIN IMMEDIATE")
                    current = store.get(category, key)
                    if (current.value if current else None) != (
                        parts[2] if len(parts) == 3 else None
                    ):
                        raise ValueError("Fact has changed since this edit")
                    if fact:
                        store.upsert(category, key, fact.value)
                    elif current:
                        store.delete_current(current)

            return undo_fact
        return None

    async def pop(self):
        if not self.stack:
            return "No reversible changes this session."
        await self.stack[-1]()
        self.stack.pop()
        return "Last change undone."
