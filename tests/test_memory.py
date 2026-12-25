import tempfile
from pathlib import Path

from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory


def test_short_term_rolls_window():
    stm = ShortTermMemory(max_turns=3)
    for i in range(5):
        stm.add_user(f"msg {i}")
    turns = stm.as_list()
    assert len(turns) == 3
    assert turns[0].content == "msg 2"
    assert turns[-1].content == "msg 4"


def test_short_term_as_llm_messages_shape():
    stm = ShortTermMemory(max_turns=10)
    stm.add_user("hello")
    stm.add_assistant("hi there")
    messages = stm.as_llm_messages()
    assert messages == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]


def test_long_term_upsert_and_get():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "test.sqlite3")
        ltm = LongTermMemory(db_path)
        ltm.upsert("device", "wifi_adapter", "TP-Link Archer T3U")
        fact = ltm.get("device", "wifi_adapter")
        assert fact is not None
        assert fact.value == "TP-Link Archer T3U"

        # upsert again should update, not duplicate
        ltm.upsert("device", "wifi_adapter", "TP-Link Archer T4U")
        fact = ltm.get("device", "wifi_adapter")
        assert fact.value == "TP-Link Archer T4U"
        assert len(ltm.list_by_category("device")) == 1
        ltm.close()


def test_long_term_delete():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "test.sqlite3")
        ltm = LongTermMemory(db_path)
        ltm.upsert("preference", "theme", "dark")
        assert ltm.delete("preference", "theme") is True
        assert ltm.get("preference", "theme") is None
        ltm.close()

def test_short_term_message_limit_zero():
    stm = ShortTermMemory()
    stm.add_user("synthetic first turn")
    stm.add_assistant("synthetic response")
    assert stm.as_llm_messages(limit=0) == []
    assert stm.as_llm_messages(limit=1) == [
        {"role": "assistant", "content": "synthetic response"}
    ]


def test_short_term_message_negative_limit_rejected():
    stm = ShortTermMemory()
    stm.add_user("synthetic first turn")
    try:
        stm.as_llm_messages(limit=-1)
    except ValueError:
        pass
    else:
        raise AssertionError("negative message limit must be rejected")


def test_memory_agent_preserves_literal_pipe_in_fact():
    import asyncio

    from agents.memory_agent import MemoryAgent

    async def exercise(ltm):
        agent = MemoryAgent(ltm)
        assert await agent.run_tool(
            "remember_fact", "project | sample | red | blue"
        ) == "Remembered: project.sample = red | blue"
        assert await agent.run_tool("recall_fact", "project | sample") == (
            "project.sample = red | blue"
        )

    with tempfile.TemporaryDirectory() as tmp:
        ltm = LongTermMemory(str(Path(tmp) / "test.sqlite3"))
        try:
            asyncio.run(exercise(ltm))
        finally:
            ltm.close()


def test_memory_agent_rejects_missing_category_or_key():
    import asyncio

    from agents.memory_agent import MemoryAgent

    async def exercise(ltm):
        agent = MemoryAgent(ltm)
        for instruction in (" | sample | red", "project | | red"):
            response = await agent.run_tool("remember_fact", instruction)
            assert response.startswith("remember_fact expects")
        assert ltm.all() == []

    with tempfile.TemporaryDirectory() as tmp:
        ltm = LongTermMemory(str(Path(tmp) / "test.sqlite3"))
        try:
            asyncio.run(exercise(ltm))
        finally:
            ltm.close()
