"""Offline Kokoro speech, with no files written during playback."""
import io
import threading
import re
from voice.interrupt import play_command
import wave
from functools import lru_cache
from pathlib import Path

ROOT = Path("data/kokoro-int8-multi-lang-v1_0")


@lru_cache(maxsize=1)
def engine():
    import sherpa_onnx as s

    if not (ROOT / "model.int8.onnx").is_file():
        raise FileNotFoundError("Install the Kokoro voice with python -m voice.setup_models")
    lexicon = Path(__file__).with_name("names.txt")
    voice = s.OfflineTtsKokoroModelConfig(
        model=str(ROOT / "model.int8.onnx"), voices=str(ROOT / "voices.bin"),
        tokens=str(ROOT / "tokens.txt"), data_dir=str(ROOT / "espeak-ng-data"),
        lexicon=f"{lexicon},{ROOT}/lexicon-us-en.txt", lang="en-us",
    )
    model = s.OfflineTtsModelConfig(kokoro=voice, num_threads=3)
    return s.OfflineTts(s.OfflineTtsConfig(model=model))


_synthesis = threading.Lock()


def render(text: str, speaker: int = 3) -> bytes:
    with _synthesis:
        return _render(text, speaker)


def _render(text: str, speaker: int) -> bytes:
    import numpy as np

    from num2words import num2words

    def expand(match):
        number = match.group()
        if len(number) > 12 or number.startswith("0"):
            return " ".join(num2words(int(d)) for d in number)
        return num2words(number).replace("-", " ")

    text = re.sub(r"(?<=\d):(?=\d)", " ", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<=\d)\.(?=\d)", " point ", text)
    text = re.sub(r"[0-9]+", expand, text.replace("’", "'"))
    audio = engine().generate(text, sid=speaker, speed=1.0)
    pcm = (np.clip(audio.samples, -1, 1) * 32767).astype("<i2")
    if not pcm.size:
        raise RuntimeError("Voice generated empty audio")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, audio.sample_rate, 0, "NONE", "NONE"))
        wav.writeframes(pcm.tobytes())
    return buf.getvalue()


# Only ship reusable, non-personal phrases. No user text or recordings on disk.
CLIPS = {
    "Hi! What can I help you with?": "hello",
    "You're welcome.": "thanks",
    "I'm Wajeeha, your personal AI assistant.": "identity",
    "I'm here. What's on your mind?": "here",
    "I'm doing well. How are you?": "well",
    "Good morning!": "morning",
    "Good night. Sleep well.": "night",
    "Got it. I'll remember that.": "remember",
    "I've put the result on screen.": "result",
}
CLIP_DIR = Path("data/voice_out/quick-v1")


def prepare_clips():
    CLIP_DIR.mkdir(parents=True, exist_ok=True)
    for text, name in CLIPS.items():
        path = CLIP_DIR / f"{name}.wav"
        if not path.exists():
            path.write_bytes(render(text))


@lru_cache(maxsize=16)
def audio_for(text: str) -> bytes:
    name = CLIPS.get(text)
    if name:
        path = CLIP_DIR / f"{name}.wav"
        if path.exists():
            return path.read_bytes()
    return render(text)


def warm_up():
    """Load Kokoro once and prime a time response while waiting for speech."""
    from brain.quick import quick_answer
    try:
        audio_for(quick_answer("what time is it", set()))
    except (ImportError, OSError, RuntimeError):
        # Normal playback still has its eSpeak fallback.
        pass


def play(text: str) -> None:
    play_command(["aplay", "-q"], input=audio_for(text), check=True, timeout=120)
