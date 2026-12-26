"""Prepare one consented local reference clip without overwriting the original."""

import argparse
from pathlib import Path
import subprocess
import wave


def prepare(source: Path, consent: bool):
    if not consent:
        raise PermissionError("Explicit speaker consent required")
    folder = Path("voice_samples").resolve()
    source = source.resolve(strict=True)
    if not source.is_relative_to(folder) or source.suffix.lower() not in {".wav", ".flac", ".mp3"}:
        raise ValueError("Choose a WAV, FLAC or MP3 inside voice_samples")
    target = folder / "prepared" / (source.stem + ".wav")
    target.parent.mkdir(mode=0o700, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-n",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file",
                "-i",
                str(source),
                "-t",
                "31",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-af",
                "afftdn,loudnorm=I=-18:TP=-2:LRA=7",
                str(target),
            ],
            timeout=60,
            check=True,
        )
        with wave.open(str(target)) as wav:
            if not 10 <= wav.getnframes() / wav.getframerate() <= 30:
                raise ValueError("Use a clip lasting 10 to 30 seconds")
        target.chmod(0o600)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("clip", type=Path)
    parser.add_argument("--speaker-consented", action="store_true")
    args = parser.parse_args()
    prepare(args.clip, args.speaker_consented)
