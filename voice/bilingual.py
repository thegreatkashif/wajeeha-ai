"""On-device English/Urdu speaker conditioning with OmniVoice."""

from contextvars import ContextVar
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
import wave
from typing import NamedTuple

ROOT = Path("data/omnivoice")
MODEL = "omnivoice-base-Q4_K_M.gguf"
CODEC = "omnivoice-tokenizer-Q4_K_M.gguf"
PREVIEW = "Good morning, Kashif! آج آپ کا دن کیسا گزر رہا ہے؟"
RATE = 24000
VULKAN = "omnivoice-tts-vulkan"


def accelerated():
    return os.getenv("WAJEEHA_VOICE_DEVICE", "auto").lower() != "cpu" and (ROOT / VULKAN).is_file()


class Example(NamedTuple):
    emotion: str
    transcript: str
    codes: bytes


def available():
    return all((ROOT / f).is_file() for f in (MODEL, CODEC, "omnivoice-tts", "omnivoice-codec"))


def language(text):
    urdu = any("\u0600" <= c <= "\u06ff" and c.isalpha() for c in text)
    if not urdu:
        return "en"
    return "mixed" if re.search("[a-zA-Z]", text) else "ur"


suggested_style: ContextVar[str | None] = ContextVar("suggested_style", default=None)
turn_style: ContextVar[str | None] = ContextVar("turn_style", default=None)


def requested_style(goal):
    """An explicit delivery request lasts for one answer, including its streamed parts."""
    for style, words in (
        ("Natural", r"natural(?:ly)?|normal(?:ly)?|عام لہجے میں"),
        ("Caring", r"caring|gently|نرمی سے|شفقت سے"),
        ("Calm", r"calm(?:ly)?|softly|سکون سے|پرسکون"),
        ("Happy", r"happy|happily|خوشی سے"),
        ("Playful", r"playful(?:ly)?|شرارتی|مزاحیہ"),
        ("Excited", r"excited(?:ly)?|جوش سے|پرجوش"),
        ("Serious", r"serious(?:ly)?|سنجیدہ"),
        ("Romantic", r"romantic(?:ally)?|رومانوی|پیار سے"),
        ("Sexy", r"sexy|sensual(?:ly)?|سیکسی"),
    ):
        if re.search(
            rf"\b(?:speak|talk|reply|respond|say (?:it|this)|sound) (?:to me )?(?:more )?(?:{words})\b"
            rf"|\b(?:{words}) (?:voice|tone)\b"
            rf"|(?:{words}) *(?:(?:انداز|لہجے|آواز) میں )?(?:بولو|بات کرو|کہو|جواب دو)",
            goal,
            re.I,
        ):
            return style
    if re.search(
        r"\b(i'm (?:sad|scared|upset)|i feel (?:lonely|sad)|i had a hard day)\b|میں اداس ہوں|میں پریشان ہوں",
        goal,
        re.I,
    ):
        return "Caring"
    return None


def emotion(text):
    for name, pattern in (
        (
            "Caring",
            r"\b(sorry|hurt|worried|hard day|here for you|take care|rest|stress)\b|افسوس|پریشان|خیال رکھ|آرام",
        ),
        (
            "Serious",
            r"\b(warning|urgent|danger|important|failed|careful)\b|ضروری|خطر|خبردار|احتیاط",
        ),
        ("Sexy", r"\b(sensual whisper|seductively|sexy voice)\b|مدہوش کن آواز|سیکسی آواز"),
        (
            "Romantic",
            r"\b(my darling|my love|i love you|sweetheart|my beloved)\b|میری جان|محبت کرتی ہوں|میرے محبوب|❤️",
        ),
        ("Playful", r"\b(haha|joke|kidding|guess what|funny)\b|مذاق|لطیفہ|😂"),
        ("Excited", r"\b(amazing|congratulations|fantastic|incredible|wow)\b|مبارک|زبردست|🎉"),
        ("Happy", r"\b(great|happy|lovely|wonderful|good morning|glad)\b|خوش|بہت خوب|صبح بخیر|😊"),
        ("Calm", r"\b(sleep|relax|quiet|breathe|good night)\b|شب بخیر|سکون|نیند"),
    ):
        if re.search(pattern, text, re.I):
            return name
    return "Natural"


