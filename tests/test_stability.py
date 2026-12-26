import pytest
from agents.coding_agent import CodingAgent
from agents.memory_agent import MemoryAgent
from memory.long_term import LongTermMemory


async def yes(_):
    return True


async def test_full_preview_preserves_bytes(tmp_path):
    prompts = []

    async def approve(prompt):
        prompts.append(prompt)
        return True

    path = tmp_path / "note"
    path.write_bytes(b"old\r\n")
    content = "   one\r\n\ttwo   "
    agent = CodingAgent(str(tmp_path), [], True, approve)
    await agent.write_file("note|||" + content)
    assert path.read_bytes() == content.encode()
    assert content in prompts[0] and "-old" in prompts[0] and "+   one" in prompts[0]


async def test_large_output_and_deadline(tmp_path):
    agent = CodingAgent(str(tmp_path), [], True, yes, timeout=0.5, output_limit=64)
    assert "truncated" in await agent.run_shell("yes hello")
    assert "timed out" in await agent.run_shell("sleep 5 & wait")


async def test_memory_delete_preview_and_recheck(tmp_path):
    store = LongTermMemory(str(tmp_path / "test.sqlite"))
    store.upsert("test", "answer", "blue")

    async def change(prompt):
        assert "blue" in prompt and "answer" in prompt
        store.upsert("test", "answer", "red")
        return True

    try:
        assert "cancel" in (await MemoryAgent(store).forget_fact("test | answer")).lower()
        await MemoryAgent(store, confirm_fn=change).forget_fact("test | answer")
        assert store.get("test", "answer").value == "red"
        assert await MemoryAgent(store, confirm_fn=yes).forget_fact("test | answer") == "Forgotten."
    finally:
        store.close()
