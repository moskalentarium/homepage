#!/usr/bin/env python3
"""Fetch photos from an Immich album into src/img/immich/.

Environment variables:
  IMMICH_URL       Immich base URL (default http://192.168.1.200:2283)
  IMMICH_API_KEY   Read API key from Immich account settings (required)
  IMMICH_ALBUM     Album name or album id in Immich (required)

Each image asset is downloaded at preview size (JPEG/WebP from Immich, no EXIF
to worry about) into src/img/immich/immich-<short id>.<ext>. A manifest in
src/immich.json records asset ids and files so repeat runs skip what is already
there. Pass --force to re-download everything.

Usage:
  IMMICH_API_KEY='...' IMMICH_ALBUM='Website' python3 tools/fetch_immich.py
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "src" / "img" / "immich"
MANIFEST = ROOT / "src" / "immich.json"
DEFAULT_URL = "http://192.168.1.200:2283"
EXT_BY_TYPE = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


class ImmichError(RuntimeError):
    pass


class Client:
    def __init__(self, base_url: str, api_key: str) -> None:
        base = base_url.rstrip("/")
        if not base.startswith(("http://", "https://")):
            base = "http://" + base
        self.base = base
        self.api_key = api_key

    def request(self, path: str, params: dict | None = None, data: dict | None = None) -> tuple[bytes, str]:
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"x-api-key": self.api_key, "Accept": "application/json, */*"}
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")[:300]
            if err.code in (401, 403):
                raise ImmichError(f"Immich rejected the API key (HTTP {err.code}). Check IMMICH_API_KEY.") from err
            raise ImmichError(f"HTTP {err.code} for {path}: {detail}") from err
        except urllib.error.URLError as err:
            raise ImmichError(f"Cannot reach Immich at {self.base}: {err.reason}") from err

    def get_json(self, path: str, params: dict | None = None):
        raw, _ = self.request(path, params)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as err:
            raise ImmichError(f"Non-JSON response from {path}") from err

    def post_json(self, path: str, data: dict):
        raw, _ = self.request(path, data=data)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as err:
            raise ImmichError(f"Non-JSON response from {path}") from err


def resolve_album(client: Client, album_ref: str) -> dict:
    albums = client.get_json("/api/albums")
    if not isinstance(albums, list):
        raise ImmichError("Unexpected response from /api/albums")
    for album in albums:
        if album.get("id") == album_ref:
            return album
    for album in albums:
        if str(album.get("albumName", "")).strip().lower() == album_ref.strip().lower():
            return album
    names = ", ".join(f"{a.get('albumName')!r} ({a.get('id')})" for a in albums) or "none"
    raise ImmichError(f"Album {album_ref!r} not found. Available albums: {names}")


def album_assets(client: Client, album: dict) -> list[dict]:
    album_id = album["id"]
    detail = client.get_json(f"/api/albums/{album_id}")
    assets = detail.get("assets") if isinstance(detail, dict) else None
    if isinstance(assets, list) and assets:
        return assets
    # Some Immich versions omit assets from the album endpoint. Fall back to
    # metadata search, paging until exhausted.
    collected: list[dict] = []
    page = 1
    while True:
        try:
            result = client.post_json(
                "/api/search/metadata",
                {"albumIds": [album_id], "page": page, "size": 500, "type": "IMAGE"},
            )
        except ImmichError:
            break
        items = []
        if isinstance(result, dict):
            items = (result.get("assets") or {}).get("items") or result.get("items") or []
        if not items:
            break
        collected.extend(items)
        if len(items) < 500:
            break
        page += 1
    return collected


def safe_stem(name: str, asset_id: str) -> str:
    stem = Path(name or "").stem
    stem = re.sub(r"[^a-z0-9-]+", "-", stem.lower()).strip("-")
    short = re.sub(r"[^a-z0-9]", "", asset_id.lower())[:8]
    return f"immich-{short}" if not stem else f"immich-{short}-{stem}"[:80]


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
    url = os.environ.get("IMMICH_URL") or DEFAULT_URL
    api_key = os.environ.get("IMMICH_API_KEY", "")
    album_ref = os.environ.get("IMMICH_ALBUM", "")
    force = "--force" in sys.argv[1:]
    if not api_key:
        print("Error: set IMMICH_API_KEY (create an API key in Immich account settings).", file=sys.stderr)
        return 2
    if not album_ref:
        print("Error: set IMMICH_ALBUM to the album name or album id.", file=sys.stderr)
        return 2

    client = Client(url, api_key)
    try:
        album = resolve_album(client, album_ref)
        assets = album_assets(client, album)
    except ImmichError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1

    images = [a for a in assets if str(a.get("type", "")).upper() == "IMAGE"]
    images.sort(key=lambda a: str(a.get("fileCreatedAt", "")))
    print(f"Album {album.get('albumName')!r} ({album['id']}): {len(assets)} asset(s), {len(images)} image(s)")

    manifest = {}
    if MANIFEST.exists():
        try:
            manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
    records = manifest.setdefault("assets", {})
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    downloaded = 0
    skipped = 0
    for asset in images:
        asset_id = str(asset.get("id", ""))
        if not asset_id:
            continue
        record = records.get(asset_id)
        if not force and record and (OUT_DIR / record["filename"]).exists():
            skipped += 1
            continue
        try:
            data, content_type = client.request(
                f"/api/assets/{asset_id}/thumbnail", {"size": "preview"}
            )
        except ImmichError as err:
            print(f"  skip {asset_id}: {err}", file=sys.stderr)
            continue
        ext = EXT_BY_TYPE.get(content_type.split(";")[0].strip().lower(), ".jpg")
        stem = safe_stem(str(asset.get("originalFileName", "")), asset_id)
        filename = stem + ext
        (OUT_DIR / filename).write_bytes(data)
        records[asset_id] = {
            "filename": filename,
            "originalFileName": asset.get("originalFileName"),
            "fileCreatedAt": asset.get("fileCreatedAt"),
            "width": asset.get("width"),
            "height": asset.get("height"),
        }
        downloaded += 1
        print(f"  fetched {filename} ({len(data)} bytes) <- {asset.get('originalFileName')}")

    manifest["album"] = {"id": album.get("id"), "name": album.get("albumName"), "url": url}
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Done: {downloaded} fetched, {skipped} already present. Manifest: src/immich.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
