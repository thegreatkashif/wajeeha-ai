"""A deterministic, no-network end-to-end demonstration of orchestration."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agents.memory_agent import MemoryAgent
from brain.llm_router import LLMResponse, LLMRouter
from brain.orchestrator import Orchestrator
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory
from memory.semantic import DisabledSemanticMemory


class _ScriptedPlannerBackend(LLMRouter):
    """Predictable fixture, not a language model."""

    def __init__(self):
        self._plans = iter([
            {"goal": "greeting", "direct_response": "Hello! I'm Wajeeha.", "steps": []},
            {"goal": "remember", "steps": [{"agent": "memory", "tool": "remember_fact", "instruction": "demo | favorite_color | blue"}]},
            {"goal": "recall", "steps": [{"agent": "memory", "tool": "recall_fact", "instruction": "demo | favorite_color"}]},
        ])

    async def complete(self, **_kwargs):
        return LLMResponse(json.dumps(next(self._plans)), "demo", "scripted-fixture")


async def run_demo() -> list[tuple[str, str]]:
    """Only synthetic data, one temporary SQLite file, no network, model or devices."""
    with TemporaryDirectory(prefix="wajeeha-demo-") as directory:
        db = LongTermMemory(str(Path(directory) / "facts.sqlite3"))
        try:
            orch = Orchestrator(_ScriptedPlannerBackend(), ShortTermMemory(), db, DisabledSemanticMemory(), [MemoryAgent(db)])
            output = []
            for prompt in ("Hello", "Remember demo favorite color blue", "What is the demo favorite color?"):
                output.append((prompt, await orch.handle_goal(prompt)))
            fact = db.get("demo", "favorite_color")
            assert fact and fact.value == "blue"
            return output
        finally:
            db.close()
