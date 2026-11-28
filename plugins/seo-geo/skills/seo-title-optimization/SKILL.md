---
name: seo-title-optimization
description: Audits and rewrites HTML title tags, Astro and Markdown frontmatter titles, meta descriptions, and H1 headings for search intent, SERP clarity, and pixel-width limits. Use when fixing missing or duplicate titles, truncated meta descriptions, or bulk title/meta improvements across pages.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: low
---

# SEO Title and Meta Description Optimization

Improve `<title>`, meta descriptions, and H1 alignment so every page communicates its exact topic before SERP truncation.

## Core Rules

1. **Primary query first:** Front-load the clearest intent-matching phrase near the start of `<title>`.
2. **Length & pixel budgets:**
   - `<title>`: aim for **40–55 characters** (max ~60 chars / `580px`) and avoid useless generic titles like `Home`, `About`, or `Resources`.
   - `<meta name="description">`: aim for **120–150 characters** (`< 920px`, matching SEOmator's `content-description-pixel-width` rule) with one concrete takeaway.
3. **Uniqueness & alignment:** Every indexable page needs a unique `<title>` and meta description aligned with its `<h1>` and URL slug. Do not rewrite established URL slugs just to swap a year or minor count.
4. **Stack frontmatter conventions:** When editing Astro (`src/content/**/*.md*`, `.astro`), TinaCMS, or Markdown frontmatter, inspect the schema first (`src/content.config.ts` or `tina/config.ts`) so edits update the actual rendered fields (`title`, `description`, `seoTitle`, `metaDescription`, `ogTitle`) rather than unused keys.

## Title Patterns by Page Intent

Pick one pattern matching the page's job:

- **Landing / service / program:** `[Primary Offering] for [Audience or Place] | [Brand]`
- **Beginner guide:** `[Topic]: What It Is and How It Works`
- **Pillar guide:** `Complete Guide to [Topic]` or `[Topic]: Basics, Steps, and Resources`
- **How-to post:** `How to [Task] Without [Common Obstacle]`
- **Checklist / roundup:** `[Topic] Checklist: [N] Practical Checks`
- **Comparison:** `[Option A] vs. [Option B]: [Key Trade-Off]`
- **Local / civic resource:** `[Resource or Action] in [Place] ([Key Detail])`

Avoid hype adjectives (`Shocking`, `Unbelievable`, `Guaranteed`) and padded filler (`The Ultimate Complete Guide to the Many...`).

## Workflow

1. Inventory target routes, current `<title>`, `<meta name="description">`, `<h1>`, and canonical URL (from repo files or `seomator` JSON/XML output).
2. Identify search intent and primary topic for each URL.
3. Draft concise options and select the version that stays within character/pixel limits while matching `<h1>` and page copy.
4. Edit frontmatter or layout `<head>` templates on disk (do not change `slug` unless fixing a broken ID slug with a 1-hop `301`).
5. Return a compact before/after table for quick review:

```markdown
| Route | Current `<title>` / Meta | Updated `<title>` / Meta | Reason |
|---|---|---|---|
| `/example` | `Home` (4c) / missing | `Watershed Risk Map and Local Planning Tools` (44c) | Replaces generic title; adds concrete topic |
```
