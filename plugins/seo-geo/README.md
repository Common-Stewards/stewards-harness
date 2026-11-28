# SEO & GEO (`seo-geo@stewards-market`)

Containerized SEOmator baseline auditing plus 7 curated, vendor-free SEO/GEO skills adapted for Astro, Markdown, and Cloudflare Workers.

## Install

```text
/plugin install seo-geo --marketplace Common-Stewards/stewards-harness
```

## Included Skills

| Skill | Role |
|---|---|
| `seo-audit` | Run containerized `@seomator/seo-audit` via `run-seomator.cmd` (`--format llm`, `--cwv`, `--crawl`, `--mobile`, `--no-save`) |
| `prelaunch-qa` | Adversarial 25-scenario staging QA pass (`static-site` vs. `app` `N/A` routing, Playwright desktop/mobile evidence, D1 backup-restore drill, "fix nothing until approved" gate) |
| `seo-roast` | Fatal-first technical & AI-visibility teardown producing code fixes + `seo/roast-roadmap.md` |
| `seo-title-optimization` | Title, H1, frontmatter, and `<920px` meta description rewrites with bulk diff tables |
| `internal-linking` | Site-graph analysis (`internal-link-graph.mjs`), contextual body links, and `.astro`/`.tsx` callouts |
| `unslop-seo` | Fact-grounded, answer-first (first 40 words) GEO/editorial cleanup + deterministic `python` slop script |
| `domain-migration` | 1-to-1 `redirect-map.csv`, Cloudflare `_redirects`/Bulk Redirects/Nginx/Next.js config, and `verify-redirects.sh` |
| `seo-blog-images` | Real photos, real screenshots, and deterministic SVG charts compressed via `sharp` (AI generation disabled) |
| `proof-kb` | Local `seo/kb/` single source of truth, proof cards, and `route-fact` propagation |
