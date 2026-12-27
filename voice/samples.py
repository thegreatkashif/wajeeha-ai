"""Train a local reference bank, never modify or publish the speaker's source clips."""

from pathlib import Path
import subprocess
from voice import bilingual, studio_voice

OPTIONAL_STYLES = ("Romantic", "Sexy")
STYLES = ("Natural", "Happy", "Excited", "Caring", "Calm", "Playful", "Serious") + OPTIONAL_STYLES
EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".webm", ".opus"}
GUIDE = """WAJEEHA VOICE SAMPLES

1. With her permission, record ONE speaker in a quiet room. Use the same mic.
2. Drop each recording in the matching emotion folder. Start with Natural.
   Aim for 6–12 seconds per file, up to 20 seconds. WAV, MP3, M4A, FLAC,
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
    try:
        with (root / "OPTIONAL STYLES.txt").open("x", encoding="utf8") as out:
            out.write(
                "Romantic and Sexy each create a separate profile. Use clips from an adult "
                "speaker who agrees to that style and synthetic use in both languages.\n"
                "Click Train voice, then Use beside the desired style. It stays selected "
                "until you switch back to the everyday profile.\n"
            )
    except FileExistsError:
        pass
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
    groups = {}
    skipped = []
    for index, (path, style) in enumerate(clips, 1):
        progress.update(done=index - 1, total=len(clips), style=style)
        try:
            pcm = decode(path)
            words = path.with_suffix(".txt")
            if words.is_file() and not words.is_symlink() and words.stat().st_size <= 8192:
                text = words.read_text(encoding="utf-8-sig")
            else:
                if listener is None:
                    listener = WhisperListener(Path("data/whisper-large-v3"), "auto")
                text = bilingual.transcribe(pcm, listener)
            example = bilingual.encode(pcm, text, style)
            group = style if style in OPTIONAL_STYLES else "everyday"
            groups.setdefault(group, (pcm, []))[1].append(example)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, ValueError)
                else "Check the format, transcript and installed models."
            )
            skipped.append(f"{path.name}: {reason}")
    if not groups:
        raise ValueError("No usable recordings. " + " ".join(skipped[:3]))
    studio_voice.save_groups(groups)
    progress.update(done=len(clips), style="")
    return {"saved": len(clips) - len(skipped), "skipped": skipped}


if __name__ == "__main__":
    create(folder())
    print(folder())
