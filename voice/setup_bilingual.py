"""CPU and optional Vulkan installation for the native Linux voice studio."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import urlopen
from voice.bilingual import ROOT, MODEL, CODEC
from voice.samples import folder, create

REV = "c86095415d1b5d7983f8892799e0992a9dbce5e9"  # pragma: allowlist secret - public Git commit ID
WEIGHTS = (
    "017094167b5c9ed565a5076ac9b3b93c5ecf5c73"  # pragma: allowlist secret - public Git commit ID
)
DIGESTS = {
    MODEL: "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6",  # pragma: allowlist secret - SHA256
    CODEC: "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d",  # pragma: allowlist secret - SHA256
}


def verified(path, digest):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def install(vulkan=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for name, digest in DIGESTS.items():
            target = ROOT / name
            if target.is_file() and verified(target, digest):
                continue
            print("Downloading", name, flush=True)
            url = f"https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/{WEIGHTS}/{name}"
            with urlopen(url, timeout=180) as response, (work / name).open("wb") as f:
                shutil.copyfileobj(response, f)
            if not verified(work / name, digest):
                raise ValueError("Model checksum mismatch")
            (work / name).replace(target)
        src = work / "src"

        def command(*args):
            subprocess.run(args, cwd=src, check=True)

        src.mkdir()
        command("git", "init", "-q")
        command(
            "git", "fetch", "--depth=1", "https://github.com/ServeurpersoCom/omnivoice.cpp.git", REV
        )
        command("git", "checkout", "--detach", REV)
        command("git", "submodule", "update", "--init", "--depth", "1")

        local = Path(__file__).parent
        shutil.copyfile(local / "speaker.cpp", src / "tools/speaker.cpp")
        with (src / "CMakeLists.txt").open("a") as cmake:
            cmake.write((local / "speaker.cmake").read_text())

        def build(directory, gpu, binaries):
            command(
                "cmake",
                "-S",
                ".",
                "-B",
                directory,
                "-DCMAKE_BUILD_TYPE=Release",
                "-DBUILD_SHARED_LIBS=OFF",
                "-DGGML_VULKAN=" + ("ON" if gpu else "OFF"),
            )
            command("cmake", "--build", directory, "-j", "4", "--target", *binaries)
            for name in binaries:
                (src / directory / name).replace(ROOT / (name + "-vulkan" if gpu else name))

        build("build", False, ["omnivoice-tts", "omnivoice-codec", "wajeeha-speaker"])
        if vulkan:
            build("gpu", True, ["omnivoice-tts", "wajeeha-speaker"])
        shutil.copyfile(src / "LICENSE", ROOT / "LICENSE.omnivoice.cpp")
    create(folder())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--vulkan", action="store_true", help="also build GPU synthesis for Vulkan0"
    )
    install(parser.parse_args().vulkan)
