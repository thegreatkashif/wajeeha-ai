"""Prepared common replies on disk, arbitrary speech only in bounded process memory."""

from collections import OrderedDict
import hashlib
import os
import sqlite3
from contextlib import suppress
import subprocess
import sys
from threading import Lock

from brain.quick import GREETINGS
from voice import bilingual, resident, studio_voice as studio

PHRASES = tuple(reply for _, reply in GREETINGS) + (
    "I'm Wajeeha, your personal AI assistant.",
    "I've put the full answer on screen.",
    "I've put the result on screen.",
    "Got it. I'll remember that.",
    "A step failed. Check the terminal for details.",
    bilingual.PREVIEW,
    # Exact opening sentences can also start a previously unseen streamed reply.
    "Of course!",
    "بالکل!",
    "Yes, you can.",
    "جی ہاں۔",
    "That's a great question.",
    "یہ بہت اچھا سوال ہے۔",
    "I'm here for you.",
    "میں آپ کے ساتھ ہوں۔",
    "Congratulations!",
    "مبارک ہو!",
)
MAX_BYTES = 16 * 1024 * 1024
_memory: OrderedDict[tuple, bytes] = OrderedDict()
_lock = Lock()


def signature(row):
    # Saved examples are immutable. Re-training always creates a new profile ID.
    digest = hashlib.sha256(b"omnivoice-v3:en8-ur12:seed42")
    digest.update(row["pcm"])
    for name in (bilingual.MODEL, bilingual.CODEC, "omnivoice-tts"):
        path = bilingual.ROOT / name
        if path.is_file():
            stat = path.stat()
            digest.update(str((name, stat.st_size, stat.st_mtime_ns)).encode())
    if bilingual.accelerated():
        stat = (bilingual.ROOT / bilingual.VULKAN).stat()
        digest.update(str(("vulkan-f32-ur", stat.st_size, stat.st_mtime_ns)).encode())
    worker = resident.binary()
    if worker.is_file():
        digest.update(str(worker.stat().st_mtime_ns).encode())
    return digest.digest()


def memory_key(row, text):
    return (
        studio.STORE,
        row["id"],
        signature(row),
        bilingual.turn_style.get(),
        bilingual.suggested_style.get(),
        hashlib.sha256(text.encode()).digest(),
    )


def lookup(row, text):
    if text in PHRASES and not (bilingual.turn_style.get() or bilingual.suggested_style.get()):
        with studio.database() as db:
            hit = db.execute(
                "SELECT wav FROM ready_speech WHERE profile=? AND phrase=? AND signature=?",
                (row["id"], text, signature(row)),
            ).fetchone()
        return hit[0] if hit else None
    key = memory_key(row, text)
    with _lock:
        if key in _memory:
            _memory.move_to_end(key)
            return _memory[key]
    return None


def remember(row, text, audio):
    with studio.database() as db:
        # One transaction with deletion or a profile change.
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM profiles WHERE active=1 AND id=?", (row["id"],)
        ).fetchone():
            return
        if text in PHRASES and not (bilingual.turn_style.get() or bilingual.suggested_style.get()):
            db.execute(
                "INSERT OR REPLACE INTO ready_speech VALUES(?,?,?,?)",
                (row["id"], text, signature(row), audio),
            )
        elif len(audio) <= MAX_BYTES:
            with _lock:
                _memory[memory_key(row, text)] = audio
                while len(_memory) > 64 or sum(map(len, _memory.values())) > MAX_BYTES:
                    _memory.popitem(last=False)


def clear_memory():
    with _lock:
        _memory.clear()


def progress():
    if not bilingual.available():
        return None
    row = studio.active()
    if row is None:
        return None
    with studio.database() as db:
        phrases = {
            r[0]
            for r in db.execute(
                "SELECT phrase FROM ready_speech WHERE profile=? AND signature=?",
                (row["id"], signature(row)),
            )
        }
    return {"ready": len(phrases.intersection(PHRASES)), "total": len(PHRASES)}


def start():
    # Background preparation is optional. Keep chat and Studio usable if spawning fails.
    with suppress(OSError, sqlite3.Error):
        status = progress()
        if status and status["ready"] < status["total"]:
            subprocess.Popen(
                [sys.executable, "-m", "voice.speech_cache"],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def prepare():
    import fcntl

    with (studio.STORE / "prepare.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            row = studio.active()
            if row is None:
                return
            missing = next((phrase for phrase in PHRASES if lookup(row, phrase) is None), None)
            if missing is None:
                return
            try:
                studio.profile_audio(row, missing)
            except ValueError:
                if (now := studio.active()) is None or now["id"] == row["id"]:
                    raise


if __name__ == "__main__":
    os.nice(15)
    prepare()


def ready_opening(answer):
    """Reuse only the actual first words of an answer, with matching punctuation."""
    if (
        len(answer) > 600
        or "```" in answer
        or bilingual.turn_style.get()
        or bilingual.suggested_style.get()
    ):
        return ""
    phrase = next((p for p in PHRASES if answer.startswith(p + " ")), None)
    if phrase:
        with suppress(OSError, sqlite3.Error):
            row = studio.active()
            if row is not None and lookup(row, answer) is None and lookup(row, phrase) is not None:
                return phrase
    return ""
