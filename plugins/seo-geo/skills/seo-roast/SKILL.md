---
name: seo-roast
description: Runs a fatal-first technical and AI-visibility SEO teardown of a site and its repository, fixing crawl, canonical, layout, and schema blockers in code and producing a prioritized seo/roast-roadmap.md. Use when auditing a site from an SEO report, diagnosing traffic or indexing drops, or preparing an actionable SEO fix PR.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: high
---

# SEO Roast: Fatal-First Teardown Ending in a Fix PR

Most audits dump hundreds of low-impact warnings while two fatal crawl or rendering blockers keep pages out of search and AI answers. A roast does the opposite: isolate what blocks indexing, ranking, or conversion first, fix fatal issues directly in code on a feature branch, and rank remaining work by impact.

Open every roast with a one-line blunt verdict naming the largest blocker rather than leading with a score out of 100.

## Priority Tiers (Fatal First, Fluff Last)

```
issue found
├── FATAL: blocks crawling, indexing, security, or HTML rendering of key pages
│   └── Fix in this PR. Nothing else ships until this tier is empty.
├── IMPACT: page indexes but loses rankings, conversions, or AI citations
│   └── Fix in this PR if under 1 hour of code; otherwise top of roadmap.
├── COMPOUNDING: internal links, structured data, semantic HTML, authority
│   └── Roadmap item with owner and concrete first step.
└── FLUFF: minor alt-text tweaks, tiny meta length deltas, minor style warnings
    └── One summary line at the bottom of the roadmap. Ignore while FATAL/IMPACT remain.
```

## Intake (2 Minutes)

1. Confirm target domain, the 1–3 priority conversion pages, and latest `seo-audit` XML/JSON findings if available.
2. Inspect repository stack from `package.json`, `astro.config.*`, `next.config.*`, `public/robots.txt`, `public/_redirects`, `src/worker.*`, sitemap integration, and dynamic routes.

## 6-Point Roast Procedure

### 1. Crawlability, Bot Access, and Soft 404s

**1a. Default-deny or broken `robots.txt`:** Fetch `/robots.txt`. Blanket `Disallow: /` for `*` or blocking search/citation bots (`OAI-SearchBot`, `ChatGPT-User`, `PerplexityBot`, `ClaudeBot`, `Claude-SearchBot`, `Google-Extended`) hides public sites from search and AI answer engines. Fix to allow `/` while disallowing only private endpoints (`/api/`, `/admin/`), keeping CSS/JS/build assets crawlable, and pointing `Sitemap:` at a valid `200` XML sitemap (`@astrojs/sitemap`, `app/sitemap.ts`, or static build output). Remove invalid or non-standard directives (`Content-Signal` typos).

**1b. Locale sprawl:** If a site serves multiple locales, verify every locale is fully translated (not English boilerplate) and has reciprocal `hreflang` plus `x-default`. Drop half-translated locale trees via `noindex` + sitemap removal (then 301 after deindexing).

**1c. Catch-all soft 404s:** Verify `curl -s -o /dev/null -w '%{http_code}\n' https://example.com/no-such-page-xyz` prints `404`. Catch-all dynamic routes (`[...slug].astro`, `pages/[slug].tsx`) must return `404` on unknown slugs rather than rendering a `200` shell.

### 2. Programmatic Templates and Contradictory Counts

Sample up to 20 URLs per dynamic route template and enforce one source of truth:

| Issue | Threshold / Trigger | Code Fix |
|---|---|---|
| Thin result pages | `> 10%` of sampled pages show `0–1` items | Add `noindex, follow` when `items < 3` and omit from sitemap |
| Numeric or ID slugs | `/items/18234` | Slugify from entity name and add 1-hop `301` from legacy IDs |
| Search/filter query bloat | `?q=`, `?sort=`, `?page=` indexed | Add `noindex` or canonicalize to clean base route first; `Disallow` only after deindexing |
| Contradictory numbers | H1, FAQ, JSON-LD, and `/llms.txt` disagree | Derive counts from one shared constant (`items.length`); generate `/llms.txt` via dynamic endpoint (`src/pages/llms.txt.ts` in Astro, route handler in Next.js) |

### 3. Above-the-Fold Rendering and LCP

Inspect the landing and main template at `1366x768` and `390x844`:

- **Map/animation dominance:** If a full-bleed map or hero animation hides all prose, cards, and hub links on initial load (leaving `< 20` main words), add crawlable heading + summary + key links directly in the static HTML `<main>` landmark.
- **LCP hero lazy loading:** Never put `loading="lazy"` on above-the-fold hero images; set `loading="eager"` + `fetchpriority="high"` + explicit `width` and `height`.
- **Mobile overflow & readable font size:** Eliminate horizontal scroll at `390px` (`overflow-x` / wide tables / fixed-width SVGs) and keep body/caption text `>= 12px` (`16px` body).
- **Icon-only attributes:** Pair icons with plain HTML text so crawlers and LLMs read every attribute.

### 4. Built-In Attribution and Security Headers

Check HTTP response headers and outbound asset leaks:

- **Exposed client secrets or mixed content:** Confirm no unrestricted keys or `http://` links exist in rendered HTML or client bundles.
- **Security headers:** Enforce `X-Content-Type-Options: nosniff`, `X-Frame-Options` / CSP `frame-ancestors`, `Referrer-Policy`, `COOP`, and `Content-Security-Policy` on the edge worker (`src/worker.ts`) or `public/_headers`.
- **Attribution loops:** Where public embeds, tools, or shareable reports exist, include a clean text/brand link back to the canonical source page.

### 5. AI Search Entity, Schema, and Raw HTML Visibility

Test what non-JS crawlers actually receive:

```bash
for UA in GPTBot OAI-SearchBot PerplexityBot ClaudeBot; do
  echo "=== $UA ==="
  curl -s -A "$UA" https://example.com/ | head -n 40
done
```

Verify that key copy, tables, pricing/program details, `<header>`/`<main>`/`<article>`/`<footer>` semantic landmarks, `og:url`, and JSON-LD (`Organization`/`Person`/`LocalBusiness`, `WebSite`, `BreadcrumbList`, `Article`/`Dataset`/`Event` as appropriate) render in raw SSR/static HTML and agree with `/llms.txt`.

### 6. Priority-Page Indexation and Internal Links

For each priority page, confirm: included in `sitemap.xml`, canonical points cleanly to itself without loops, linked from homepage or primary nav, `>= 3` contextual body links pointing in (run the `internal-linking` skill), and zero redirect chains or soft 404s.

## Required Outputs (Open PR for Human Review)

1. **Fix branch & PR (never self-merge):** Apply all `FATAL` and fast `IMPACT` fixes in code on a dedicated branch, run the repo's build/test checks, and summarize exact verification commands (`curl`, build, `seomator`).
2. **`seo/roast-roadmap.md`:** Order rows by impact tier (`FATAL` -> `IMPACT` -> `COMPOUNDING`), stating concrete impact in one plain sentence, code fix, owner, and status (`shipped in PR` vs. `next`). Place `FLUFF` in a single compact list at the bottom.
