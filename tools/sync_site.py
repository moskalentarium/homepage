#!/usr/bin/env python3
"""One command to bring new Immich photos onto the site.

Steps:
  1. Fetch any new images from the Immich album configured in .env
     (IMMICH_ALBUM / IMMICH_URL / IMMICH_API_KEY) into src/img/.
  2. For every downloaded photo that no Markdown post references yet, write a
     draft post in src/posts/YYYY-MM-<name>.md using the photo's month-year.
  3. Rebuild the scrambled site (index.html, posts/*.html, assets/img).

Then edit the draft's title and story in src/posts/ and run
`python3 tools/build_site.py` or `bash tools/sync_and_build.sh` again.

Flags:
  --no-drafts  only fetch new photos and rebuild, do not create draft posts
  --force      re-download all photos in the album before rebuilding
  --no-push    rebuild locally only, do not git commit and push
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_site  # noqa: E402
import fetch_immich  # noqa: E402


def existing_refs() -> set[str]:
    refs: set[str] = set()
    posts_dir = ROOT / "src" / "posts"
    if not posts_dir.is_dir():
        return refs
    for md in posts_dir.glob("*.md"):
        if md.name.startswith("_"):
            continue
        text = md.read_text(encoding="utf-8")
        for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
            refs.add(Path(match.group(1).strip()).name)
    return refs


def make_drafts() -> int:
    manifest_path = ROOT / "src" / "immich.json"
    if not manifest_path.is_file():
        return 0
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return 0
    refs = existing_refs()
    posts_dir = ROOT / "src" / "posts"
    posts_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    assets = sorted(
        (manifest.get("assets") or {}).items(),
        key=lambda kv: str(kv[1].get("fileCreatedAt", "")),
    )
    for asset_id, record in assets:
        filename = record.get("filename", "")
        if not filename or filename in refs:
            continue
        created_at = str(record.get("fileCreatedAt") or "")
        month = created_at[:7] if re.fullmatch(r"\d{4}-\d{2}.*", created_at) else datetime.now().strftime("%Y-%m")
        original = str(record.get("originalFileName") or "")
        stem = Path(original).stem.lower()
        stem = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "photo"
        short = re.sub(r"[^a-z0-9]", "", asset_id.lower())[:8]
        target = posts_dir / f"{month}-{stem}.md"
        if target.exists():
            target = posts_dir / f"{month}-{stem}-{short}.md"
        counter = 2
        while target.exists():
            target = posts_dir / f"{month}-{stem}-{short}-{counter}.md"
            counter += 1
        body = (
            "+++\n"
            f'date = "{month}"\n'
            'title = "Post title goes here"\n'
            "+++\n\n"
            "Replace this paragraph with the story behind the picture.\n\n"
            f"![Photo]({filename})\n"
        )
        target.write_text(body, encoding="utf-8")
        refs.add(filename)
        created += 1
        print(f"draft  src/posts/{target.name}")
    return created


def main() -> int:
    build_site.load_env_file()
    args = sys.argv[1:]
    force = "--force" in args
    no_drafts = "--no-drafts" in args

    # fetch_immich.main reads --force from sys.argv itself.
    fetch_args_backup = sys.argv[:]
    sys.argv = [sys.argv[0]] + (["--force"] if force else [])
    try:
        rc = fetch_immich.main()
    finally:
        sys.argv = fetch_args_backup
    if rc != 0:
        return rc

    if not no_drafts:
        make_drafts()

    password = os.environ.get("SITE_PASSWORD")
    if not password:
        print("Error: set SITE_PASSWORD in .env or the environment before building.", file=sys.stderr)
        return 2
    build_site.SiteBuilder(password).build()
    if "--no-push" not in args and not build_site.publish_site():
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
