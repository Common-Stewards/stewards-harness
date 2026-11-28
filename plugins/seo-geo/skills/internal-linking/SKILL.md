---
name: internal-linking
description: Builds a sitewide internal link graph, eliminates orphan priority pages, injects contextual body links and Astro/MDX callout blocks into high-value informational pages, and produces a before/after inbound-link report. Use when fixing orphan pages, click depth over 3, or informational posts that fail to route readers to key action pages.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: medium
---

# Internal Linking and Equity Routing

Route reader attention and crawl equity from well-linked informational guides into priority conversion, tool, donation, calendar, or service pages. An audit is complete only when edits and the before/after report are saved on disk; a bare list of suggestions without edits is incomplete.

## Inputs to Confirm

1. **Repo content & route folders:** e.g. `src/pages/`, `src/content/`, `src/components/`, `app/`, `pages/`, `content/`.
2. **Priority target routes:** confirm which routes must never sit orphaned (e.g. `/pricing`, `/tools/*`, `/use-cases/*`, `/donate`, `/calendar`, `/learn-with-us`, `/get-involved`, `/water`, `/contact`).
3. **Production origin (`SITE`):** used to normalize absolute internal links.

## Step 1: Build Before/After Link Graphs

Run [internal-link-graph.mjs](scripts/internal-link-graph.mjs) from the repository root (pass `PRIORITY_ROUTES` regex if the site uses custom priority slugs):

```bash
mkdir -p seo
SITE="https://example.com" node path/to/internal-link-graph.mjs > seo/internal-link-graph.before.json
```

Read the JSON output (`orphanPriorityPages` and `pages[]`). Footer, header, and nav links live in chrome files and count as `inNavOrFooter`, not as contextual body links. Classify targets:

- `priority = true` and `contextualInbound < 3`: **Orphan target (fix first)**.
- `priority = true` and `contextualInbound` 3–9: **Underlinked target**.
- Informational guides/articles (`priority = false`): pick the top 10–20 by traffic or existing inbound links as **source pages**.

## Step 2: Inject Contextual Body Links

Match each source page strictly to `1–3` priority targets whose topic the source already discusses. Never link an unrelated target just to pad counts.

1. **Upper-40% rule:** Place at least 1 contextual priority link within the first 40% of the body (after frontmatter) so readers and crawlers reach it before scrolling or hitting long code/table blocks.
2. **Descriptive anchors (3–7 words):** State what the destination offers (`explore local watershed runoff layers`, `register for the Saturday compost workshop`). Never use `click here` or `learn more`.
3. **Anchor variation:** Vary exact anchor phrasing across linking pages (never repeat the identical anchor >3 times sitewide).
4. **Dofollow and minimal edits:** Never add `rel="nofollow"` to internal links. Wrap an existing phrase or add one helpful sentence rather than rewriting whole paragraphs.

## Step 3: Inline Action Callout Component

Add 1 inline callout block per source guide (`2` for guides `> 2,500` words) directly after the section explaining the user's problem. Render a crawlable `<a href="...">` inside an `<aside>` (never `onClick` JS navigation):

**Astro component (`src/components/ActionCallout.astro`):**

```astro
---
interface Props {
  title: string;
  description: string;
  href: string;
  cta: string;
}
const { title, description, href, cta } = Astro.props;
---
<aside class="not-prose my-8 rounded-xl border p-5">
  <p class="font-semibold">{title}</p>
  <p class="mt-1 text-sm">{description}</p>
  <a href={href} class="mt-3 inline-block font-medium underline">{cta}</a>
</aside>
```

For Next.js / React MDX, use `<Link href={href}>` with the same props. If quoting verified metrics in a callout and `seo/kb/` exists, pull values from `seo/kb/` and update `seo/kb/pages-index.md`.

## Step 4: Hubs, Lateral Links, and Breadcrumbs

Verify every priority route sits at click depth `<= 3` from `/`:

- Section children (`/tools/*`, `/use-cases/*`, `/watershed/*`) link back to their section hub and 1–2 sibling pages when `>= 2` children exist (skip creating thin 1-child index pages).
- Pages emit matching visible breadcrumbs and `BreadcrumbList` JSON-LD.

## Step 5: Verify and Report

1. Re-run `internal-link-graph.mjs` to `seo/internal-link-graph.json`.
2. Run the repo's build/link check so zero broken internal paths ship.
3. Save `seo/internal-links-report.md` with before/after contextual inbound counts, distinct anchor count, edited source paths, and any remaining intentional orphans.

## Do Not

- Count sitewide nav or footer links as contextual inbound equity
- Dump links solely into a bottom "Related links" list
- Reuse one exact anchor text more than 3 times sitewide
- Add `rel="nofollow"` to internal links
