from unittest.mock import Mock

import pytest

from brain.quick import greeting_answer
from voice import bilingual as b, speech_cache as cache, studio_voice as voice


@pytest.fixture
def synthesis(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "STORE", tmp_path)
    monkeypatch.setattr(b, "available", lambda: True)
    fake = Mock(side_effect=lambda text, sample: sample.codes + text.encode())
    monkeypatch.setattr(b, "synthesize", fake)
    yield fake
    cache.clear_memory()


def activate(tag):
    voice.change(
        "save",
        name="Test",
        pcm=tag,
        examples=[
            b.Example("Natural", "Hello", tag + b"plain"),
            b.Example("Happy", "صبح بخیر", tag + b"happy"),
        ],
    )
    return voice.active()


def test_prepared_voice_persists_and_deletes(synthesis, monkeypatch):
    row = activate(b"A")
    phrases = (greeting_answer("Hello!"), greeting_answer("صبح بخیر۔"))
    assert all(phrases)
    monkeypatch.setattr(cache, "PHRASES", phrases)
    cache.prepare()
    cache.clear_memory()
    assert cache.progress() == {"ready": 2, "total": 2}
    assert voice.profile_audio(row, phrases[0]).startswith(b"Aplain")
    assert voice.profile_audio(row, phrases[1]).startswith(b"Ahappy")
    assert synthesis.call_count == 2
    other = activate(b"B")
    assert cache.progress()["ready"] == 0
    assert voice.profile_audio(other, phrases[1]).startswith(b"Bhappy")
    voice.change("delete", row["id"])
    with voice.database() as db:
        assert not db.execute("SELECT 1 FROM ready_speech WHERE profile=?", (row["id"],)).fetchone()


def test_repeated_dynamic_text_only_in_memory(synthesis):
    row = activate(b"A")
    for text in ("Private message", "آپ کا پیغام", "Hello، کیا حال ہے؟"):
        assert voice.profile_audio(row, text) == voice.profile_audio(row, text)
    assert synthesis.call_count == 3
    with voice.database() as db:
        assert not db.execute("SELECT * FROM ready_speech").fetchall()
    cache.clear_memory()
    voice.profile_audio(row, "Private message")
    assert synthesis.call_count == 4


def test_changed_voice_before_finish_drops_result(synthesis, monkeypatch):
    row = activate(b"A")
    text = cache.PHRASES[0]

    def change(*args):
        activate(b"B")
        return b"old"

    synthesis.side_effect = change
    audio = Mock()
    monkeypatch.setattr("voice.interrupt.play_command", audio)
    assert not voice.play(text)
    audio.assert_not_called()
    assert cache.lookup(row, text) is None


def test_hit_bypasses_busy_synthesizer(synthesis):
    row = activate(b"A")
    text = cache.PHRASES[0]
    cache.remember(row, text, b"prepared")
    with voice._lock:
        assert voice.profile_audio(row, text) == b"prepared"
    synthesis.assert_not_called()


def test_ram_eviction_and_punctuation(synthesis, monkeypatch):
    row = activate(b"A")
    monkeypatch.setattr(cache, "MAX_BYTES", 12)
    cache.remember(row, "One", b"x" * 8)
    cache.remember(row, "Two", b"y" * 8)
    assert cache.lookup(row, "One") is None
    assert cache.lookup(row, "Two") == b"y" * 8
    assert cache.lookup(row, "Two?") is None
    assert greeting_answer("سلام!") == greeting_answer("السلام علیکم")
    assert greeting_answer("hello, run a command") is None


def test_optional_styles_are_isolated_and_manual(synthesis, monkeypatch, tmp_path):
    from voice import samples

    root = tmp_path / "clips"
    samples.create(root)
    monkeypatch.setattr(samples, "decode", lambda path: path.read_bytes())
    monkeypatch.setattr(b, "encode", lambda pcm, words, style: b.Example(style, words, pcm))
    for style in ("Romantic", "Sexy"):
        (root / style / "sample.wav").write_bytes(style.encode())
        (root / style / "sample.txt").write_text("Hello سلام")
    assert samples.train(root, {})["saved"] == 2
    assert voice.active() is None
    (root / "Natural/day.wav").write_bytes(b"day")
    (root / "Natural/day.txt").write_text("Hello")
    assert samples.train(root, {})["saved"] == 3
    assert voice.active()["pcm"] == b"day"
    with voice.database() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM examples WHERE profile=?", (voice.active()["id"],)
            ).fetchone()[0]
            == 1
        )
    for profile in voice.profiles()[:2]:
        voice.change("use", profile["id"])
        for text in ("Hi", "سلام"):
            assert (
                voice.profile_audio(voice.active(), text)
                == (profile["name"].split()[-1] + text).encode()
            )


def test_vulkan_retry_preserves_parameters(tmp_path, monkeypatch):
    import wave

    monkeypatch.setattr(b, "ROOT", tmp_path)
    monkeypatch.delenv("WAJEEHA_VOICE_DEVICE", raising=False)
    (tmp_path / b.VULKAN).touch()
    calls = []

    def run(args, data):
        calls.append((args, data))
        if args[0] == b.VULKAN:
            raise RuntimeError("No Vulkan device")
        with wave.open(str(args[args.index("-o") + 1]), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", "NONE"))
            wav.writeframes(bytes(3000))

    monkeypatch.setattr(b, "run", run)
    for text, steps in [("Hello", "8"), ("سلام", "12"), ("Hello سلام", "12")]:
        assert b.synthesize(text, b.Example("Happy", "hello", b"rvq")).startswith(b"RIFF")
        gpu, cpu = calls[-2:]
        assert gpu[0][3:] == cpu[0][1:]
        assert gpu[1] == cpu[1] == text.encode()
        assert cpu[0][cpu[0].index("--steps") + 1] == steps


async def test_prefetch_during_first_sentence():
    from threading import Event
    from voice.reply import Reply

    prepared = Event()
    spoken = []

    def play(text):
        spoken.append(text)
        assert prepared.wait(3)

    def prepare(text):
        assert text == "Welcome."
        prepared.set()

    reply = Reply(Mock(), play, prepare)
    reply.token("آپ کیسے ہیں؟")
    reply.token(" Welcome.")
    await reply.finish("آپ کیسے ہیں؟ Welcome.")
    assert spoken == ["آپ کیسے ہیں؟", "Welcome."]
