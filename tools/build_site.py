#!/usr/bin/env python3
"""Build the scrambled static site for Temeria (Artem and Meredith's website).

Sources (local only, gitignored under src/):
  src/templates/base.html   page shell (header, nav bar, right column, footer)
  src/posts/*.md            one Markdown file per post (files starting with _ skipped)
  src/img/**                original pictures referenced from posts

Outputs (committed, deployed):
  index.html, index-ru.html, index-sp.html   home pages in EN / RU / SP
  posts/<slug>.html, <slug>-ru.html, <slug>-sp.html   one page per post per language
  assets/img/*-scrambled.png  crunched, scrambled pictures

Post text is translated at build time from English into Russian and Spanish using
Google Translate's public endpoint. Translations are cached in src/translations.json
so repeat builds do not call the service again for unchanged text.

Per picture: downscale to fit 200x200, Floyd-Steinberg dither to 256 colors,
upscale 4x nearest-neighbour, permute pixels in 4x4 blocks with a key derived
from the password (PBKDF2-SHA256). Post titles, dates, text and links (English
and translated) are substituted with a keyed cipher. unlock.js reverses both.

Usage:
    SITE_PASSWORD='...' python3 tools/build_site.py [--no-push]

After a successful build the generated files (index*.html, posts/, assets/img/)
plus src/posts/ are committed and pushed to origin/main unless --no-push is passed.
"""

import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.parse
import urllib.request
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
TRANSLATION_CACHE = SRC_DIR / "translations.json"
OUT_POSTS_DIR = ROOT / "posts"
OUT_IMG_DIR = ROOT / "assets" / "img"

ITERATIONS = 150_000
SALT_TEXT = b"temeria:text:v1"
SALT_IMAGE = b"temeria:image:v1"
# Latin letters, digits, common accented Latin and Cyrillic letters. Must match
# the ALPHABET constant in unlock.js byte for byte.
ALPHABET = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ"
    "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя"
)
CHECK_TEXT = "unlocked"
BLOCK = 4
FEED_LIMIT = 5
RELEVANT_LIMIT = 4
PREVIEW_CHARS = 100
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
TRANSLATE_LIMIT = 4500
IMAGE_MAX = 200
IMAGE_COLORS = 256
IMAGE_DITHER = "FloydSteinberg"
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

LANGUAGES = [
    {"code": "en", "label": "EN", "html": "en", "suffix": "", "google": None},
    {"code": "ru", "label": "RU", "html": "ru", "suffix": "-ru", "google": "ru"},
    {"code": "sp", "label": "SP", "html": "es", "suffix": "-sp", "google": "es"},
]

UI_STRINGS = {
    "skip": "Skip to content",
    "meta": "Temeria, Artem and Meredith's website.",
    "home": "Home",
    "password": "Password",
    "unlock": "Unlock",
    "lock": "Lock",
    "relevant": "Relevant",
    "about_bar": "About this site",
    "about": "Placeholder text about this site. Replace with a sentence or two about who we are and what we share here.",
    "return_home": "Return home",
    "welcome_heading": "Welcome!",
    "welcome_message": "Placeholder welcome message. Here you will find our family updates, photographs and news from our life together.",
    "latest": "Latest from our homepage",
    "read_more": "Read more",
    "back_home": "Back to home",
    "placeholder_photo": "Placeholder photo",
    "photo": "Photo",
    "language": "Language",
    "msg_empty": "Enter the password first.",
    "msg_checking": "Checking...",
    "msg_wrong": "Incorrect password.",
    "msg_failed": "Could not unlock",
    "msg_unlocked": "Unlocked.",
    "msg_locked": "Locked.",
}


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


def preview_from_html(body_html: str) -> str:
    plain = re.sub(r"<[^>]+>", " ", body_html)
    plain = re.sub(r"\s+", " ", html.unescape(plain)).strip()
    excerpt = plain[:PREVIEW_CHARS].rstrip()
    if len(plain) > PREVIEW_CHARS:
        excerpt += "..."
    return excerpt


