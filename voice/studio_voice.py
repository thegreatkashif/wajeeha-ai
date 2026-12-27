"""Local consented bilingual references. Only saved profiles reach disk."""

import io
import subprocess
from voice import bilingual
import sqlite3
import threading
import wave
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

ROOT = Path("data/sherpa-onnx-pocket-tts-int8-2026-01-26")
STORE = Path("voice_samples/studio")
RATE = 24000
PREVIEW = "Hey Kashif, it's Wajeeha. I'm here. What would you like to work on today?"
_lock = threading.Lock()


@contextmanager
def database():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(STORE / "profiles.sqlite3")
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS profiles (
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, pcm BLOB NOT NULL,
          consented_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, active INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS examples (
          profile INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
          emotion TEXT NOT NULL,transcript TEXT NOT NULL,codes BLOB NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS ready_speech (
          profile INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
          phrase TEXT NOT NULL, signature BLOB NOT NULL, wav BLOB NOT NULL,
          PRIMARY KEY(profile,phrase))""")
        with db:
            yield db
    finally:
        db.close()


def profiles():
    with database() as db:
        return [dict(r) for r in db.execute("SELECT id,name,active FROM profiles ORDER BY id DESC")]


def save_examples(db, key, examples):
    db.executemany("INSERT INTO examples VALUES (?,?,?,?)", [(key, *ex) for ex in examples])


def save_groups(groups):
    """Publish the training run together. Optional styles require explicit selection."""
    from voice.speech_cache import clear_memory

    with database() as db:
        if "everyday" in groups:
            db.execute("UPDATE profiles SET active=0")
        for style, (pcm, examples) in groups.items():
            everyday = style == "everyday"
            label = (
                f"{len(examples)} clip" + ("s" if len(examples) != 1 else "") if everyday else style
            )
            cursor = db.execute(
                "INSERT INTO profiles(name,pcm,active) VALUES(?,?,?)",
                (f"Wajeeha · {label}", pcm, everyday),
            )
            save_examples(db, cursor.lastrowid, examples)
    clear_memory()


def change(action, key=0, name="", pcm=None, examples=()):
    from voice.speech_cache import clear_memory

    clear_memory()
    with database() as db:
        if action == "delete":
            db.execute("DELETE FROM profiles WHERE id=?", (key,))
            return
        db.execute("UPDATE profiles SET active=0")
        if action == "save":
            cursor = db.execute("INSERT INTO profiles(name,pcm,active) VALUES(?,?,1)", (name, pcm))
            save_examples(db, cursor.lastrowid, examples)
        elif action == "use" and key:
            if not db.execute("UPDATE profiles SET active=1 WHERE id=?", (key,)).rowcount:
                raise ValueError("This profile was removed. Reload the page.")


def prepare(pcm):
    import numpy as np

    if len(pcm) % 2 or not RATE * 2 * 6 <= len(pcm) <= RATE * 2 * 20:
        raise ValueError("Record 6 to 20 seconds of speech.")
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    if np.mean(np.abs(samples) > 0.995) > 0.002:
        raise ValueError("Too loud. Move back a little and try again.")
    samples -= samples.mean()
    frames = samples[: len(samples) // 480 * 480].reshape(-1, 480)
    levels = np.sqrt(np.mean(frames**2, axis=1))
    voiced = np.flatnonzero(levels > max(0.009, np.percentile(levels, 95) * 0.15))
    if len(voiced) < 180:
        raise ValueError("Too little clear speech. Move closer and read the full prompt.")
    if np.percentile(levels, 10) > np.percentile(levels, 90) * 0.58:
        raise ValueError("Constant noise detected. Try a quieter room.")
    start = max(0, (voiced[0] - 5) * 480)
    samples = samples[start : (voiced[-1] + 6) * 480]
    return (samples * (28000 / np.max(np.abs(samples)))).astype("<i2").tobytes()


@lru_cache(maxsize=1)
def engine():
    import sherpa_onnx as s

    files = dict(
        lm_flow="lm_flow.int8.onnx",
        lm_main="lm_main.int8.onnx",
        encoder="encoder.onnx",
        decoder="decoder.int8.onnx",
        text_conditioner="text_conditioner.onnx",
        vocab_json="vocab.json",
        token_scores_json="token_scores.json",
    )
    if not all((ROOT / f).is_file() for f in files.values()):
        raise FileNotFoundError("Install Pocket TTS with python -m voice.setup_models --studio")
    pocket = s.OfflineTtsPocketModelConfig(
        **{k: str(ROOT / v) for k, v in files.items()}, voice_embedding_cache_capacity=0
    )
    return s.OfflineTts(
        s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(pocket=pocket, num_threads=3))
    )


def render(text, pcm):
    import numpy as np
    import sherpa_onnx as s

    with _lock:
        cfg = s.GenerationConfig()
        cfg.reference_sample_rate = RATE
        cfg.reference_audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        cfg.num_steps = 5
        audio = engine().generate(text, config=cfg)
        samples = (np.clip(audio.samples, -1, 1) * 32767).astype("<i2")
        if not samples.size:
            raise RuntimeError("No speech generated")
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 2, audio.sample_rate, 0, "NONE", "NONE"))
            wav.writeframes(samples.tobytes())
        return out.getvalue()


def active():
    if not (STORE / "profiles.sqlite3").is_file():
        return None
    with database() as db:
        return db.execute(
            "SELECT id,pcm FROM profiles WHERE active=1 AND consented_at IS NOT NULL"
        ).fetchone()


def profile_audio(row, text):
    if not bilingual.available():
        if bilingual.language(text) != "en":
            raise RuntimeError("Bilingual voice model unavailable")
        return render(text, row["pcm"])
    from voice import speech_cache

    # Do not queue a prepared answer behind active synthesis.
    hit = speech_cache.lookup(row, text)
    if hit is not None:
        return hit
    with _lock:
        hit = speech_cache.lookup(row, text)
        if hit is not None:
            return hit
        with database() as db:
            examples = [
                bilingual.Example(*v)
                for v in db.execute(
                    "SELECT emotion,transcript,codes FROM examples WHERE profile=?", (row["id"],)
                )
            ]
        if not examples:
            examples = [bilingual.encode(row["pcm"], bilingual.transcribe(row["pcm"]))]
            with database() as db:
                if not db.execute(
                    "SELECT 1 FROM profiles WHERE id=? AND active=1", (row["id"],)
                ).fetchone():
                    raise ValueError("Profile changed")
                save_examples(db, row["id"], examples)
        audio = bilingual.synthesize(text, bilingual.choose(examples, text))
        speech_cache.remember(row, text, audio)
        return audio


def prefetch(text):
    from voice.session import spoken_reply
    from voice.interrupt import current

    stop = current.get()
    if stop and stop.is_set():
        return
    try:
        row = active()
        if row is not None and bilingual.available():
            profile_audio(row, spoken_reply(text))
    except (
        OSError,
        ImportError,
        RuntimeError,
        ValueError,
        sqlite3.Error,
        subprocess.SubprocessError,
        wave.Error,
    ):
        # Foreground playback owns error handling and fallback.
        return


def play(text):
    from voice.interrupt import play_command

    try:
        row = active()
        if row is None:
            return False
        audio = profile_audio(row, text)
        current = active()
        if current and current["id"] == row["id"]:
            play_command(["aplay", "-q"], input=audio, check=True, timeout=120)
            return True
    except (
        OSError,
        ImportError,
        RuntimeError,
        ValueError,
        sqlite3.Error,
        subprocess.SubprocessError,
        wave.Error,
    ):
        pass
    return False
