#!/usr/bin/env python3
"""Scramble the site content for spevandy.info.

Reads plaintext source from src/index.html and pictures from src/img/.
For every picture:
  1. Downscale to fit inside 200x200, Floyd-Steinberg dither, 256 colors,
     then upscale 4x with nearest-neighbour (chunky crunch, like the
     UltraCrunchatize example in tools/).
  2. Permute pixels in 4x4 blocks using a keystream derived from the password.
For the HTML:
  - Replace the text of every element carrying data-scramble with a keyed
    monoalphabetic substitution (A-Z a-z 0-9 are swapped, spacing and
    punctuation are kept).
  - Write a scrambled check token into <body data-check="...">.
Outputs index.html at the repo root and assets/img/<name>-scrambled.png.

Usage:
    SITE_PASSWORD='...' python3 tools/scramble_site.py
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC_HTML = ROOT / "src" / "index.html"
SRC_IMG_DIR = ROOT / "src" / "img"
OUT_HTML = ROOT / "index.html"
OUT_IMG_DIR = ROOT / "assets" / "img"

ITERATIONS = 150_000
SALT_TEXT = b"spevandy.info:text:v1"
SALT_IMAGE = b"spevandy.info:image:v1"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
CHECK_TEXT = "unlocked"
BLOCK = 4
DEFAULT_PASSWORD = "spevandy"
FINAL_SCALE = 400  # percent; mirrors the 400-800% point scaling in the example script


def derive_key(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS, 32)


class Rng:
    """xorshift32, mirrored exactly in unlock.js."""

    def __init__(self, key: bytes) -> None:
        self.state = int.from_bytes(key[:4], "big") or 0x9E3779B9

    def next(self) -> int:
        x = self.state
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        x &= 0xFFFFFFFF
        self.state = x
        return x

    def random(self) -> float:
        return self.next() / 4294967296.0


def fisher_yates(n: int, key: bytes) -> list[int]:
    rng = Rng(key)
    perm = list(range(n))
    for i in range(n - 1, 0, -1):
        j = int(rng.random() * (i + 1))
        perm[i], perm[j] = perm[j], perm[i]
    return perm


def substitution_table(key: bytes) -> dict[str, str]:
    rng = Rng(key)
    chars = list(ALPHABET)
    for i in range(len(chars) - 1, 0, -1):
        j = int(rng.random() * (i + 1))
        chars[i], chars[j] = chars[j], chars[i]
    return dict(zip(ALPHABET, chars))


def scramble_text(text: str, table: dict[str, str]) -> str:
    return "".join(table.get(ch, ch) for ch in text)


def scramble_html(html: str, password: str) -> str:
    table = substitution_table(derive_key(password, SALT_TEXT))

    pattern = re.compile(
        r'(<(?P<tag>[A-Za-z][\w-]*)\b[^>]*\bdata-scramble\b[^>]*>)(?P<body>[^<]*)(</(?P=tag)>)'
    )

    def repl(match: re.Match) -> str:
        return match.group(1) + scramble_text(match.group("body"), table) + match.group(4)

    html = pattern.sub(repl, html)

    check = scramble_text(CHECK_TEXT, table)
    if re.search(r"<body\b[^>]*\bdata-check=", html):
        html = re.sub(r'data-check="[^"]*"', f'data-check="{check}"', html, count=1)
    else:
        html = re.sub(r"<body\b", f'<body data-check="{check}"', html, count=1)
    return html


def crunch_image(src: Path, dst: Path, password: str) -> tuple[int, int]:
    key = derive_key(password, SALT_IMAGE)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir) / "native.png"
        cmd = [
            "magick",
            str(src) + "[0]",
            "-auto-orient",
            "-resize", "200x200>",
            "-dither", "FloydSteinberg",
            "-colors", "256",
            "-dither", "None",
            "-strip",
            f"PNG8:{tmp}",
        ]
        subprocess.run(cmd, check=True)

        native = Image.open(tmp).convert("P")
        w, h = native.size
        pixels = list(native.tobytes())
        palette = native.getpalette() or []
        perm = fisher_yates(w * h, key)
        # Scrambled pixel k comes from original pixel perm[k].
        scrambled_pixels = [pixels[perm[k]] for k in range(w * h)]

        scrambled_native = Image.new("P", (w, h))
        scrambled_native.putpalette(palette)
        scrambled_native.putdata(scrambled_pixels)
        # 4x nearest-neighbour: every native pixel becomes a 4x4 block, and the
        # 4x4-block permuted image is exactly what unlock.js reverses.
        final = scrambled_native.resize((w * BLOCK, h * BLOCK), Image.Resampling.NEAREST)
        dst.parent.mkdir(parents=True, exist_ok=True)
        final.save(dst, format="PNG", optimize=True)
        return final.size


def main() -> int:
    password = os.environ.get("SITE_PASSWORD") or (sys.argv[1] if len(sys.argv) > 1 else "") or DEFAULT_PASSWORD
    if not SRC_HTML.exists():
        print(f"Missing source template: {SRC_HTML}", file=sys.stderr)
        return 1

    if SRC_IMG_DIR.is_dir():
        for src in sorted(SRC_IMG_DIR.iterdir()):
            if src.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".bmp", ".avif"}:
                continue
            out = OUT_IMG_DIR / f"{src.stem.lower()}-scrambled.png"
            width, height = crunch_image(src, out, password)
            print(f"image  {src.name} -> {out.relative_to(ROOT)} ({width}x{height}, {out.stat().st_size} bytes)")

    html = SRC_HTML.read_text(encoding="utf-8")
    OUT_HTML.write_text(scramble_html(html, password), encoding="utf-8")
    print(f"wrote  {OUT_HTML.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
