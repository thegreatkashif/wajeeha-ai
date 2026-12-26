"""Explicit local workflows with checkpoints. Never replay an uncertain write."""

import asyncio
from pathlib import Path
import sqlite3
import hashlib
from brain.registry import Tier
from brain.planner import Plan


async def run_file(brain, source: Path, db: Path, seconds: int):
    raw = source.read_bytes()
    key = hashlib.sha256(raw).hexdigest()
    plan = Plan.model_validate_json(raw)
    if not 1 <= len(plan.steps) <= 12:
        raise ValueError("Use 1 to 12 steps")
    tiers = [brain.registry.tier(s.agent, s.tool) for s in plan.steps]
    store = sqlite3.connect(db)
    store.execute(
        "CREATE TABLE IF NOT EXISTS checkpoints (id TEXT PRIMARY KEY, idx INTEGER, busy INTEGER)"
    )
    with store:
        store.execute("INSERT OR IGNORE INTO checkpoints VALUES(?,0,0)", (key,))
    try:
        pos, busy = store.execute("SELECT idx,busy FROM checkpoints WHERE id=?", (key,)).fetchone()
        if busy:
            raise RuntimeError(
                "Uncertain side effect. Inspect the result before creating a revised plan."
            )
        if pos >= len(plan.steps):
            return "Already complete."
        preview = "\n".join(f"{s.agent}.{s.tool} {s.instruction!r}" for s in plan.steps[pos:])
        if not await brain._confirm_plan(f"Execute remaining workflow steps?\n{preview}"):
            return "Cancelled."
        output = []
        async with asyncio.timeout(seconds):
            while pos < len(plan.steps):
                end = pos + 1
                write = tiers[pos] != Tier.READ_ONLY
                if write:
                    with store:
                        if not store.execute(
                            "UPDATE checkpoints SET busy=1 WHERE id=? AND idx=? AND busy=0",
                            (key, pos),
                        ).rowcount:
                            raise RuntimeError("Concurrent modification")
                else:
                    while end < min(pos + 3, len(plan.steps)) and tiers[end] == Tier.READ_ONLY:
                        end += 1
                batch = plan.steps[pos:end]
                results = await asyncio.gather(
                    *(brain._execute_plan(Plan(goal=plan.goal, steps=[s])) for s in batch)
                )
                output.extend(results)
                if any(s._error for s in batch):
                    break
                with store:
                    if not store.execute(
                        "UPDATE checkpoints SET idx=?,busy=0 WHERE id=? AND idx=?", (end, key, pos)
                    ).rowcount:
                        raise RuntimeError("Workflow advanced in another session")
                pos = end
        return "\n".join(output)
    finally:
        store.close()
