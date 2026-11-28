---
name: proof-kb
description: Builds and maintains an atomic First-Hand Proof Knowledge Base (seo/kb/) inside a repository, structures pages with Consensus + Proof Card sections, and propagates verified facts or metrics across dependent pages via route-fact. Use when scaffolding seo/kb/, grounding claims in local repo data, or updating dependent pages when numbers change.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: medium
---

# First-Hand Proof Knowledge Base (`seo/kb/`)

Pages earn durable search rankings and AI citations by opening with concrete first-hand evidence and backing claims across multiple verifiable proof categories stored once in `seo/kb/`. Keeping every verifiable figure in atomic proof files stops agents from inventing specs or letting numbers drift across pages.

## Workflow Routing Tree

```
Does `seo/kb/brand-ssot.md` exist?
├── No -> Workflow 1: `init`, then continue
└── Yes
    ├── Did a benchmark, dataset, study, or program specification change?
    │   └── Yes -> Workflow 4: `route-fact`
    ├── Auditing proof gaps across existing pages?
    │   └── Yes -> Workflow 2: `interview` across top pages in `seo/kb/pages-index.md`
    └── Drafting or upgrading a specific page?
        ├── Fewer than 4 proof categories in `seo/kb/proof/` match? -> Workflow 2, then Workflow 3
        └── 4 or more match -> Workflow 3: `draft` / `upgrade`
```

## Five Proof Categories

Aim for at least `4` of `5` categories on cornerstone guides or comparison pages:

1. **Benchmarks & controlled tests** (`seo/kb/proof/benchmarks/`): reproducible measurements, hardware/methodology, failure modes.
2. **Real outcomes & case studies** (`seo/kb/proof/outcomes/`): verified before/after deployments or migrations with raw sources.
3. **Authentic captures & charts** (`public/images/...` + proof ID): real screenshots or deterministic SVGs, never AI-generated mockups.
4. **First-party aggregate counts** (`seo/kb/proof/numbers/`): dataset totals, coverage percentages, operational tallies tied to raw repo data.
5. **Practitioner edge-case notes** (`seo/kb/proof/workflows/`): non-obvious operational traps and verified fixes.

## Workflow 1: `init` (Scaffold `seo/kb/`)

Inspect `package.json`, local data directories (`data/`, `sources/`, `bench/`, `docs/`), and key pages, then create:

1. **`seo/kb/brand-ssot.md`:** exact verified mechanics, scope, offerings/tiers, and explicit boundaries ("what it does NOT do"). Mark unknown details `[UNVERIFIED]`.
2. **`seo/kb/proof/{benchmarks,outcomes,numbers,workflows}/<id>.md`:** one file per verifiable finding, with YAML frontmatter (`id`, `category`, `date`, `topics`, `verified`, `source: <repo-relative-raw-source>`), methodology, raw numbers, failure note, and a concise reusable snippet.
3. **`seo/kb/competitors/claims-to-beat.md`:** table of claims to beat paired with stronger local proof; write `[NEEDS SERP]` when SERP competitor numbers are unavailable rather than inventing competitor metrics.
4. **`seo/kb/pages-index.md`:** table mapping `File path | URL | Primary query | Proof IDs | Categories`.

## Workflow 2: `interview` (Mine Local Sources First, Never Invent)

Never fabricate tests, quotes, statistics, or case studies. Search existing repository notes, logs, datasets, and local transcripts first. For any remaining gap, ask 3–5 bounded practitioner questions requesting one concrete metric, real example, or failure mode each. If unanswered right away, log them in `seo/kb/open-questions.md` and insert `[NEEDS PROOF: <question>]` placeholders rather than inventing numbers.

## Workflow 3: `draft` / `upgrade` (Consensus + Proof Card)

1. Save a section outline in `seo/kb/outlines/<slug>.md` pairing `[CONSENSUS]` baseline subtopics with `[PROOF -> <proof-id>]` atomic receipts (keep tags only in the outline, not published prose).
2. Draft body sections first, then write the introduction last so the strongest verified receipt lands in the first 2 sentences (`<= 40` words).
3. Register the page and its proof IDs in `seo/kb/pages-index.md`.

## Workflow 4: `route-fact` (Multi-Page Propagation)

1. Write `seo/kb/proof/<category>/<new-id>.md` (with `supersedes: <old-id>` and updating `superseded_by:` on the prior proof file) or update `seo/kb/brand-ssot.md`.
2. Locate every dependent page via `seo/kb/pages-index.md` and fixed-string search excluding build artifacts:

```bash
grep -rnF --exclude-dir={node_modules,.next,.astro,.git,dist,build} -e '<old-value>' -e '<old-proof-id>' .
```

3. Verify each match measures the exact same metric, update the figure in context (tailoring phrasing per URL instead of pasting identical boilerplate), bump `updatedAt` only on modified pages, and update `seo/kb/pages-index.md`, outlines, and `claims-to-beat.md`.

## Verification Checklist

- [ ] `seo/kb/brand-ssot.md` and `seo/kb/pages-index.md` reflect all current edits.
- [ ] Every metric and outcome traces to a `source:` file in `seo/kb/proof/` or carries `[NEEDS PROOF]` in `seo/kb/open-questions.md`.
- [ ] Touched articles open with a concrete first-hand receipt in the first 2 sentences and stack `>= 4` proof categories on long-form pages.
- [ ] Run the `unslop-seo` check script on edited pages to confirm zero em dashes and zero slop terms.
