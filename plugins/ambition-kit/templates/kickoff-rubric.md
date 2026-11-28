# Project Kickoff & Adversarial Review Brief — <Project / Scope>

## 1. Altitude (Goal Behind the Goal & 4-Bucket Partition)
- **Job as a verb (not a noun):** "<Who> needs to <decide / verify / prevent / adopt> <outcome> under <constraints> within <time/budget>."
- **Success target (specific & hard, Locke–Latham):** "<Exact measurable target — treat as feasible until proven impossible.>"
- **Four-Bucket Allocation:**
  - **Bucket 1 (Deterministic Code — never LLM):** `<math, dates, schema, banned literals, privacy scan, file/git guards>`
  - **Bucket 2 (Bounded Rubric `rubric@vX.Y.Z` — `yes/no/choice/score` + `"uncertain"` exit):** `<eligibility screen, QA checks, threshold criteria>`
  - **Bucket 3 (Frontier LLM / Vision — only after B1/B2):** `<synthesis, drafting, code gen, simulation, adversarial challenge>`
  - **Bucket 4 (Human-Only Irreversible):** `<merge to main, prod deploy, external send/publish, signed partner doc, payment>`

## 1b. Distribution & Out-of-Distribution (OOD) Guardrail
- **Domain classification:** `<In-Distribution (standard web/CLI/CRUD) | OOD (novel domain physics, hydrology, bespoke field/agroforestry schema, non-default regulatory math)>`
- **Frozen non-default constraints (required if `OOD`):** `<units, CRS/projections, schema invariants, domain formulas that must not revert to generic defaults>`
- **Exploration vs. implementation boundary (if `OOD`):** `<scratch spike / prototype artifact reviewed BEFORE production code begins>`
- **Pre-implementation objective check (required if `OOD`):** `<unit test, golden reference dataset, or explicit rubric defined before implementation>`

## 2. Depth (Rawest Material, Professional Instruments & Outside Judge)
1. **What would a top practitioner do here that wasn't asked for?** `<missing failure mode, holdout test, sensitivity/a11y/SEO check>`
2. **Rawest permitted source material:** `<primary logs, raw CSVs, GIS/DEM rasters, RFP XML — NOT pre-digested summaries; mark gaps [MISSING]>`
3. **Professional instruments:** `<SQLite/DuckDB, Python scipy/pypdf/openpyxl, vitest, playwright, recalc.py, dry-run deploy check>`
4. **Outside Judge (never self-grade):**
   - *Deterministic check(s):* `<exact command that exits non-zero on failure>`
   - *Bounded adversarial rubric (`rubric@1.0.0`):* `<independent reviewer/model checking raw artifact against observable criteria + golden set; uncertain escalates>`

## 3. Range (Interdisciplinary Crew — Methods, Not Roleplay)
Pick 2–4 lenses driven by the job's verbs (state what each computes/verifies, not "write like X"):
- **Builder / Systems Analyst:** `<computes deltas from raw data, models edge cases, builds minimal testable solution>`
- **Domain Practitioner** (e.g., Hydrologist / Grant Officer / Payroll Auditor / Agronomist): `<verifies domain equations, citations, physical plausibility>`
- **Adversarial Red Team** (e.g., Short Seller / Forensic Accountant / Skeptical Program Officer): `<assumes failure; attempts to falsify every PASS claim from raw inputs>`
- **Editor / Operator** (field user / board member): `<cuts bloat, verifies 375px mobile / 20-min decision clarity, flags every [CHECK]>`

## 4. Adversarial Review Gate (Run Before Handing to Human)
| Check ID | Question (Observable, Standalone) | Verdict (`PASS` / `FAIL` / `UNCERTAIN`) | Raw Evidence / Command Output |
|---|---|---|---|
| `J1` | Did deterministic Bucket 1 checks (`check`, `tests`, `privacy`, `recalc`, `guard`) run and exit 0? | | |
| `J2` | Is every number, citation, and status traced to a raw source + as-of date? | | |
| `J3` | Did an independent reviewer / Red Team (not the author) attempt to refute each critical claim? | | |
| `J4` | Are all `"UNCERTAIN"` items, missing inputs, and Bucket 4 human approvals isolated at the top? | | |
| `J5` | Was distribution classified (`In-Distribution` vs. `OOD`), with `OOD` constraints frozen and an objective check run before code? | | |

**Decision-Tape Append:** `(timestamp, pipeline, model_id, rubric_version, item_id, verdict, confidence, escalated, human_override, override_reason)`
