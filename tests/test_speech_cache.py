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


def test_all_styles_train_in_parallel_and_switch_on_same_text(synthesis, monkeypatch, tmp_path):
    from threading import Barrier
    from voice import samples

    root = tmp_path / "clips"
    samples.create(root)
    rendezvous = Barrier(2, timeout=5)

    def decode(path):
        if path.parent.name in ("Natural", "Happy"):
            rendezvous.wait()
        return path.read_bytes()

    monkeypatch.setattr(samples, "decode", decode)
    monkeypatch.setattr(b, "encode", lambda pcm, words, style: b.Example(style, words, pcm))
    for style in samples.STYLES:
        (root / style / "sample.wav").write_bytes(style.encode())
        (root / style / "sample.txt").write_text("Hello سلام")
    assert samples.train(root, {}) == {"saved": 9, "skipped": []}
    assert len(voice.profiles()) == 1
    row = voice.active()
    assert row["pcm"] == b"Natural"
    with voice.database() as db:
        assert (
            db.execute("SELECT count(*) FROM examples WHERE profile=?", (row["id"],)).fetchone()[0]
            == 9
        )
    text = cache.PHRASES[0]
    original = voice.profile_audio(row, text)
    for style in samples.STYLES:
        token = b.turn_style.set(style)
        try:
            for reply in (text, "سلام"):
                assert voice.profile_audio(row, reply) == (style + reply).encode()
        finally:
            b.turn_style.reset(token)
    assert voice.profile_audio(row, text) == original == b"Natural" + text.encode()


@pytest.mark.parametrize(
    "goal,style",
    [
        ("Speak romantically", "Romantic"),
        ("Use a sexy voice", "Sexy"),
        ("نرمی سے بولو", "Caring"),
        ("پرسکون انداز میں بات کرو", "Calm"),
        ("میں اداس ہوں", "Caring"),
        ("Talk to me normally", "Natural"),
        ("Explain how a microphone works", None),
    ],
)
def test_turn_style(goal, style):
    assert b.requested_style(goal) == style


def test_automatic_styles():
    assert b.emotion("I love you.") == "Romantic"
    assert b.emotion("میری جان") == "Romantic"
    assert b.emotion("A sensual whisper") == "Sexy"
    clips = [b.Example("Sexy", "hello", b"a"), b.Example("Calm", "سلام", b"b")]
    assert b.choose(clips, "hello").emotion == "Calm"


def test_worker_crash_falls_back(tmp_path, monkeypatch):
    from voice import resident

    monkeypatch.setattr(b, "ROOT", tmp_path)
    for name in (b.MODEL, b.CODEC):
        (tmp_path / name).touch()
    path = resident.binary()
    path.write_text("#!/bin/sh\nexit 1\n")
    path.chmod(0o700)
    assert resident.render(b"hi", b.Example("Natural", "Hello", b"test"), "en") is None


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


@pytest.mark.parametrize(
    "first,tail", [("Yes, you can.", "Use a new folder."), ("جی ہاں۔", "ایک نیا فولڈر بنائیں۔")]
)
async def test_new_answer_starts_with_exact_prepared_sentence(synthesis, first, tail):
    from voice.reply import Reply

    row = activate(b"A")
    cache.remember(row, first, b"ready")
    spoken = []
    reply = Reply(Mock(), spoken.append, Mock())
    answer = first + " " + tail
    await reply.finish(answer)
    assert spoken == [first, tail]
    assert cache.ready_opening("Maybe " + answer) == ""
    cache.remember(row, answer, b"complete")
    assert cache.ready_opening(answer) == ""


def test_stream_urdu_knowledge_only():
    from brain.quick import conversational

    assert conversational("کشش ثقل کیا ہے؟")
    assert not conversational("میرا نام کیا ہے؟")
    assert not conversational("آج موسم کیا ہے؟")
