---
name: seo-blog-images
description: Optimizes, verifies, and wires real photographs, Playwright UI screenshots, and deterministic SVG data charts into Astro, Markdown, Next.js, or HTML pages with strict Core Web Vitals and image SEO attributes. Use when compressing oversized cover images, fixing lazy-loaded LCP hero images, adding explicit dimensions, or auditing alt text and filenames.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: low
---

# Blog Images and Image SEO (Real Media & Deterministic SVGs Only)

AI image generation is strictly disabled in this skill. Never generate synthetic AI photos, illustrations, or mock product UIs. Every page visual comes from real photography, an authentic Playwright screenshot or short capture of real software, or a deterministic SVG chart built from verified numbers and compressed via [seo-image.mjs](scripts/seo-image.mjs).

## Step 0: Locate Project Image Paths

- **Astro / Next.js / Vite:** check `public/images/`, `public/blog/<slug>/`, or `src/assets/` (`astro:assets` / `<Image>`). Match the repository's existing image directory convention so asset and CDN rules stay consistent.
- **Hugo / Jekyll:** match existing page bundles or `assets/` directories.

## Step 1: Choose Visual Type per Slot

| Slot | Allowed Source | Rule |
|---|---|---|
| **Hero / cover / OpenGraph (`og:image`)** | Real verified photograph or authentic UI capture (`>= 1200px` wide) | Never synthesize an AI image; use `.jpg` if OG consumers reject `.webp` |
| **Product or UI walkthrough** | Real Playwright screenshot or short `<video>` loop | Never fabricate dashboards or mock screens |
| **Numbers, benchmarks, or comparisons** | Deterministic `1536x864` SVG chart rendered from real data | Compute bar/point scales mathematically; cap bar width at `760px` so right-side labels never clip; use `font-family="system-ui, -apple-system, sans-serif"` and high-contrast dark-on-light text |

## Step 2: Compress and Resize (`scripts/seo-image.mjs`)

Use [seo-image.mjs](scripts/seo-image.mjs) (`--input` + `--out` only) to resize oversized assets (`max width 1536`, `withoutEnlargement: true`) and encode WebP or MozJPEG via `sharp`.

Install `sharp` strictly as a local devDependency inside a project that already has `package.json` (`npm install -D sharp` or `pnpm add -D sharp`), never globally (`-g`). For real UI captures, run the project's locally installed Playwright (`./node_modules/.bin/playwright`) or run inside `sandbox-runner`:

```bash
# Convert an existing oversized photo or deterministic SVG to WebP
node path/to/seo-image.mjs --input raw/cover-photo.jpg --out public/blog/topic/descriptive-keyword-name.webp --quality 82
```

Inspect every output image visually with a file/image viewer after compressing to verify zero clipped SVG labels, clean cropping, and crisp text.

## Step 3: Wire Complete Image SEO & CWV Attributes

1. **Keyword kebab-case filenames:** name what the image depicts (`watershed-runoff-depth-chart.webp`), never `image1.png`, `hero.webp`, `screenshot-2026.png`, or UUIDs.
2. **Descriptive `alt` text (80–160 characters):** state what the visual shows in concrete domain terms. Do not open with `"Image of"`, `"Picture of"`, or `"An infographic showing"`.
3. **Explicit `width` and `height`:** set intrinsic pixel dimensions returned by `seo-image.mjs` on every `<img>` and `<Image>` to prevent CLS.
4. **Loading priority (LCP vs. below fold):**
   - Above-the-fold hero/cover only: `loading="eager"` and `fetchpriority="high"` (or framework `priority`).
   - All below-the-fold images: `loading="lazy"` and `decoding="async"`. Never set `loading="lazy"` on the LCP hero image.
5. **Size budgets:**
   - Cover / OG image: `>= 1200px` wide, `<= 350 KB`. Also set frontmatter/OG metadata (`og:image`, `og:url`).
   - Inline images: `<= 220 KB` `.webp` (re-run with `--quality 72` or `62` if over budget).
6. **Placement:** insert inline visuals after the opening paragraph of their `<h2>` section so the direct answer appears directly under the heading.

## Step 4: Audit Before Finishing

```bash
dir=public/blog/<slug>; post=src/content/blog/<slug>.mdx
for f in "$dir"/*; do
  n=$(basename "$f"); kb=$(( $(wc -c < "$f") / 1024 ))
  echo "$kb KB  $n"
  [ "$kb" -gt 350 ] && echo "  FAIL: over 350 KB"
  [ "$kb" -gt 220 ] && echo "  CHECK: only the cover may exceed 220 KB"
  echo "$n" | grep -qiE '^(image|img|hero|screenshot|untitled)[-_.0-9]|^[0-9a-f]{8}-' && echo "  FAIL: generic filename"
done
grep -oE 'alt="[^"]*"' "$post" | awk '{ l = length($0) - 6; s = (l < 80 || l > 160) ? "FAIL" : "ok"; print s, l, $0 }'
```

Done means: zero AI-generated images, zero files over budget (`<= 220 KB` inline, `<= 350 KB` cover), zero generic filenames, all `alt` lengths within 80–160 chars, explicit dimensions, and `loading="eager"` + `fetchpriority="high"` strictly on the hero image.
