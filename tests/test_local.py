from datetime import datetime
from agents.organizer import Organizer
from agents.documents import Documents
from brain.local_plan import local_plan


async def test_schedule_and_restart(tmp_path):
    path = tmp_path / "items.sqlite3"
    store = Organizer(path, "America/New_York")
    await store.add("reminder | check in | 2026-03-07T09:00 | daily")
    store.db.close()
    store = Organizer(path, "America/New_York")
    now = store.date("2026-03-07T09:05")
    item = store.due(now)[0]
    store.delivered(item, now)
    assert datetime.fromtimestamp(store.rows()[0]["due"], store.zone).hour == 9
    assert store.rows()[0]["due"] - item["due"] == 23 * 3600
    await store.reschedule("1 | +30")
    assert len(store.rows()) == 1


async def test_budget_and_habits(tmp_path):
    store = Organizer(tmp_path / "a.sqlite3", "UTC")
    await store.add("budget | food | 10")
    await store.add("expense | dinner | 12.95 | | food")
    await store.add("habit | walk")
    await store.finish("3")
    await store.finish("3")
    result = await store.briefing("")
    assert "1 day streak" in result and "over budget" in result


async def test_citations_and_exclusions(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    path = root / "note.md"
    path.write_text("orchids")
    (root / ".env").write_text("orchids")
    (root / "link.md").symlink_to(tmp_path / "outside")
    search = Documents(root, tmp_path / "index.sqlite3")
    assert await search.search("orchids") == "[note.md:L1] orchids"
    path.write_text("roses")
    assert "No local matches" in await search.search("orchids")
    path.unlink()
    assert "No local matches" in await search.search("roses")


def test_fast_paths():
    plan = local_plan("Remind me in 2 hours to stretch", {"organizer"})
    assert plan.steps[0].instruction == "reminder | stretch | +120"
    assert local_plan("Add a task hello", {}) is None


async def test_workflow_no_replay(tmp_path, monkeypatch):
    from cli import _build_orchestrator
    from brain.workflow import run_file

    monkeypatch.chdir(tmp_path)

    async def approve(_):
        return True

    brain = await _build_orchestrator(confirm_plan=approve)
    plan = tmp_path / "a.json"
    plan.write_text(
        '{"goal":"save","steps":[{"agent":"organizer","tool":"add","instruction":"task | hello"}]}'
    )
    db = tmp_path / "state.sqlite3"
    assert "Saved task" in await run_file(brain, plan, db, 5)
    assert "Already complete" in await run_file(brain, plan, db, 5)


async def test_memory_pin_and_search(tmp_path):
    from memory.long_term import LongTermMemory
    from agents.memory_agent import MemoryAgent

    store = LongTermMemory(str(tmp_path / "memory.sqlite3"))
    agent = MemoryAgent(store)
    await agent.remember_fact("test | sample | demo")
    await agent.pin("test | sample | yes")
    assert "demo" in await agent.search_facts("sample")
    assert store.metadata(store.all()[0].id)["pinned"]