def choose(examples, text):
    style, lang = turn_style.get() or emotion(text), language(text)
    if style == "Natural" and not turn_style.get() and suggested_style.get():
        style = suggested_style.get()
    # A missing style falls back to everyday recordings when available.
    everyday = [ex for ex in examples if ex.emotion not in ("Romantic", "Sexy")]
    if everyday and not any(ex.emotion == style for ex in examples):
        examples = everyday

    words = set(re.findall(r"\w+", text.casefold()))

    def score(ex):
        spoken = set(re.findall(r"\w+", ex.transcript.casefold()))
        similarity = len(words & spoken) / max(1, len(words | spoken))
        return (
            ex.emotion == style,
            ex.emotion == "Natural",
            language(ex.transcript) == lang,
            language(ex.transcript) == "mixed",
            # Prefer a complete short take for interactive lines. One RVQ frame
            # is 11 bytes (8 codebooks x 11 bits), at 25 frames per second.
            len(words) <= 18 and len(ex.codes) <= 4 * 25 * 11,
            similarity,
            -len(ex.codes),
        )

    return max(examples, key=score)


def workdir():
    return tempfile.TemporaryDirectory(dir="/dev/shm" if os.access("/dev/shm", os.W_OK) else None)


def run(args, data=b""):
    try:
        subprocess.run(
            [str(ROOT / args[0]), *args[1:]],
            input=data,
            env={**os.environ, "GGML_VK_DISABLE_F16": "1"}
            if args[0] == VULKAN and "en" not in args
            else None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=240,
        )
    except subprocess.SubprocessError as exc:
        raise RuntimeError("Local bilingual voice generation failed.") from exc


def transcribe(pcm, listener=None):
    from voice.multilingual import WhisperListener

    if listener is None:
        listener = WhisperListener(Path("data/whisper-large-v3"), "auto")
    data = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=pcm,
        capture_output=True,
        timeout=15,
        check=True,
    ).stdout
    return listener.transcribe(data)


def encode(pcm, transcript, style="Natural"):
    transcript = " ".join(transcript.split())
    if not transcript or len(transcript) > 1000:
        raise ValueError("Could not identify the words. Add a matching text file or re-record.")
    with workdir() as folder:
        path = Path(folder) / "sample.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            wav.writeframes(pcm)
        run(["omnivoice-codec", "--model", ROOT / CODEC, "-i", path])
        return Example(style, transcript, path.with_suffix(".rvq").read_bytes())


def synthesize(text, example):
    from voice import resident

    lang = language(text)
    payload = " ".join(text.split()).encode()
    audio_bytes = resident.render(payload, example, lang)
    if audio_bytes is not None:
        return audio_bytes
    with workdir() as folder:
        directory = Path(folder)
        ref = directory / "sample.rvq"
        caption = directory / "words.txt"
        out = directory / "generated.wav"
        ref.write_bytes(example.codes)
        caption.write_text(example.transcript, encoding="utf8")
        args = [
            "omnivoice-tts",
            "--model",
            ROOT / MODEL,
            "--codec",
            ROOT / CODEC,
            "--ref-rvq",
            ref,
            "--ref-text",
            caption,
            "--steps",
            "8" if lang == "en" else "12",
            "--seed",
            "42",
            "-o",
            out,
        ]
        if lang != "mixed":
            args.extend(["--lang", lang])

        def generate(command):
            run(command, payload)
            data = out.read_bytes()
            with wave.open(io.BytesIO(data)) as audio:
                if audio.getnframes() < 1200:
                    raise RuntimeError("Empty synthesis")
            return data

        if accelerated():
            try:
                return generate([VULKAN, "--device", "Vulkan0", *args[1:]])
            except (OSError, RuntimeError, wave.Error, EOFError):
                out.unlink(missing_ok=True)
        return generate(args)
