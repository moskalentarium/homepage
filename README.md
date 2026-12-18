# spevandy.info

Personal family site. Plain HTML, CSS and a little JavaScript. No build step, no framework, no trackers.

## Files

- `index.html` — the whole single page: hero, updates, gallery, about, contact.
- `styles.css` — all styling. Design tokens live in `:root` at the top.
- `main.js` — mobile menu toggle and gallery lightbox only.
- `favicon.svg` — small monogram icon.
- `CNAME` — tells GitHub Pages to serve the site at spevandy.info. Do not delete.
- `.nojekyll` — tells GitHub Pages to serve files as-is, skipping Jekyll.

## Placeholders

Copy and media are placeholders and marked in `index.html` with `PLACEHOLDER` comments.
Search for `PLACEHOLDER` to find every spot that needs real content.

Replacing a placeholder photo: swap the `<div class="ph" ...></div>` for an `<img>`:

```html
<img src="assets/img/photo-name.jpg" alt="What is in the picture" loading="lazy">
```

Hero photos work best at 4:5 (portrait). Update photos at 4:3. Gallery tiles adapt to any ratio.
Convert photos to WebP and size them around 1600px wide before committing (see `assets/img/README`).

## Adding an update

Copy one `<li class="update">` block in the Updates section of `index.html`, then edit:

1. `.update-meta` — the date, e.g. `<time datetime="2026-12-18">18 December 2026</time>`.
2. The `<h3>` title and the paragraph.
3. The two photos in `.update-media`.

Keep the newest entry at the top. When entries grow past about five, move older ones into
an `updates/` folder as their own pages and link to them from the archive.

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
