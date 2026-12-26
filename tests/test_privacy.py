import sqlite3
import pytest
from cryptography.fernet import InvalidToken
from brain.audit import Audit
from brain.recovery import snapshot, restore
from brain.undo import Undo
from brain.llm_router import LLMRouter
from config.settings import Secrets, get_config
from memory.long_term import LongTermMemory
from agents.memory_agent import MemoryAgent


def test_audit_tamper(tmp_path):
    a = Audit(tmp_path)
    a.log("attempt", "memory.remember_fact")
    a.log("returned")
    assert a.verify()
    a.db.execute("UPDATE events SET body='changed' WHERE id=1")
    assert not a.verify()


def test_backup_roundtrip(tmp_path):
    db = tmp_path / "facts.sqlite3"
    data = LongTermMemory(str(db))
    data.upsert("test", "key", "synthetic data")
    config = tmp_path / "config.yaml"
    config.write_text("test: true")
    archive = snapshot(db, config, tmp_path / "versions", "test" * 5)
    assert b"synthetic data" not in archive.read_bytes()
    target = tmp_path / "restore"
    with pytest.raises(InvalidToken):
        restore(archive, target, "wrong" * 5)
    restore(archive, target, "test" * 5)
    assert sqlite3.connect(target / db.name).execute("SELECT value FROM facts").fetchone() == (
        "synthetic data",
    )
    with pytest.raises(FileExistsError):
        restore(archive, target, "test" * 5)


async def test_undo_conflict(tmp_path):
    db = LongTermMemory(str(tmp_path / "facts.sqlite3"))
    agent = MemoryAgent(db)
    undo = Undo()
    undo.stack.append(undo.capture(agent, "remember_fact", "test | key | new"))
    await agent.remember_fact("test | key | new")
    db.upsert("test", "key", "other")
    with pytest.raises(ValueError):
        await undo.pop()
    assert db.get("test", "key").value == "other"


def test_remote_disabled():
    router = LLMRouter(get_config(), Secrets.model_construct())
    with pytest.raises(PermissionError):
        router.get("openai")
