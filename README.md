# spevandy.info

Personal family homepage. Plain HTML, CSS and one small JavaScript file for the password gate. No build framework, no trackers.

The layout is built from `OandJ-Example.html`, kept in the repo as the structural reference. Class names follow that file: `.site-shell`, `.site-header`, `.column-layout`, `.left-column`, `.main-column`, `.right-column`, `.post-teaser`, `.section-bar`, `.sidebar-panel`.

## Files

- `index.html` — the generated, scrambled page. Do not edit by hand.
- `styles.css` — all styling. Times New Roman throughout, black and white only.
- `unlock.js` — password gate: unscrambles post texts and pictures with WebCrypto.
- `tools/scramble_site.py` — build script: crunches pictures and scrambles texts, writing `index.html` and `assets/img/*-scrambled.png`.
- `tools/UltraCrunchatize_800percent.sh` — the example image pipeline this build follows.
- `assets/img/ulo5gy0-scrambled.png` — test picture, scrambled.
- `OandJ-Example.html` — reference markup. Do not edit.
- `src/` — local plaintext source (`src/index.html` and `src/img/`). Gitignored on purpose so plaintext never lands in the public repo.
- `CNAME` and `.nojekyll` — GitHub Pages settings. Never delete `CNAME`.

## How scrambling works

Password -> PBKDF2-SHA256 (150,000 iterations, separate salts for text and images) -> 32-byte key -> xorshift32 random stream.

- Texts: every element with a `data-scramble` attribute gets a keyed monoalphabetic substitution over `A-Z a-z 0-9`. Spacing, punctuation and markup stay intact, so the locked page keeps its layout. Covers post titles, post dates, excerpts and the Relevant links.
- Pictures: downscale to fit inside 200x200, Floyd-Steinberg dither to 256 colors, then upscale 4x nearest-neighbour so every source pixel is a 4x4 block. Pixels are then permuted in 4x4 blocks with the image key. `unlock.js` reverses the permutation on a canvas.
- `unlock.js` checks the password against a scrambled token in `<body data-check="...">` before revealing anything.
- The default test password is `spevandy`. It is a placeholder. Set a real one with `SITE_PASSWORD` when building.

This is a client-side lock: it keeps casual visitors and search engines from reading posts or seeing pictures, but anyone who downloads the page can brute-force the password offline. It is not a substitute for real encryption for sensitive material. Use a strong passphrase.

## Editing content

Edit `src/index.html` (plaintext) and put original pictures in `src/img/`. Then rebuild with the password you want:

    SITE_PASSWORD='your passphrase' python3 tools/scramble_site.py

That rewrites `index.html` and every `assets/img/<name>-scrambled.png`. Commit the output, not `src/`.

### Adding a picture

1. Copy the original into `src/img/Name.png`.
2. Reference its scrambled output in `src/index.html`:

```html
<img class="teaser-photo" src="assets/img/name-scrambled.png" alt="" width="800" height="500" data-scramble-block="4">
```

The script prints the final `WxH`; use those numbers in `width`/`height`. Output width and height are always a multiple of 4.

### Adding or changing post text

Wrap the text element with `data-scramble` in `src/index.html`, for example:

```html
<h2><a href="#" data-scramble>Post title</a></h2>
<div class="excerpt" data-scramble>Short preview text.</div>
```

Leave UI text (Welcome, Read more, navigation) without the attribute so it stays readable while locked.

### Adding a post preview

Copy one `<article class="post-teaser">` block in the main column, newest at the top, edit title, `.post-meta`, picture and excerpt, then add the same title and link to the Relevant box on the right (with `data-scramble`). Rebuild.

## Local preview

    python3 -m http.server 8000

Then open http://localhost:8000. WebCrypto needs http://localhost or https; opening `index.html` from `file://` may not unlock.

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
