import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agents.memory_agent import MemoryAgent
from brain.orchestrator import Orchestrator
from brain.preferences import guidance
from memory.learning import Learner, features
from memory.long_term import LongTermMemory
from memory.semantic import DisabledSemanticMemory
from memory.short_term import ShortTermMemory
from voice import bilingual as b, studio_voice as v


def test_gradient_feedback_persistence_and_reset(tmp_path):
    path = tmp_path / "owner.sqlite3"
    db = sqlite3.connect(path)
    model = Learner(db)
    goal = "Explain photosynthesis"
    assert not model.predict(goal)
    for _ in range(8):
        model.observe(goal)
    assert model.predict(goal)["language"] == "English"
    model.observe("in Urdu")
    model.observe("make it shorter")
    model.observe("say it calmly")
    assert model.state() == (1, 11, 3)
    db.close()
    assert b"photosynthesis" not in path.read_bytes()
    db = sqlite3.connect(path)
    model = Learner(db)
    expected = {"length": "short", "delivery": "Calm", "language": "Urdu"}
    assert model.predict("What is photosynthesis?") == expected
    assert not model.predict("What is geometry?")
    model.control("off")
    model.observe("Explain photosynthesis")
    assert model.predict(goal) == {} and model.state() == (0, 11, 3)
    model.control("on")
    assert model.predict(goal) == expected
    model.observe(goal)
    model.observe("تفصیل سے بتاؤ")
    assert model.predict(goal)["length"] == "detailed"
    model.control("reset")
    assert model.state() == (1, 0, 0)
    assert not model.predict(goal)
    db.close()


async def test_owner_chat_learns_without_tool_or_private_history(tmp_path):
    store = LongTermMemory(str(tmp_path / "learn.db"))
    prompts = []

    async def stream(goal, history, **kwargs):
        prompts.append(kwargs)
        yield "A short explanation."

    def create():
        return Orchestrator(
            SimpleNamespace(get=lambda: SimpleNamespace(stream_reply=stream)),
            ShortTermMemory(),
            store,
            DisabledSemanticMemory(),
            [MemoryAgent(store)],
        )

    brain = create()

    async def ask(goal):
        return await brain.handle_goal(goal, on_token=Mock(), native_chat=True)

    await brain.handle_goal("Explain the ocean", on_token=Mock())
    assert brain.learning().state() == (1, 0, 0)
    prompts.clear()
    await ask("my name is Sara")
    await ask("/memory")
    await ask("hello")
    assert brain.learning().state() == (1, 0, 0)
    await ask("Explain gravity")
    assert await ask("say it gently") == "A short explanation."
    assert len(prompts) == 1
    await ask("اردو میں بتاؤ")
    await ask("Too long")
    brain = create()
    await ask("What is gravity?")
    assert "Urdu" in prompts[-1]["preferences"] and "short" in prompts[-1]["preferences"]
    assert brain.learning().predict("Explain gravity")["delivery"] == "Caring"
    store.upsert("user", "length", "detailed")
    assert "detailed" in guidance(store, {"length": "short"})
    assert "short" in guidance(store, {"length": "detailed"}, "short")
    assert not any("Sara" in str(p) for p in prompts)
    store.close()


def test_urdu_features_and_voice_selection():
    assert features("کشش ثقل کیا ہے؟") == features("کشش ثقل")
    clips = [
        b.Example(style, words, b"x" * size)
        for style, words, size in [
            ("Natural", "today", 900),
            ("Happy", "Good morning", 2700),
            ("Happy", "Hello", 990),
            ("Happy", "سلام", 1400),
            ("Caring", "Hello", 910),
        ]
    ]
    token = b.suggested_style.set("Caring")
    try:
        assert b.choose(clips, "Hello").emotion == "Caring"
        assert b.choose(clips, "Good morning") == clips[2]
        assert b.choose(clips, "صبح بخیر") == clips[3]
        override = b.turn_style.set("Natural")
        try:
            assert b.choose(clips, "Good morning") == clips[0]
        finally:
            b.turn_style.reset(override)
    finally:
        b.suggested_style.reset(token)


def test_accept_short_complete_take_and_reject_silence():
    np = pytest.importorskip("numpy")
    pcm = (np.sin(np.arange(v.RATE * 3) * 0.05) * 8000).astype("<i2")
    pcm[: v.RATE // 2] = 0
    assert v.prepare(pcm.tobytes())
    for bad in (pcm[:-1].tobytes(), bytes(v.RATE * 6)):
        with pytest.raises(ValueError):
            v.prepare(bad)


@pytest.mark.parametrize(
    "opening,rest",
    [
        ("Once the water starts boiling,", " turn down the heat."),
        ("جب پانی ابلنے لگ جائے،", " آنچ کم کر دیں۔"),
    ],
)
async def test_early_clause_starts_while_answer_is_streaming(opening, rest):
    import asyncio
    from voice.reply import Reply

    played = []
    reply = Reply(Mock(), played.append, Mock())
    reply.token(opening)
    assert reply.playback is None
    reply.token(rest[:2])
    await asyncio.wait_for(reply.playback, 2)
    assert played == [opening]
    reply.token(rest[2:])
    await reply.finish(opening + rest)
    assert played == [opening, rest.strip()]


def test_cancelled_worker_frees_gpu_and_does_not_retry(tmp_path, monkeypatch):
    import threading
    from voice import resident, interrupt

    monkeypatch.setattr(b, "ROOT", tmp_path)
    for name in (b.MODEL, b.CODEC):
        (tmp_path / name).touch()
    path = resident.binary()
    path.write_text("#!/bin/sh\nexec sleep 5\n")
    path.chmod(0o700)
    stop = threading.Event()
    token = interrupt.current.set(stop)
    try:
        resident.preload()
        assert resident._worker is not None
        monkeypatch.setattr(b, "run", Mock(side_effect=AssertionError("unexpected retry")))
        timer = threading.Timer(0.1, stop.set)
        timer.start()
        with pytest.raises(InterruptedError):
            b.synthesize("hello", b.Example("Natural", "Hi", b"ref"))
        assert resident._worker is None
    finally:
        interrupt.current.reset(token)
        resident.close()


def test_never_silently_switch_out_of_cloned_voice(monkeypatch):
    from voice import session

    monkeypatch.setattr(v, "active", lambda: {"id": 2})
    monkeypatch.setattr(v, "play", lambda text: False)
    for reply in ("Hello", "سلام"):
        with pytest.raises(RuntimeError, match="selected voice"):
            session.speak(reply)
