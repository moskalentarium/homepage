# Temeria

Artem and Meredith's website. Plain HTML, CSS and one small JavaScript file for the password gate. No build framework, no trackers. Served at spevandy.info.

The layout is built from `OandJ-Example.html`: header, horizontal navigation bar (Home + password section), main column, right column with Relevant box and About this site, footer with a single Return home link. Times New Roman, black and white.

## Files

- `index.html`, `index-ru.html`, `index-sp.html` — generated home pages in English, Russian and Spanish. Do not edit by hand.
- `posts/<slug>.html`, `<slug>-ru.html`, `<slug>-sp.html` — generated full post pages per language. Do not edit by hand.
- `styles.css` — all styling.
- `unlock.js` — password gate: unscrambles post texts and pictures with WebCrypto.
- `tools/build_site.py` — build script: renders Markdown posts, translates posts and interface into Russian and Spanish, crunches pictures, scrambles everything, writes `index*.html`, `posts/*.html`, `assets/img/*-scrambled.png`, then commits and pushes them along with `src/posts/`.
- `tools/publish_site.py` — stages the generated site files and `src/posts`, commits and pushes to origin/main.
- `tools/fetch_immich.py` — pulls photos from an Immich album into `src/img/`.
- `tools/sync_site.py` — one-command flow: fetch new Immich photos, create draft posts for new photos, rebuild the site, commit and push.
- `tools/sync_and_build.sh` — shell wrapper for `tools/sync_site.py`, accepts the same flags.
- `tools/UltraCrunchatize_800percent.sh` — the example image pipeline this build follows.
- `requirements.txt` — Python packages for the build (`markdown`, `Pillow`), plus system `magick` (ImageMagick).
- `.env.example` — template for local secrets. Copy to `.env` and fill in. `.env` is gitignored.
- `src/posts/` — tracked in git: one `.md` file per post, plus `_template.md`. Obsidian config and trash are ignored.
- `src/templates/base.html`, `src/img/`, `src/immich.json` — local only, gitignored. Originals and templates never deploy.
- `src/` — other local source stays out of git. Plaintext posts in `src/posts/` are committed to the repository, while the deployed pages remain scrambled.
- `CNAME` — GitHub Pages custom domain setting. Never delete `CNAME`.
- `_config.yml` — GitHub Pages build settings. Excludes `src/`, `tools/`, README and other repo files so only the generated scrambled pages are published. Jekyll runs for this, so `.nojekyll` must not come back.

## Secrets (.env)

`.env` in the repo root is gitignored along with `.env.*` (except `.env.example`), `*.key`, `*.pem` and `secrets*`. Never commit real keys.

Paste your Immich API key into `/home/artem/Documents/homepage/.env`:

    IMMICH_URL=http://192.168.1.200:2283
    IMMICH_API_KEY=paste-the-key-here
    IMMICH_ALBUM=Website
    SITE_PASSWORD=your site passphrase

Both `tools/build_site.py` and `tools/fetch_immich.py` load `.env` automatically. Environment variables already set in the shell take precedence.

## Writing a post

Copy `src/posts/_template.md` to `src/posts/YYYY-MM-slug.md` (for example `2026-12-christmas-card.md`). Front matter is TOML, dates are month-year only:

    +++
    date = "2026-12"
    title = "Christmas Card 2026"
    +++

    Body text in Markdown. Pictures: save the original in `src/img/` and write
    `![Caption](filename.jpg)` in the body.

- The home page preview is not a separate field. It is taken automatically from the first 100 characters of the post body.
- `date` must be `YYYY-MM` and displays as "December 2026".
- Filename after the `YYYY-MM-` prefix becomes the URL slug (`posts/christmas-card.html`).
- First picture in the body becomes the preview thumbnail on the home page.
- Files starting with `_` are skipped, so `_template.md` is never published.
- Posts sort newest first by date. Home shows the latest 5 previews, each linking to its own page. Relevant lists other posts.

Put photos in `src/img/` (original file) and reference them by filename. The build crunches every referenced image to fit 200x200, Floyd-Steinberg dithers to 256 colors, upscales 4x (so each source pixel is a 4x4 block), scrambles blocks, and writes `assets/img/<name>-scrambled.png`. Every build regenerates every referenced scrambled picture from `src/img/`, so deleting `assets/img/*.png` is never needed. Unreferenced `*-scrambled.png` files are removed automatically. Output is always a multiple of 4. Re-encoding to PNG strips EXIF and GPS data.

Image settings can be changed in `.env` without editing code: `IMAGE_MAX` (default 200, the resize box), `IMAGE_COLORS` (default 256) and `IMAGE_DITHER` (default `FloydSteinberg`). Then run `bash tools/sync_and_build.sh` to rescramble every referenced photo with the new settings.

## Building

    python3 tools/build_site.py

Uses `SITE_PASSWORD` from `.env` (or `SITE_PASSWORD=... python3 tools/build_site.py`). Rewrites `index.html`, `posts/*.html` and referenced `assets/img/*-scrambled.png`, then commits those generated files plus `src/posts/` to git and pushes to `origin/main` automatically. Pass `--no-push` to build locally without committing or pushing. Commit edits to scripts and docs yourself; `src/img`, `src/templates` and `.env` stay out of git.

## Fetching from Immich