class Translator:
    """Google Translate lookup with a local JSON cache keyed by text + target."""

    def __init__(self) -> None:
        self.cache: dict[str, str] = {}
        if TRANSLATION_CACHE.exists():
            try:
                self.cache = json.loads(TRANSLATION_CACHE.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.cache = {}
        self.dirty = False
        self.calls = 0
        self.offline = False

    @staticmethod
    def _key(text: str, target: str) -> str:
        return hashlib.sha256(f"{target}\0{text}".encode("utf-8")).hexdigest()

    def _fetch(self, text: str, target: str) -> str | None:
        query = urllib.parse.urlencode({"client": "gtx", "sl": "en", "tl": target, "dt": "t", "q": text})
        request = urllib.request.Request(
            f"{TRANSLATE_URL}?{query}",
            headers={"User-Agent": "Mozilla/5.0 TemeriaBuild/1.0"},
        )
        last_error = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = json.loads(response.read().decode("utf-8"))
                self.calls += 1
                return "".join(segment[0] for segment in data[0] if segment and segment[0])
            except Exception as err:  # network error, rate limit, bad JSON
                last_error = err
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        print(
            f"warning: Google Translate failed for {target} ({last_error}); "
            "keeping the original English text for this run. It will retry on the next build.",
            file=sys.stderr,
        )
        return None

    def translate(self, text: str, target: str) -> str:
        if not text or not text.strip():
            return text
        key = self._key(text, target)
        if key in self.cache:
            return self.cache[key]
        if self.offline:
            return text
        if len(text) > TRANSLATE_LIMIT:
            parts = [p for p in re.split(r"(?<=</p>|</h2>|</h3>|</li>|</blockquote>)\s*", text) if p]
            pieces: list[str] = []
            chunk = ""
            for part in parts:
                if chunk and len(chunk) + len(part) + 1 > TRANSLATE_LIMIT:
                    pieces.append(self.translate(chunk, target))
                    chunk = part
                else:
                    chunk = f"{chunk}\n{part}" if chunk else part
            if chunk:
                pieces.append(self.translate(chunk, target))
            result = "\n".join(pieces)
        else:
            result = self._fetch(text, target)
            if result is None:
                self.offline = True
                return text
        self.cache[key] = result
        self.dirty = True
        return result

    def save(self) -> None:
        if self.dirty:
            TRANSLATION_CACHE.parent.mkdir(parents=True, exist_ok=True)
            TRANSLATION_CACHE.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
            self.dirty = False


def translate_batch(translator: Translator, items: list[str], target: str) -> list[str]:
    """Translate a list of short strings with one request by wrapping each in <p>."""
    if not items:
        return []
    wrapped = "\n".join(f"<p>{html.escape(item)}</p>" for item in items)
    translated = translator.translate(wrapped, target)
    parts = re.findall(r"<p>(.*?)</p>", translated, re.S)
    if len(parts) == len(items):
        return [html.unescape(re.sub(r"<[^>]+>", "", part)).strip() for part in parts]
    return [translator.translate(item, target) for item in items]


def crunch_image(
    src: Path,
    dst: Path,
    password: str,
    image_max: int = IMAGE_MAX,
    image_colors: int = IMAGE_COLORS,
    image_dither: str = IMAGE_DITHER,
) -> tuple[int, int]:
    key = derive_key(password, SALT_IMAGE)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir) / "native.png"
        cmd = [
            "magick",
            f"{src}[0]",
            "-auto-orient",
            "-resize", f"{image_max}x{image_max}>",
            "-dither", image_dither,
            "-colors", str(image_colors),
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
        self.translator = Translator()
        self.ui: dict[str, dict[str, str]] = {}
        self.image_max = int(os.environ.get("IMAGE_MAX", str(IMAGE_MAX)))
        self.image_colors = int(os.environ.get("IMAGE_COLORS", str(IMAGE_COLORS)))
        self.image_dither = os.environ.get("IMAGE_DITHER", IMAGE_DITHER)
        if self.image_max < BLOCK or self.image_colors < 2:
            raise ValueError("IMAGE_MAX must be at least 4 and IMAGE_COLORS at least 2")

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
        width, height = crunch_image(
            src,
            dst,
            self.password,
            image_max=self.image_max,
            image_colors=self.image_colors,
            image_dither=self.image_dither,
        )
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

        return {
            "path": path,
            "slug": slug,
            "title": title,
            "date_raw": date_raw,
            "display_date": display_date,
            "excerpt": preview_from_html(body_html),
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

    def ui_for(self, lang: dict) -> dict[str, str]:
        code = lang["code"]
        if code in self.ui:
            return self.ui[code]
        if lang["google"] is None:
            ui = dict(UI_STRINGS)
        else:
            keys = list(UI_STRINGS.keys())
            translated = translate_batch(self.translator, [UI_STRINGS[k] for k in keys], lang["google"])
            ui = {
                key: (value if value.strip() else UI_STRINGS[key])
                for key, value in zip(keys, translated)
            }
        self.ui[code] = ui
        return ui

    def translated_posts(self, posts: list[dict], lang: dict) -> list[dict]:
        if lang["google"] is None:
            return [dict(post) for post in posts]
        target = lang["google"]
        items = [post["title"] for post in posts] + [post["display_date"] for post in posts]
        translated = translate_batch(self.translator, items, target)
        titles = translated[: len(posts)]
        dates = translated[len(posts):]
        views = []
        for post, title, date in zip(posts, titles, dates):
            body_html = self.translator.translate(post["body_html"], target)
            views.append(
                {
                    **post,
                    "title": title or post["title"],
                    "display_date": date or post["display_date"],
                    "body_html": body_html,
                    "excerpt": preview_from_html(body_html),
                }
            )
        return views

    def render_teaser(self, post: dict, root: str, lang: dict, ui: dict[str, str]) -> str:
        href = f"{root}posts/{post['slug']}{lang['suffix']}.html"
        if post["first_image"]:
            thumb = (
                f'<img class="teaser-photo" src="{root}assets/img/{post["first_image"]["out_name"]}" '
                f'alt="" width="{post["first_image"]["width"]}" height="{post["first_image"]["height"]}" '
                f'data-scramble-block="4">'
            )
        else:
            thumb = (
                f'<span class="teaser-photo" role="img" aria-label="{html.escape(ui["placeholder_photo"], quote=True)}">'
                f'{html.escape(ui["photo"])}</span>'
            )
        return (
            '<article class="post-teaser">\n'
            f'  <h2><a href="{href}" data-scramble>{html.escape(post["title"])}</a></h2>\n'
            f'  <p class="post-meta"><time data-scramble>{html.escape(post["display_date"])}</time></p>\n'
            f'  <a href="{href}" class="teaser-photo-link">{thumb}</a>\n'
            f'  <div class="excerpt" data-scramble>{html.escape(post["excerpt"])}</div>\n'
            f'  <p class="read-more"><a href="{href}">{html.escape(ui["read_more"])} &raquo;</a></p>\n'
            '</article>'
        )

    @staticmethod
    def render_relevant(posts: list[dict], root: str, lang: dict) -> str:
        items = []
        for post in posts[:RELEVANT_LIMIT]:
            items.append(
                f'    <li><a href="{root}posts/{post["slug"]}{lang["suffix"]}.html" data-scramble>'
                f'{html.escape(post["title"])}</a></li>'
            )
        return "\n".join(items)

    @staticmethod
    def render_lang_switch(kind: str, slug: str | None, root: str, current: dict, ui: dict[str, str]) -> str:
        links = []
        for lang in LANGUAGES:
            if kind == "home":
                href = f"{root}index{lang['suffix']}.html"
            else:
                href = f"{root}posts/{slug}{lang['suffix']}.html"
            active = ' aria-current="page"' if lang["code"] == current["code"] else ""
            links.append(f'  <a href="{href}"{active}>{lang["label"]}</a>')
        return (
            f'<div class="lang-switch" role="navigation" aria-label="{html.escape(ui["language"], quote=True)}">\n'
            + "\n".join(links)
            + "\n</div>"
        )

    def render_page(
        self,
        template: str,
        root: str,
        lang: dict,
        ui: dict[str, str],
        content: str,
        relevant: str,
        lang_switch: str,
    ) -> str:
        values = {
            "{{ROOT}}": root,
            "{{LANG}}": lang["html"],
            "{{LANG_SUFFIX}}": lang["suffix"],
            "{{CONTENT}}": content,
            "{{RELEVANT}}": relevant,
            "{{LANG_SWITCH}}": lang_switch,
        }
        for key, value in ui.items():
            values["{{T_" + key.upper() + "}}"] = html.escape(value, quote=True)
        out = template
        for key, value in values.items():
            out = out.replace(key, value)
        leftover = re.search(r"\{\{[A-Z_]+\}\}", out)
        if leftover:
            raise ValueError(f"Unreplaced template placeholder: {leftover.group(0)}")
        return out

    def build(self) -> None:
        if not TEMPLATE.exists():
            raise FileNotFoundError(f"Missing template: {TEMPLATE}")
        if not POSTS_DIR.is_dir():
            raise FileNotFoundError(f"Missing posts directory: {POSTS_DIR}")
        template = TEMPLATE.read_text(encoding="utf-8")
        posts = self.load_posts()

        OUT_POSTS_DIR.mkdir(parents=True, exist_ok=True)
        written_posts = set()
        for lang in LANGUAGES:
            ui = self.ui_for(lang)
            views = self.translated_posts(posts, lang)

            feed = "\n\n".join(self.render_teaser(post, "", lang, ui) for post in views[:FEED_LIMIT])
            home_content = (
                f'<h1>{html.escape(ui["welcome_heading"])}</h1>\n'
                '<!-- PLACEHOLDER COPY -->\n'
                f'<p class="welcome-message">{html.escape(ui["welcome_message"])}</p>\n'
                '<hr>\n'
                f'<h2 class="column-heading">{html.escape(ui["latest"])}</h2>\n\n'
                f'{feed}'
            )
            home_html = self.render_page(
                template,
                "",
                lang,
                ui,
                home_content,
                self.render_relevant(views, "", lang),
                self.render_lang_switch("home", None, "", lang, ui),
            )
            home_path = ROOT / f"index{lang['suffix']}.html"
            home_path.write_text(scramble_html(home_html, self.password), encoding="utf-8")
            print(f"wrote  {home_path.name} ({len(views)} posts in feed)")

            for post in views:
                content = (
                    '<article class="post-full">\n'
                    f'  <h1 data-scramble>{html.escape(post["title"])}</h1>\n'
                    f'  <p class="post-meta"><time data-scramble>{html.escape(post["display_date"])}</time></p>\n'
                    f'  <div class="post-full-body" data-scramble>\n'
                    f'{post["body_html"].replace("{{ROOT}}", "../")}\n  </div>\n'
                    f'  <p class="read-more"><a href="../index{lang["suffix"]}.html">&laquo; '
                    f'{html.escape(ui["back_home"])}</a></p>\n'
                    '</article>'
                )
                others = [p for p in views if p["slug"] != post["slug"]]
                page_html = self.render_page(
                    template,
                    "../",
                    lang,
                    ui,
                    content,
                    self.render_relevant(others, "../", lang),
                    self.render_lang_switch("post", post["slug"], "../", lang, ui),
                )
                out_path = OUT_POSTS_DIR / f"{post['slug']}{lang['suffix']}.html"
                out_path.write_text(scramble_html(page_html, self.password), encoding="utf-8")
                written_posts.add(out_path.name)
                print(f"wrote  posts/{out_path.name}")

        for old in OUT_POSTS_DIR.glob("*.html"):
            if old.name not in written_posts:
                old.unlink()
                print(f"removed stale posts/{old.name}")

        expected_images = {info["out_name"] for info in self.images.values()}
        for old in OUT_IMG_DIR.glob("*-scrambled.png"):
            if old.name not in expected_images:
                old.unlink()
                print(f"removed stale assets/img/{old.name}")

        self.translator.save()
        if self.translator.calls:
            print(f"translated {self.translator.calls} text(s) with Google Translate")
        else:
            print("translations loaded from cache")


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
