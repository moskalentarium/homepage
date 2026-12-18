#!/usr/bin/env python3
"""Build the scrambled static site for Temeria (Artem and Meredith's website).

Sources (local only, gitignored under src/):
  src/templates/base.html   page shell (header, nav bar, right column, footer)
  src/posts/*.md            one Markdown file per post (files starting with _ skipped)
  src/img/**                original pictures referenced from posts

Outputs (committed, deployed):
  index.html                home page with previews
  posts/<slug>.html         one page per post
  assets/img/*-scrambled.png  crunched, scrambled pictures

Per picture: downscale to fit 200x200, Floyd-Steinberg dither to 256 colors,
upscale 4x nearest-neighbour, permute pixels in 4x4 blocks with a key derived
from the password (PBKDF2-SHA256). Post titles, dates, text and links are
substituted with a keyed A-Za-z0-9 cipher. unlock.js reverses both.

Usage:
    SITE_PASSWORD='...' python3 tools/build_site.py [--no-push]

After a successful build the generated files (index.html, posts/, assets/img/)
are committed and pushed to origin/main unless --no-push is passed.
"""

import hashlib
import html
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import markdown
from PIL import Image

from publish_site import publish_site

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
TEMPLATE = SRC_DIR / "templates" / "base.html"
POSTS_DIR = SRC_DIR / "posts"
IMG_SRC_DIR = SRC_DIR / "img"
OUT_INDEX = ROOT / "index.html"
OUT_POSTS_DIR = ROOT / "posts"
OUT_IMG_DIR = ROOT / "assets" / "img"

ITERATIONS = 150_000
SALT_TEXT = b"temeria:text:v1"
SALT_IMAGE = b"temeria:image:v1"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
CHECK_TEXT = "unlocked"
BLOCK = 4
FEED_LIMIT = 5
RELEVANT_LIMIT = 4
PREVIEW_CHARS = 100
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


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


class TextScrambler(HTMLParser):
    """Scramble every text node inside elements carrying data-scramble.

    Unlike a regex on leaf elements this keeps nested markup (paragraphs,
    links, images) intact while scrambling all readable text inside.
    """

    def __init__(self, table: dict[str, str]) -> None:
        super().__init__(convert_charrefs=False)
        self.table = table
        self.out: list[str] = []
        self.stack: list[tuple[str, bool]] = []
        self.scramble_depth = 0

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text() or f"<{tag}>"
        self.out.append(raw)
        if tag in VOID_TAGS:
            return
        entered = any(name == "data-scramble" for name, _ in attrs)
        self.stack.append((tag, entered))
        if entered:
            self.scramble_depth += 1

    def handle_startendtag(self, tag, attrs):
        self.out.append(self.get_starttag_text() or f"<{tag} />")

    def handle_endtag(self, tag):
        self.out.append(f"</{tag}>")
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for _, entered in self.stack[i:]:
                    if entered:
                        self.scramble_depth -= 1
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.out.append(scramble_text(data, self.table) if self.scramble_depth > 0 else data)

    def handle_entityref(self, name):
        self.out.append(f"&{name};")

    def handle_charref(self, name):
        self.out.append(f"&#{name};")

    def handle_comment(self, data):
        self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.out.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.out.append(f"<![{data}]>")


def scramble_html(html_text: str, password: str) -> str:
    table = substitution_table(derive_key(password, SALT_TEXT))
    parser = TextScrambler(table)
    parser.feed(html_text)
    parser.close()
    out = "".join(parser.out)

    check = scramble_text(CHECK_TEXT, table)
    if re.search(r"<body\b[^>]*\bdata-check=", out):
        out = re.sub(r'data-check="[^"]*"', f'data-check="{check}"', out, count=1)
    else:
        out = re.sub(r"<body\b", f'<body data-check="{check}"', out, count=1)
    return out