Immich runs at `http://192.168.1.200:2283`. Create an API key in Immich account settings (Account Settings → API Keys), paste it into `.env` as `IMMICH_API_KEY`, and set `IMMICH_ALBUM` to the album name or id:

    python3 tools/fetch_immich.py

- `IMMICH_URL` and `IMMICH_ALBUM` also live in `.env`; `--force` re-downloads existing assets.
- Downloads each image at preview size into `src/img/immich-<shortid>-<name>.<ext>`, keeps `src/immich.json` as a manifest, and skips assets already present.
- Reference downloaded photos in a post as `![Caption](immich-12345678-name.jpg)`, then run the build.
- Album assets are read via `GET /api/albums`, `GET /api/albums/{id}`, and `GET /api/assets/{id}/thumbnail?size=preview` with `x-api-key` (verified against Immich 3.4.2; endpoints vary slightly by version). Plaintext originals stay in `src/` and never deploy.

### Automating the whole photo flow

Add photos to the Website album in Immich, then run:

    bash tools/sync_and_build.sh

or `python3 tools/sync_site.py` directly. It fetches new photos from the album into `src/img/`, creates a draft Markdown post in `src/posts/` for each new photo (named `YYYY-MM-<original name>.md`, dated by the photo's month-year, with `![Photo](immich-...)` already inside), rebuilds the scrambled site, and commits and pushes the generated site files plus `src/posts/`. After every run, `sync_and_build.sh` shows a desktop notification: "Temeria updated" with the commit message after a push, "Temeria is up to date" with "Nothing new to publish." when there was nothing to push, or "Temeria update failed" on an error. With `--no-push`, no notification is shown. Edit the draft's title and body afterwards, then run `bash tools/sync_and_build.sh` again to rebuild and publish. `--no-drafts` fetches and rebuilds without creating drafts; `--force` re-downloads everything in the album first; `--no-push` builds locally without committing or pushing.

Writing workflow in short: edit or add a post in `src/posts/` (Obsidian works), save, run `bash tools/sync_and_build.sh` (or `python3 tools/build_site.py`). Date, filename, preview, images, scrambling, build, commit and push are handled for you. Prose remains the one manual part.

## Languages and translation

Every page gets three language buttons: EN, RU and SP, placed directly above the Relevant box. EN is the source language. RU is Russian and SP is Spanish (files use the `-sp` suffix and `<html lang="es">`).

At build time `tools/build_site.py` translates post titles, month-year dates, post bodies, previews and the interface strings (nav, Password, buttons, messages, Relevant, About this site, footer) through Google Translate's public endpoint `translate.googleapis.com`. No API key is needed. Translations are cached in the local gitignored file `src/translations.json`, so repeat builds make no network calls and only new or edited text is retranslated. If Google cannot be reached after retries, the build warns and keeps English text for the untranslated strings rather than failing the update, and it retries on the next build.

Translated text is scrambled like the English text, with a scramble alphabet that includes accented Latin and Cyrillic letters. The browser decodes it after the password check, and language buttons switch between the matching translated page (for example `posts/artem-had-a-surgery.html`, `-ru.html`, `-sp.html`).

## How scrambling works

Password -> PBKDF2-SHA256 (150,000 iterations, separate salts for text and images) -> 32-byte key -> xorshift32 random stream.

- Texts: every text node inside an element carrying `data-scramble` gets a keyed monoalphabetic substitution over Latin letters, digits, accented Latin and Cyrillic letters. Nested markup survives, so full post pages with paragraphs and links scramble and unscramble intact. Spacing and punctuation stay put. Covers post titles, month-year dates, previews, post bodies and Relevant links in all three languages.
- Pictures: 4x4 block permutation on the crunched PNG. `unlock.js` reverses it on a canvas.
- `unlock.js` checks the password against a scrambled token in `<body data-check="...">` first.
- The unlocked state is remembered per browser tab in `sessionStorage` (`temeria:password`), so clicking a post link keeps the new page unlocked without asking again. It is cleared by the Lock button and when the tab closes. No cookie is used because cookies are sent to the server with every request; this secret stays in the browser. Change `sessionStorage` to `localStorage` in `unlock.js` if it should survive closing the tab.

This is a client-side lock: casual visitors and search engines cannot read posts or see pictures, but anyone can brute-force the password offline. Not for secrets. Use a strong passphrase.

## Local preview

    python3 -m http.server 8000

Then open http://localhost:8000. WebCrypto needs http://localhost or https; `file://` may not unlock.

## Deploying (GitHub Pages)

The repo is `git@github.com:moskalentarium/homepage.git`, branch `main`.
GitHub Pages must be enabled once in repo Settings → Pages → Source: Deploy from branch `main`, folder `/ (root)`.
The `CNAME` file sets the custom domain automatically.

### DNS at Squarespace (Domains → DNS settings → Custom records)

Leave MX, SPF and TXT records untouched. Only web records change.

| Host | Type | Value |
|---|---|---|
| `@` | A | `185.199.108.153` |
| `@` | A | `185.199.109.153` |
| `@` | A | `185.199.110.153` |
| `@` | A | `185.199.111.153` |
| `www` | CNAME | `moskalentarium.github.io` |

The `www` CNAME currently points at `ghs.googlehosted.com` (old Google Site). Replacing it is the cutover.
Rollback: point `www` back at `ghs.googlehosted.com`.

After DNS resolves, enable "Enforce HTTPS" in GitHub Pages settings once the certificate is issued.
