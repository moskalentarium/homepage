# spevandy.info

Personal family homepage. Plain HTML and CSS. No build step, no framework, no trackers, no JavaScript.

The layout is built from `OandJ-Example.html`, kept in the repo as the structural reference. Class names follow that file: `.site-shell`, `.site-header`, `.column-layout`, `.left-column`, `.main-column`, `.right-column`, `.post-teaser`, `.section-bar`, `.sidebar-panel`.

## Files

- `index.html` — placeholder header, left navigation, main column of post previews, Relevant box on the right, footer.
- `styles.css` — all styling. Times New Roman throughout, black and white only. Tokens in `:root` at the top.
- `OandJ-Example.html` — the reference markup this page is based on. Do not edit.
- `favicon.svg` — small monogram icon.
- `CNAME` — tells GitHub Pages to serve the site at spevandy.info. Do not delete.
- `.nojekyll` — tells GitHub Pages to serve files as-is, skipping Jekyll.

## Placeholders

Copy, navigation links, post previews and photos are placeholders, marked in `index.html` with `PLACEHOLDER` comments. Search for `PLACEHOLDER` to find every open spot.

Post preview photos are `<span class="teaser-photo">Photo</span>` blocks. To use a real photo, replace the span with an image:

```html
<img class="teaser-photo" src="assets/img/photo-name.jpg" alt="What is in the picture" loading="lazy">
```

Photos work best square, around 600px per side. Convert to WebP and size them around 1600px wide before committing (see `assets/img/README.md`).

## Adding a post preview

Copy one `<article class="post-teaser">` block in the main column, newest at the top, and edit:

1. The `<h2><a href="...">` title and link.
2. The `.post-meta` date, e.g. `<time datetime="2026-12-18">18 December 2026</time>`.
3. The photo and the `.excerpt` paragraph.
4. Add the same title and link to the Relevant box on the right.

## Local preview

    python3 -m http.server 8000

Then open http://localhost:8000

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
