# spevandy.info

Personal family homepage. Plain HTML, CSS and a little JavaScript. No build step, no framework, no trackers.

## Files

- `index.html` — the whole single page: masthead, sidebar boxes, update feed, gallery, about, contact.
- `styles.css` — all styling. Design tokens live in `:root` at the top.
- `main.js` — gallery lightbox only.
- `favicon.svg` — small monogram icon, also used as the masthead badge.
- `CNAME` — tells GitHub Pages to serve the site at spevandy.info. Do not delete.
- `.nojekyll` — tells GitHub Pages to serve files as-is, skipping Jekyll.

## Layout and look

Classic personal-homepage layout: masthead with site name, teal gradient navigation bar, three columns (Navigation box on the left, update feed in the center, "What's New?" and Guest Book boxes on the right), and a teal footer. White page on a light gray background, 13px Tahoma/Arial, standard blue underlined links, boxed sidebar panels.

## Placeholders

Copy and media are placeholders and marked in `index.html` with `PLACEHOLDER` comments.
Search for `PLACEHOLDER` to find every spot that needs real content.

Replacing a placeholder photo: swap the `<div class="ph" ...></div>` or `<span class="ph" ...></span>` for an `<img>`:

```html
<img src="assets/img/photo-name.jpg" alt="What is in the picture" loading="lazy">
```

Update thumbnails look best square (132px box, 264px source minimum). Gallery tiles are 4:3.
Convert photos to WebP and size them around 1600px wide before committing (see `assets/img/README.md`).

## Adding an update

Copy one `<article class="post">` block in the Updates section of `index.html`. Give it the next id (`update-04`), then edit:

1. The thumbnail in `.post-thumb`.
2. The `<h3>` title and the `.post-date` line.
3. The excerpt paragraph.
4. Add the same title and link (`#update-04`) to the "What's New?" box in the right sidebar.

Keep the newest entry at the top. The "Read more" link points at the entry's own id for now. When entries grow past about five, move older ones into an `updates/` folder as their own pages and link the title and "Read more" to those files.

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
