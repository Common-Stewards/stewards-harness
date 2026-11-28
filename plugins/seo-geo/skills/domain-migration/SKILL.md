---
name: domain-migration
description: Executes domain rebrands, subdomain-to-subfolder merges, and bulk URL slug consolidations with 1-to-1 redirect inventories, Cloudflare _redirects/Workers or Nginx/Next.js configs, verification scripts, and canonical/schema cutover edits. Use when migrating domains, retiring legacy sites, or consolidating URL structures without losing SEO rankings.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: high
---

# Domain Migration and Zero-Loss Redirects

Move a site to new URLs without losing organic rankings, backlinks, or AI-search recognition. Produce a verified 1-to-1 redirect config, a passing [verify-redirects.sh](scripts/verify-redirects.sh) check, canonical/sitemap/schema updates, and outreach drafts on disk. Human approval (Bucket 4) is required before changing live DNS, submitting Search Console Change of Address, or sending outreach emails.

## Fatal Mistakes to Prevent

- **Redirecting all old URLs to the new homepage:** Google treats bulk homepage redirects as soft 404s and drops inner-page equity.
- **Multi-hop chains (`http -> https -> old slug -> new domain`):** crawlers drop equity across chains and mobile users pay extra latency; target `1` hop from `https://` (`<= 2` only when a managed host upgrades `http` before app rules).
- **Shipping staging `noindex` or `Disallow: /`:** deindexes the new domain at launch.
- **Blocking the old domain in `robots.txt`:** prevents crawlers from seeing the `301`/`308` redirects.
- **Dropping non-sitemap URLs or retiring redirects early:** legacy URLs with external links turn into `404`s; keep old-domain HTTPS + redirects live permanently.

## Step 1: Full URL Inventory (`seo/url-inventory.csv`)

Union every source before deduping (lowercase host, strip query/fragment unless routing depends on it, standardize trailing slash):

1. Legacy `sitemap.xml` (and nested sitemaps).
2. Repository route tree and CMS exports (`src/content/**`, `src/pages/**`, data files).
3. Search Console Pages export (last 16 months with clicks or impressions).
4. Backlink exports (every URL with `>= 1` referring domain).
5. Analytics landing pages (last 12 months).

Save columns `old_url,source,clicks_16mo,referring_domains` to `seo/url-inventory.csv`.

## Step 2: 1-to-1 Redirect Map (`seo/redirect-map.csv`)

Map every inventory row without chains (`old_url,new_url`), confirming every `new_url` returns `200` on the target build:

- Same path on new host -> covered by host-level catch-all after explicit exceptions.
- Renamed slug or merged page -> explicit 1-to-1 row to the exact matching or absorbing page.
- Deleted page with links or clicks -> map to closest topical sibling (or restore page if none exists).
- Deleted page with `0` links and `0` clicks -> return `410` rather than redirecting to `/`.

### Host Config Templates

**Cloudflare Workers / Pages (`public/_redirects` or `src/worker.ts`):**

```text
# Explicit 1-to-1 rules first (1-hop 301)
/legacy-page        /new-topic-page      301
/old-blog/*         https://new.example/blog/:splat   301
```

When serving a legacy domain via Cloudflare Bulk Redirects CSV:

```csv
source_url,target_url,status_code,preserve_query_string,include_subdomains,subpath_matching,preserve_path_suffix
old.example/blog/2021/post-a,https://new.example/blog/post-a,301,true,true,false,false
old.example/,https://new.example/,301,true,true,true,true
```

**Next.js (`next.config.mjs`):** place explicit 1-to-1 rules before the catch-all (`permanent: true`, escaping `(`, `)`, `:`, `*`, `?` in source paths).

**Nginx:** keep valid TLS certificates on both ports `80` and `443` for the old domain and issue direct `301` responses to `https://new.example$request_uri` (1 hop).

### Verify Every Redirect (`scripts/verify-redirects.sh`)

Copy [verify-redirects.sh](scripts/verify-redirects.sh) into the repo and verify against staging/preview before DNS cutover and again on production right after cutover (`0 failed` required):

```bash
bash scripts/verify-redirects.sh seo/redirect-map.csv
```

## Step 3: Canonical, Sitemap, Schema, and Cutover Edits

1. **Pre-launch blockers on target domain:** confirm `robots.txt` allows crawling, `X-Robots-Tag` does not emit `noindex`, and `<meta name="robots">` contains no `noindex`.
2. **Base URL & canonicals:** update `site` (`astro.config.*`), `metadataBase` (`next.config.*`), or `baseURL` so canonicals, `og:url`, and `sitemap.xml` emit only the production origin (grep for stray `localhost` or old-host references).
3. **Sitemaps:** new domain advertises only new URLs; keep old sitemap reachable on the legacy domain for 60 days to speed redirect discovery.
4. **Entity continuity:** add `alternateName` to `Organization` JSON-LD and one concise history note on `/about` naming the prior brand/domain so search engines and LLMs connect existing citations.
5. **Bucket 4 human cutover steps:** present the checklist for human execution (DNS switch, Search Console Change of Address, keeping legacy SSL/registration active).

## Step 4: Top-Backlink Update Drafts (`seo/backlink-transfer-emails.md`)

For the top 30–50 active referring pages (`referring_domains >= 1`, organic traffic `> 0`), draft short (`< 90` word), page-specific update requests in `seo/backlink-transfer-emails.md` naming the exact old link and mapped replacement. Drafts stay unsent for human review (Bucket 4).

## Do Not

- Redirect inner URLs en masse to `/`
- Ship multi-hop redirect chains
- Block the old host in `robots.txt` after cutover
- Disable old-domain HTTPS or retire redirects after recovery
- Send outreach emails or change live DNS autonomously