def crunch_image(src: Path, dst: Path, password: str) -> tuple[int, int]:
    key = derive_key(password, SALT_IMAGE)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir) / "native.png"
        cmd = [
            "magick",
            f"{src}[0]",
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
        scrambled_pixels = [pixels[perm[k]] for k in range(w * h)]

        scrambled_native = Image.new("P", (w, h))
        scrambled_native.putpalette(palette)
        scrambled_native.putdata(scrambled_pixels)
        # 4x nearest-neighbour: one native pixel becomes a 4x4 block. This is
        # exactly the 4x4-block permutation that unlock.js reverses.
        final = scrambled_native.resize((w * BLOCK, h * BLOCK), Image.Resampling.NEAREST)
        dst.parent.mkdir(parents=True, exist_ok=True)
        final.save(dst, format="PNG", optimize=True)
        return final.size


class SiteBuilder:
    def __init__(self, password: str) -> None:
        self.password = password
        self.images: dict[str, dict] = {}  # ref -> {out_name, width, height, src}

    def process_image_ref(self, ref: str) -> dict:
        ref = ref.strip().lstrip("./")
        if ref in self.images:
            return self.images[ref]
        src = (IMG_SRC_DIR / ref).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Image not found: src/img/{ref}")
        src.relative_to(IMG_SRC_DIR.resolve())  # path safety
        parts = list(Path(ref).with_suffix("").parts)
        out_name = "-".join(p.lower() for p in parts) + "-scrambled.png"
        dst = OUT_IMG_DIR / out_name
        width, height = crunch_image(src, dst, self.password)
        info = {"out_name": out_name, "width": width, "height": height, "src": src}
        self.images[ref] = info
        print(f"image  {ref} -> assets/img/{out_name} ({width}x{height}, {dst.stat().st_size} bytes)")
        return info

    def convert_markdown_images(self, body_html: str) -> tuple[str, dict | None]:
        first_image = None

        def repl(match: re.Match) -> str:
            tag = match.group(0)
            src_m = re.search(r'src="([^"]+)"', tag)
            if not src_m:
                return tag
            if re.match(r"^(https?:)?//", src_m.group(1)):
                return tag
            info = self.process_image_ref(src_m.group(1))
            nonlocal first_image
            if first_image is None:
                first_image = info
            return (
                f'<img class="post-photo" src="{{{{ROOT}}}}assets/img/{info["out_name"]}" '
                f'alt="" width="{info["width"]}" height="{info["height"]}" data-scramble-block="4">'
            )

        return re.sub(r"<img\b[^>]*/?>", repl, body_html), first_image

    def parse_post(self, path: Path) -> dict:
        text = path.read_text(encoding="utf-8")
        match = re.match(r"^\s*\+\+\+\s*\r?\n(.*?)\r?\n\+\+\+\s*\r?\n?(.*)$", text, re.S)
        if not match:
            raise ValueError(f"{path.name}: missing +++ TOML front matter")
        meta = tomllib.loads(match.group(1))
        body_md = match.group(2).strip()

        title = str(meta.get("title", "")).strip()
        if not title:
            raise ValueError(f"{path.name}: front matter needs a title")
        date_raw = str(meta.get("date", "")).strip()
        dm = re.fullmatch(r"(\d{4})-(\d{2})", date_raw)
        if not dm or not 1 <= int(dm.group(2)) <= 12:
            raise ValueError(f"{path.name}: date must be month-year as YYYY-MM, got {date_raw!r}")
        display_date = datetime.strptime(date_raw, "%Y-%m").strftime("%B %Y")

        stem = path.stem
        slug = re.sub(r"^\d{4}-\d{2}-", "", stem)
        slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
        if not slug:
            raise ValueError(f"{path.name}: could not derive a slug from the filename")

        body_html = markdown.markdown(body_md, extensions=["extra", "sane_lists"])
        body_html, first_image = self.convert_markdown_images(body_html)

        # Home page preview is always the first 100 characters of the post body.
        plain = re.sub(r"<[^>]+>", " ", body_html)
        plain = re.sub(r"\s+", " ", html.unescape(plain)).strip()
        excerpt = plain[:PREVIEW_CHARS].rstrip()
        if len(plain) > PREVIEW_CHARS:
            excerpt += "..."

        return {
            "path": path,
            "slug": slug,
            "title": title,
            "date_raw": date_raw,
            "display_date": display_date,
            "excerpt": excerpt,
            "body_html": body_html,
            "first_image": first_image,
        }

    def load_posts(self) -> list[dict]:
        posts = []
        for path in sorted(POSTS_DIR.glob("*.md")):
            if path.name.startswith("_"):
                continue
            posts.append(self.parse_post(path))
        posts.sort(key=lambda p: (p["date_raw"], p["path"].name), reverse=True)
        seen = set()
        for post in posts:
            if post["slug"] in seen:
                raise ValueError(f"Duplicate slug: {post['slug']}")
            seen.add(post["slug"])
        return posts

    @staticmethod
    def render_teaser(post: dict, root: str) -> str:
        href = f"{root}posts/{post['slug']}.html"
        if post["first_image"]:
            thumb = (
                f'<img class="teaser-photo" src="{root}assets/img/{post["first_image"]["out_name"]}" '
                f'alt="" width="{post["first_image"]["width"]}" height="{post["first_image"]["height"]}" '
                f'data-scramble-block="4">'
            )
        else:
            thumb = '<span class="teaser-photo" role="img" aria-label="Placeholder photo">Photo</span>'
        return (
            '<article class="post-teaser">\n'
            f'  <h2><a href="{href}" data-scramble>{html.escape(post["title"])}</a></h2>\n'
            f'  <p class="post-meta"><time data-scramble>{html.escape(post["display_date"])}</time></p>\n'
            f'  <a href="{href}" class="teaser-photo-link">{thumb}</a>\n'
            f'  <div class="excerpt" data-scramble>{html.escape(post["excerpt"])}</div>\n'
            f'  <p class="read-more"><a href="{href}">Read more &raquo;</a></p>\n'
            '</article>'
        )

    @staticmethod
    def render_relevant(posts: list[dict], root: str) -> str:
        items = []
        for post in posts[:RELEVANT_LIMIT]:
            items.append(
                f'    <li><a href="{root}posts/{post["slug"]}.html" data-scramble>{html.escape(post["title"])}</a></li>'
            )
        return "\n".join(items)

    def render_page(self, template: str, root: str, content: str, relevant: str) -> str:
        return template.replace("{{ROOT}}", root).replace("{{CONTENT}}", content).replace("{{RELEVANT}}", relevant)

    def build(self) -> None:
        if not TEMPLATE.exists():
            raise FileNotFoundError(f"Missing template: {TEMPLATE}")
        if not POSTS_DIR.is_dir():
            raise FileNotFoundError(f"Missing posts directory: {POSTS_DIR}")
        template = TEMPLATE.read_text(encoding="utf-8")
        posts = self.load_posts()

        # Home page
        feed = "\n\n".join(self.render_teaser(post, "") for post in posts[:FEED_LIMIT])
        home_content = (
            '<h1>Welcome!</h1>\n'
            '<!-- PLACEHOLDER COPY -->\n'
            '<p class="welcome-message">Placeholder welcome message. Here you will find our family updates, '
            'photographs and news from our life together.</p>\n'
            '<hr>\n'
            '<h2 class="column-heading">Latest from our homepage</h2>\n\n'
            f'{feed}'
        )
        home_html = self.render_page(template, "", home_content, self.render_relevant(posts, ""))
        OUT_INDEX.write_text(scramble_html(home_html, self.password), encoding="utf-8")
        print(f"wrote  index.html ({len(posts)} posts in feed)")

        # Post pages
        OUT_POSTS_DIR.mkdir(parents=True, exist_ok=True)
        written = set()
        for post in posts:
            content = (
                '<article class="post-full">\n'
                f'  <h1 data-scramble>{html.escape(post["title"])}</h1>\n'
                f'  <p class="post-meta"><time data-scramble>{html.escape(post["display_date"])}</time></p>\n'
                f'  <div class="post-full-body" data-scramble>\n{post["body_html"].replace("{{ROOT}}", "../")}\n  </div>\n'
                '  <p class="read-more"><a href="../index.html">&laquo; Back to home</a></p>\n'
                '</article>'
            )
            others = [p for p in posts if p["slug"] != post["slug"]]
            page_html = self.render_page(template, "../", content, self.render_relevant(others, "../"))
            out_path = OUT_POSTS_DIR / f"{post['slug']}.html"
            out_path.write_text(scramble_html(page_html, self.password), encoding="utf-8")
            written.add(out_path.name)
            print(f"wrote  posts/{out_path.name}")

        for old in OUT_POSTS_DIR.glob("*.html"):
            if old.name not in written:
                old.unlink()
                print(f"removed stale posts/{old.name}")


def load_env_file() -> None:
    """Load KEY=VALUE lines from the gitignored .env next to the repo."""
    path = ROOT / ".env"
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            os.environ.setdefault(key, value)


def main() -> int:
    load_env_file()
    args = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
    no_push = "--no-push" in sys.argv[1:]
    password = os.environ.get("SITE_PASSWORD") or (args[0] if args else "")
    if not password:
        print("Error: set SITE_PASSWORD in .env or the environment before building.", file=sys.stderr)
        return 2
    builder = SiteBuilder(password)
    builder.build()
    if not no_push and not publish_site():
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
