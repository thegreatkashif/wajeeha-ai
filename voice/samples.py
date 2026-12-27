"""Train a local reference bank, never modify or publish the speaker's source clips."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import subprocess
from voice import bilingual, studio_voice

OPTIONAL_STYLES = ("Romantic", "Sexy")
STYLES = ("Natural", "Happy", "Excited", "Caring", "Calm", "Playful", "Serious") + OPTIONAL_STYLES
EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".webm", ".opus"}
GUIDE = """WAJEEHA VOICE SAMPLES

1. With her permission, record ONE speaker in a quiet room. Use the same mic.
2. Drop each recording in the matching emotion folder. Start with Natural.
   Include a clear 3–4 second sentence in each language per emotion for speed.
   Keep longer expressive takes too, up to 20 seconds. WAV, MP3, M4A, FLAC,
   OGG, Opus and WebM are accepted. Use everyday speech without music.
   English, Urdu and mixed clips can go together. One clip is enough to start.
3. Open Wajeeha Voice Studio, confirm permission, then click Train voice.
   Wait for the active profile. Try the preview. Add clips and train again
   whenever you like. Previously saved profiles stay available.

The app transcribes locally. Optionally put the exact words beside a clip,
e.g. take1.wav and take1.txt (UTF-8), to skip automatic transcription.
Deleting a Studio profile leaves your originals here. Keep this folder private.

Ideas for each delivery. Feel free to say them in your own words.

Natural   Good morning, Kashif. آج آپ کا کیا پلان ہے؟ Let's get started.
Happy     مجھے بہت خوشی ہوئی کہ آپ کا دن اچھا گزرا۔ Tell me all about it!
Excited   Wow, you did it! مبارک ہو، آپ کی محنت رنگ لے آئی۔
Caring    Take your time. میں آپ کے ساتھ ہوں۔ سب ٹھیک ہو جائے گا۔
Calm      Take a deep breath. آرام سے بیٹھیں، جلدی کی کوئی بات نہیں۔
Playful   Really, Kashif? آپ نے پھر سے ایک نیا پروجیکٹ شروع کر دیا؟
Serious   Please check this carefully. یہ ضروری ہے، کوئی بھی قدم سوچ سمجھ کر اٹھائیں۔
"""


def folder():
    try:
        desktop = Path(
            subprocess.check_output(["xdg-user-dir", "DESKTOP"], text=True, timeout=3).strip()
        )
        if not desktop.is_absolute() or desktop == Path.home():
            desktop = Path.home() / "Desktop"
    except (OSError, subprocess.SubprocessError):
        desktop = Path.home() / "Desktop"
    return desktop / "Wajeeha Voice Samples"


def create(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for style in STYLES:
        (root / style).mkdir(mode=0o700, exist_ok=True)
    notes = root / "OPTIONAL STYLES.txt"
    old = (
        "Romantic and Sexy each create a separate profile. Use clips from an adult "
        "speaker who agrees to that style and synthetic use in both languages.\n"
        "Click Train voice, then Use beside the desired style. It stays selected "
        "until you switch back to the everyday profile.\n"
    )
    if not notes.is_symlink() and (not notes.exists() or notes.read_bytes() == old.encode()):
        notes.write_text(
            "Train voice combines every folder into one voice. Use recordings from one adult "
            "who agrees to all included styles and synthetic speech in both languages.\n"
            "Try 'Speak romantically' or 'Use a sexy voice' for that reply. "
            "To exclude a style, move its clips outside the sample folder and train again.\n",
            encoding="utf8",
        )
    guide = root / "START HERE.txt"
    old_guide = GUIDE.replace(
        "   Include a clear 3–4 second sentence in each language per emotion for speed.\n"
        "   Keep longer expressive takes too, up to 20 seconds.",
        "   Aim for 6–12 seconds per file, up to 20 seconds.",
    )
    if not guide.is_symlink() and guide.is_file() and guide.read_bytes() == old_guide.encode():
        guide.write_text(GUIDE, encoding="utf8")
    try:
        with (root / "START HERE.txt").open("x", encoding="utf8") as out:
            out.write(GUIDE)
    except FileExistsError:
        pass


def files(root):
    for directory in [root, *(root / style for style in STYLES)]:
        if not directory.is_dir() or directory.is_symlink() or root.is_symlink():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() in EXTENSIONS and not path.is_symlink() and path.is_file():
                yield path, ("Natural" if directory == root else directory.name)


def decode(path):
    if path.stat().st_size > 50_000_000:
        raise ValueError("File exceeds 50 MB.")
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "wav,flac,mp3,ogg,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-t",
            "21",
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return studio_voice.prepare(result.stdout)


def train(root, progress):
    from voice.multilingual import WhisperListener

    clips = list(files(root))
    if not clips:
        raise ValueError("Add a recording to Natural or another emotion folder first.")
    if not bilingual.available():
        raise ValueError("Install the bilingual voice model first.")
    listener = None
    listener_lock = Lock()
    examples = []
    primary = None
    skipped = []

    def process(clip):
        nonlocal listener
        path, style = clip
        try:
            pcm = decode(path)
            words = path.with_suffix(".txt")
            if words.is_file() and not words.is_symlink() and words.stat().st_size <= 8192:
                text = words.read_text(encoding="utf-8-sig")
            else:
                # Share the large Whisper model while decoding and encoding in parallel.
                with listener_lock:
                    if listener is None:
                        listener = WhisperListener(Path("data/whisper-large-v3"), "auto")
                    text = bilingual.transcribe(pcm, listener)
            return pcm, bilingual.encode(pcm, text, style), None
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, ValueError)
                else "Check the format, transcript and installed models."
            )
            return None, None, f"{style}/{path.name}: {reason}"

    # Bound resident PCM and native codec processes. Preserve Natural-first ordering.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(clips), 2):
            batch = clips[start : start + 2]
            progress.update(
                done=start, total=len(clips), style=" + ".join(dict.fromkeys(s for _, s in batch))
            )
            for pcm, example, error in pool.map(process, batch):
                if error:
                    skipped.append(error)
                else:
                    if primary is None:
                        primary = pcm
                    examples.append(example)
    if not examples:
        raise ValueError("No usable recordings. " + " ".join(skipped[:3]))
    count = len(examples)
    styles = len({ex.emotion for ex in examples})
    name = f"Wajeeha · {count} clip{'s' if count != 1 else ''} · {styles} style{'s' if styles != 1 else ''}"
    studio_voice.change("save", name=name, pcm=primary, examples=examples)
    progress.update(done=len(clips), style="")
    return {"saved": len(clips) - len(skipped), "skipped": skipped}


if __name__ == "__main__":
    create(folder())
    print(folder())
