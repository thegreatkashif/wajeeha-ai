"""Optional local clone, bounded by a hard child-process deadline."""

from voice.interrupt import play_command
import subprocess
import tempfile
import sys
from pathlib import Path


def try_clone(text, config):
    if not config.enabled or not config.speaker_consented:
        return False
    if not any(Path(config.reference_samples_dir).glob("*.wav")):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        try:
            gpu = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                check=True,
                timeout=1,
            )
            if int(gpu.stdout.splitlines()[0]) < 4096:
                return False
            out = Path(tmp) / "reply.wav"
            subprocess.run(
                [sys.executable, "-m", "voice.optional_clone", tmp],
                input=text,
                text=True,
                check=True,
                timeout=config.clone_timeout,
                stderr=subprocess.DEVNULL,
            )
            play_command(["aplay", "-q", str(out)], check=True, timeout=90)
            return True
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return False


if __name__ == "__main__":
    from config.settings import get_config
    from voice.clone import VoiceCloner

    cfg = get_config().voice
    if not cfg.enabled or not cfg.speaker_consented:
        raise SystemExit(1)
    VoiceCloner(cfg.reference_samples_dir, sys.argv[1], cfg.language).synthesize(
        sys.stdin.read(), "reply.wav"
    )
