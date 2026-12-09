# 25-Scenario Adversarial Pre-Launch QA Checklist

## Contents

- [1. Core Journeys and Navigation (`QA-01`–`QA-04`)](#1-core-journeys-and-navigation-qa-01qa-04)
- [2. Forms, Mutations, and Input Abuse (`QA-05`–`QA-09`)](#2-forms-mutations-and-input-abuse-qa-05qa-09)
- [3. Auth, Sessions, and Access Boundaries (`QA-10`–`QA-13`)](#3-auth-sessions-and-access-boundaries-qa-10qa-13)
- [4. Data Integrity and Backup-Restore Drill (`QA-14`–`QA-16`)](#4-data-integrity-and-backup-restore-drill-qa-14qa-16)
- [5. Error Handling, Empty States, and Network Failure (`QA-17`–`QA-20`)](#5-error-handling-empty-states-and-network-failure-qa-17qa-20)
- [6. Responsive Layout and Asset Integrity (`QA-21`–`QA-23`)](#6-responsive-layout-and-asset-integrity-qa-21qa-23)
- [7. Security Headers, Bot Gates, and Observability (`QA-24`–`QA-25`)](#7-security-headers-bot-gates-and-observability-qa-24qa-25)

---

## 1. Core Journeys and Navigation (`QA-01`–`QA-04`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-01` | `All` | Playwright | Cold-cache primary entry flow (home -> key action/content page) | Renders with `0` uncaught `pageerror`/`console.error` events and `0` failed (`>=400`) first-party network requests. |
| `QA-02` | `All` | Deterministic + Playwright | Deep links, trailing-slash normalization, and browser Back/Forward | Reloading deep URLs returns `200` (not SPA `404`), canonical URLs stay consistent, and Back/Forward restores scroll/route state. |
| `QA-03` | `All` | Deterministic | Internal link, anchor (`#id`), and redirect integrity | Zero broken internal `href` targets (`404`/`500`), zero redirect chains over 1 hop, and in-page `#anchor` targets exist in DOM. |
| `QA-04` | `All` | Playwright / `MANUAL_CHECK` | External handoffs (`mailto:`, `tel:`, outbound links, downloads, maps) | Outbound links carry valid URLs and expected `rel` attributes; downloadable PDFs/CSVs return non-empty bodies with matching `Content-Type`. |

## 2. Forms, Mutations, and Input Abuse (`QA-05`–`QA-09`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-05` | `App` (`N/A` if zero forms) | Playwright | Empty, boundary-length, Unicode, and pasted-whitespace inputs | Client + server validation rejects invalid payloads with clear field-level messages; Unicode names/accents/emojis round-trip without mojibake or `500` errors. |
| `QA-06` | `App` | Playwright | Rapid double-submit and refresh-after-submit idempotency | Submit button disables or deduplicates in-flight requests; clicking twice creates at most one record/effect. |
| `QA-07` | `App` | Deterministic / Playwright | HTML/script metacharacter payload (`<img src=x onerror=...>`, quotes) in text fields | Stored and reflected output renders strictly escaped as literal text; zero script execution or broken DOM markup. |
| `QA-08` | `App` (`N/A` if no uploads) | Playwright | File upload abuse (0-byte file, oversized file, wrong MIME/extension) | Oversized and disallowed file types fail gracefully with a user-readable message before crashing worker memory or leaving orphan blobs. |
| `QA-09` | `App` (`MANUAL_CHECK` if live gateway) | `MANUAL_CHECK` | Payment, checkout, or external webhook callback | Do not automate live payment cards; provide exact human test steps for test-mode checkout, cancellation, and webhook signature rejection. |

## 3. Auth, Sessions, and Access Boundaries (`QA-10`–`QA-13`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-10` | `App` (`N/A` on `static-site`) | Deterministic + Playwright | Unauthenticated direct access to protected pages and API routes | Protected UI routes redirect cleanly to sign-in; protected API mutations (`POST`/`PUT`/`DELETE`) return `401`/`403` JSON without leaking stack traces. |
| `QA-11` | `App` | Deterministic + Playwright | Cross-user / cross-role authorization (IDOR & privilege escalation) | Account B requesting or mutating Account A's resource ID (or non-admin calling admin endpoint) receives `403`/`404` and zero private fields. |
| `QA-12` | `App` | Playwright | Logout, session expiry, and back-button after sign-out | Signing out invalidates server/cookie session (`HttpOnly`, `Secure`, `SameSite`); pressing Back does not expose cached private screens or allow mutations. |
| `QA-13` | `App` (`MANUAL_CHECK` if SSO/2FA) | Deterministic / `MANUAL_CHECK` | Password reset, magic link, or OAuth/SSO callback | Token expiry and single-use invalidation verified locally where mockable; third-party SSO consent screens listed under `MANUAL_CHECK`. |

## 4. Data Integrity and Backup-Restore Drill (`QA-14`–`QA-16`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-14` | `DB-App` | Deterministic | Staging database export -> disposable local restore drill | Export completes (`exit 0`), imports cleanly into a fresh disposable SQLite/D1 database, and table list + core row counts match source. |
| `QA-15` | `DB-App` | Deterministic | Migration forward-apply on clean schema vs. seeded staging schema | Pending migrations apply cleanly (`exit 0`) with foreign keys intact and zero destructive unapproved `DROP`/`TRUNCATE` statements. |
| `QA-16` | `App` / `DB-App` | Playwright | Pagination, sort, filter, and timezone/DST boundary dates | `2026-12-31T23:59:59Z`, empty filter results, and page `>1` URLs render accurate counts without off-by-one day shifts. |

## 5. Error Handling, Empty States, and Network Failure (`QA-17`–`QA-20`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-17` | `All` | Deterministic + Playwright | Unknown route (`404`) and malformed query parameters | Returns real `HTTP 404` status (not `200` soft-404), styled recovery navigation, and zero raw framework stack traces. |
| `QA-18` | `App` | Playwright | Simulated `500` / network timeout on API fetch | UI exits loading spinner, displays an actionable retry/error message, and preserves unsaved user form text where applicable. |
| `QA-19` | `App` | Playwright | Zero-data / first-time account empty state and overfull-data state | Empty lists show intentional guidance (not blank whitespace or `NaN`); 100+ item lists or 80-char unbroken strings do not blow out containers. |
| `QA-20` | `All` | Playwright | Third-party script/tile/font block resilience | Blocking non-essential third-party analytics/fonts/embeds still leaves primary copy and navigation usable. |

## 6. Responsive Layout and Asset Integrity (`QA-21`–`QA-23`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-21` | `All` | Playwright | Mobile (`390x844`) horizontal overflow and tap-target clearance | `document.documentElement.scrollWidth <= window.innerWidth` across tested routes; sticky headers/banners do not obscure primary CTAs or inputs. |
| `QA-22` | `All` | Playwright | Images, SVGs, favicons, and OpenGraph social preview assets | Every rendered `<img>` has `naturalWidth > 0` and explicit dimensions; `og:image`, favicon, and webmanifest URLs return `HTTP 200` with valid media types. |
| `QA-23` | `All` | Playwright | Print / dark-mode / reduced-motion sanity check | Text remains legible under system dark/light preference (if themed) and animations honor `prefers-reduced-motion: reduce`. |

## 7. Security Headers, Bot Gates, and Observability (`QA-24`–`QA-25`)

| ID | Applies To | Method | Scenario | Observable Pass Criterion |
|---|---|---|---|---|
| `QA-24` | `All` | Deterministic + `MANUAL_CHECK` | Security headers, CORS, secrets scan, and bot-gate boundary | Zero client-bundle secret leaks (`sk-`, private API keys), expected security/cache headers present; Turnstile/CAPTCHA forms listed under `MANUAL_CHECK` (never bypassed). |
| `QA-25` | `All` | Deterministic | Health check, error alerting, and rollback readiness | `/healthz` (if applicable) returns `200`, staging env vars/bindings are documented, and the one-command rollback path is verified before launch approval. |
