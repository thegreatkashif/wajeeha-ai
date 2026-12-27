from unittest.mock import Mock
from aiohttp.test_utils import TestClient, TestServer
import pytest
from voice import bilingual as b, samples, studio_voice as voice, studio, session, interrupt


@pytest.mark.parametrize(
    "text,lang,style",
    [
        ("Hello, how are you?", "en", "Natural"),
        ("کیا حال ہے؟", "ur", "Natural"),
        ("Good morning! آپ کیسے ہیں؟", "mixed", "Happy"),
        ("زبردست!", "ur", "Excited"),
        ("احتیاط کریں", "ur", "Serious"),
        ("Take care.", "en", "Caring"),
        ("شب بخیر", "ur", "Calm"),
        ("Just kidding!", "en", "Playful"),
    ],
)
def test_styles(text, lang, style):
    assert b.language(text) == lang and b.emotion(text) == style


async def test_folder_flow(tmp_path, monkeypatch):
    root = tmp_path / "clips"
    monkeypatch.setattr(voice, "STORE", tmp_path / "db")
    samples.create(root)
    monkeypatch.setattr(b, "available", lambda: True)
    monkeypatch.setattr(samples, "decode", lambda p: p.read_bytes())
    monkeypatch.setattr(b, "encode", lambda pcm, words, style: b.Example(style, words, pcm))
    fake = Mock(return_value=b"audio")
    monkeypatch.setattr(b, "synthesize", fake)
    for style, words in (("Natural", "Assalam"), ("Happy", "صبح بخیر")):
        (root / style / "a.wav").write_bytes(style.encode())
        (root / style / "a.txt").write_text(words)
    (root / "linked.wav").symlink_to(root / "Natural/a.wav")
    headers = {"Authorization": "Bearer private"}
    async with TestClient(TestServer(studio.application("private", root))) as c:
        assert (await c.post("/train")).status == 401
        assert (await c.post("/train", headers=headers)).status == 403
        assert not voice.profiles()
        r = await c.post("/train", headers={**headers, "X-Speaker-Consent": "yes"})
        assert (await r.json())["saved"] == 2
        assert (await c.post("/listen", headers=headers)).status == 200
        assert fake.call_args.args[1].emotion == "Happy"
        assert (await (await c.get("/status", headers=headers)).json())["styles"] == [
            "Happy",
            "Natural",
        ]
        assert (await c.post("/listen?style=Natural", headers=headers)).status == 200
        assert fake.call_args.args[1].emotion == "Natural"
        assert (await c.post("/listen?style=Romantic", headers=headers)).status == 400
        fake.reset_mock()
        played = Mock()
        monkeypatch.setattr(interrupt, "play_command", played)
        text = "Hello, آج کیا کرنا ہے؟"
        session.speak(text)
        fake.assert_called_once_with(text, b.Example("Natural", "Assalam", b"Natural"))
        assert played.call_count == 1
        voice.change("delete", voice.active()["id"])
        with voice.database() as db:
            assert not db.execute("SELECT * FROM examples").fetchall()
        assert (root / "Natural/a.wav").exists()


def test_failed_training_preserves_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "STORE", tmp_path / "db")
    voice.change("save", pcm=b"kept")
    with pytest.raises(ValueError):
        samples.train(tmp_path, {})
    assert voice.active()["pcm"] == b"kept"


def test_similar_transcript_wins_within_same_style():
    first = b.Example("Calm", "Time to sleep", b"short")
    other = b.Example("Calm", "Take a moment and breathe", b"long sample")
    assert b.choose([first, other], "Take a moment to breathe") is other


def test_auto_urdu_script():
    from types import SimpleNamespace
    from voice.multilingual import WhisperListener

    pytest.importorskip("numpy")
    listener = WhisperListener.__new__(WhisperListener)
    listener.language = None
    listener.model = Mock()
    listener.model.transcribe.side_effect = [
        (iter([]), SimpleNamespace(language="hi")),
        ([SimpleNamespace(no_speech_prob=0, text="سلام")], SimpleNamespace(language="ur")),
    ]
    assert listener.transcribe(b"\x00\x20" * 16000) == "سلام"
    assert listener.model.transcribe.call_args.kwargs["language"] == "ur"
