"""Isolate native OCR and image decoding in a short-lived process."""

from pathlib import Path
import sys


def read(path: Path, language: str) -> str:
    from PIL import Image
    import tesserocr

    with Image.open(path) as im:
        if im.width * im.height > 20_000_000:
            raise ValueError("Image too large")
        return tesserocr.image_to_text(im, lang=language, path="/usr/share/tesseract/tessdata")[
            :8000
        ]


if __name__ == "__main__":
    print(read(Path(sys.argv[1]), sys.argv[2]))
