---
name: prelaunch-qa
description: Runs an adversarial 25-scenario staging QA pass across web applications and static sites using Playwright browser checks, HTTP/header inspection, and Cloudflare D1 or SQLite backup-restore drills, producing a severity-ranked report. Use before launching a site, cutting over a domain, shipping a major release, or signing off on staging QA.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: high
---

# Adversarial Pre-Launch QA

Verify a staging or local preview deployment against the 25 scenarios in [checklist-25.md](references/checklist-25.md) before any production launch. Operate strictly as a read-only/staging-only auditor first: **fix nothing until the human owner reviews the report and approves which findings to address.**

## Relationship to Companion Skills

Keep checks modular rather than duplicating rules:

- **Crawl, metadata, JSON-LD, and Core Web Vitals scoring:** delegate to `seo-geo:seo-audit` (or `seo-roast`).
- **Deep WCAG, ARIA, focus-order, and color-contrast debugging:** delegate to `a11y-debugging` when available.
- **This skill (`prelaunch-qa`):** tests functional journeys, form abuse, auth/tenant boundaries, state/database recovery drills, error/network resilience, viewport layout breakage, and security/observability readiness.

## Phase 1: Target Profile and `N/A` Routing

1. Confirm the target URL is a **staging, preview, or local dev environment** (never run destructive or fuzzing inputs against live production).
2. Classify the target architecture before running checks:
   - **`static-site`** (Astro, static HTML/MDX, read-only Workers Assets): run static-applicable scenarios and mark auth, session, CRUD mutation, webhook, and database backup scenarios `N/A (static-site)` with a one-line reason.
   - **`dynamic-app`** (authenticated routes, forms/mutations, API endpoints): run all web/API scenarios; mark database-drill scenarios `N/A (no app database)` only if stateless.
   - **`db-app`** (Cloudflare D1, SQLite, Postgres, or durable state): run all 25 scenarios, including the export-and-restore drill (`QA-14`).
3. Create a scratch evidence directory (outside git or under `.tmp/qa-<date>/`) for screenshots, console logs, network failure logs, and backup-restore artifacts.

## Phase 2: Deterministic Bucket 1 Preflight

Run automated build and header checks first so obvious breakages surface immediately:

1. Run the project's build, typecheck, and unit test commands from `.claude/harness.md` or `package.json`.
2. Inspect response status codes and security headers (`Content-Security-Policy` or frame ancestors, `X-Content-Type-Options`, `Referrer-Policy`, `Strict-Transport-Security` on HTTPS, cache headers on static vs. dynamic routes) using `curl -sSI <staging-url>`.
3. Verify `/robots.txt`, `/sitemap.xml` (or sitemap index), custom `404` status code (`HTTP 404`, not soft-`200`), and `/healthz` or readiness endpoint when present.

## Phase 3: Browser and Adversarial Scenario Pass

Work through [checklist-25.md](references/checklist-25.md) using Playwright or browser automation across **desktop (`1440x900`)** and **mobile (`390x844`)** viewports:

1. Attach listeners for uncaught `pageerror`, `console.error`, and failed network responses (`status >= 400`, aborted asset loads, CORS blocks).
2. Execute every applicable scenario (`QA-01` through `QA-25`), saving a screenshot for key states and every failure.
3. **Anti-bypass boundary:** When a scenario encounters a CAPTCHA, Turnstile challenge, live payment processor, hardware 2FA, or third-party OAuth consent screen, **stop automated interaction immediately** and record the item as `MANUAL_CHECK` with exact step-by-step verification instructions for the human owner.

## Phase 4: Database Export and Staging Restore Drill (`db-app` Only)

Before launch, prove backups actually restore:

1. Export the **staging or local** database (for remote Cloudflare D1 staging: `npx wrangler d1 export <DB_NAME> --remote --env staging --output .tmp/qa-backup.sql`; for SQLite: `sqlite3 <staging.db> ".backup .tmp/qa-backup.db"`).
2. Restore the export into an **ephemeral local SQLite/D1 instance** (never overwrite staging or production).
3. Run a deterministic parity check comparing table names, schema migrations, and row counts on core tables between source and restored copy, then clean up temporary files containing non-public test records.

## Phase 5: Severity-Ranked Report and Bucket 4 Gate

Deliver one concise report and **stop without editing application code**:

1. **Executive Verdict:** `GO`, `GO WITH ACCEPTED RISKS`, or `NO-GO (blockers open)` plus counts by status (`PASS`, `Blocker`, `High`, `Medium`, `Low`, `MANUAL_CHECK`, `N/A`).
2. **Findings Table (ordered `Blocker` -> `Low`):**
   - `ID` (`QA-xx`) · `Severity` · `Scenario` · `Observed vs. Expected` · `Evidence` (screenshot/command output path) · `Proposed Fix Scope`.
3. **`MANUAL_CHECK` Checklist:** Numbered human-only checks (payments, bot challenges, external SSO, real email/SMS delivery) with expected outcomes.
4. **`N/A` Summary:** Compact list of scenarios skipped for `static-site` or `dynamic-app` architecture.
5. **Approval Gate (Bucket 4):** Ask the owner which findings to fix first; only begin code changes in an isolated worktree after explicit approval.
