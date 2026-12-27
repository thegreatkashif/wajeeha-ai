from unittest.mock import Mock
import pytest
from aiohttp.test_utils import TestClient, TestServer
from voice import studio, studio_voice as voice


async def test_studio_private_and_requires_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "STORE", tmp_path)
    monkeypatch.setattr(voice.bilingual, "available", lambda: False)
    monkeypatch.setattr(voice, "prepare", lambda data: data)
    render = Mock(return_value=b"wav")
    monkeypatch.setattr(voice, "render", render)
    async with TestClient(TestServer(studio.application("secret", tmp_path))) as c:
        headers = {"Authorization": "Bearer secret"}
        assert (await c.get("/status")).status == 401
        assert (await c.post("/preview", headers=headers, data=b"x")).status == 403
        assert (
            await c.get("/status", headers={**headers, "Origin": "http://other.test"})
        ).status == 403
        render.assert_not_called()
        response = await c.post(
            "/preview", headers={**headers, "X-Speaker-Consent": "yes"}, data=b"synthetic"
        )
        assert await response.read() == b"wav"
        key = response.headers["X-Take"]
        assert not voice.profiles()

        async def edit(**kwargs):
            return await c.post("/profile", headers=headers, json=kwargs)

        save = dict(action="save", take=key, name="Demo", consent=True)
        assert (await edit(**save)).status == 200
        assert (await edit(**save)).status == 400
        assert voice.active()["pcm"] == b"synthetic"
        assert (await edit(action="use", id=0)).status == 200
        assert voice.active() is None
        await edit(action="use", id=1)
        assert voice.active()["id"] == 1
        await edit(action="delete", id=1)
        assert not voice.profiles() and voice.active() is None


def test_quality():
    np = pytest.importorskip("numpy")
    for bad in [b"123", bytes(voice.RATE * 16), b"\xff\x7f" * (voice.RATE * 8)]:
        with pytest.raises(ValueError):
            voice.prepare(bad)
    pcm = (np.sin(np.arange(voice.RATE * 8) * 0.05) * 8000).astype("<i2")
    pcm[: voice.RATE] = 0
    assert len(voice.prepare(pcm.tobytes())) < pcm.nbytes


def test_delete_before_playback(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "STORE", tmp_path)
    monkeypatch.setattr(voice.bilingual, "available", lambda: False)
    voice.change("save", name="Test", pcm=b"synthetic")

    def deleted(*_):
        voice.change("delete", 1)
        return b"wav"

    monkeypatch.setattr(voice, "render", deleted)
    assert not voice.play("Demo")


@pytest.mark.skipif(not (voice.ROOT / "encoder.onnx").is_file(), reason="requires Pocket TTS")
def test_real_synthetic_reference(tmp_path, monkeypatch):
    import io
    import wave
    import numpy as np
    from voice import neural, interrupt
    from voice.session import speak

    if not (neural.ROOT / "model.int8.onnx").is_file():
        pytest.skip("requires synthetic voice fixture")
    monkeypatch.setattr(voice, "STORE", tmp_path)
    monkeypatch.setattr(voice.bilingual, "available", lambda: False)
    reference = neural.render(
        "Hello. This is a test of the new local recording system. Let’s take a moment to check how it sounds. Today is a wonderful day to get started."
    )
    with wave.open(io.BytesIO(reference)) as wav:
        assert wav.getframerate() == voice.RATE
        pcm = voice.prepare(wav.readframes(wav.getnframes()))
    voice.change("save", name="Synthetic", pcm=pcm)
    played = Mock()
    monkeypatch.setattr(interrupt, "play_command", played)
    monkeypatch.setattr(
        neural, "play", lambda text: pytest.fail("Unexpected fallback to default speech")
    )
    speak("This is a preview.")
    played.assert_called_once()
    with wave.open(io.BytesIO(played.call_args.kwargs["input"])) as wav:
        assert wav.getnframes() > wav.getframerate() // 3
        assert np.max(np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")) > 100
