import pytest
from voice.prepare import prepare
from voice.session import speak


def test_urdu_and_english(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "voice.session.play_command", lambda args, **kw: calls.append((args[2], kw["input"]))
    )
    speak("Hello سلام دنیا")
    assert calls == [("en", "Hello"), ("ur", "سلام دنیا")]


def test_no_consent_blocks_sample_prep(tmp_path):
    with pytest.raises(PermissionError):
        prepare(tmp_path / "test.wav", False)


async def test_interrupt_cancels_stream_and_transcribes(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from voice import interrupt

    events = []

    async def response():
        try:
            await asyncio.sleep(60)
        finally:
            events.append("cancelled")

    async def source(seconds):
        yield b""
        yield b"next request"

    monkeypatch.setattr(interrupt, "hear", source)
    result = await interrupt.run_interruptible(
        response(), SimpleNamespace(transcribe=bytes.decode), 6
    )
    assert result == "next request" and events == ["cancelled"]
