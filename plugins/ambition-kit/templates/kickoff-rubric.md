# Project Kickoff and Adversarial Review Brief — `<Project / Scope>`

## 1. Altitude (Goal Behind the Goal and Four-Bucket Partition)

- **Job as a verb:** "`<Who>` needs to `<decide / verify / prevent / adopt>` `<outcome>` under `<constraints>` within `<time/budget>`."
- **Measurable target:** "`<Exact target — treat as feasible until proven impossible.>`"
- **Four-Bucket Allocation:**
  - **Bucket 1 (Deterministic code — never LLM):** `<math, dates, schema, privacy scan, file/git guards>`
  - **Bucket 2 (Bounded rubric `rubric@vX.Y.Z` — `PASS`/`FAIL`/`UNCERTAIN`):** `<eligibility checks, QA criteria, thresholds>`
  - **Bucket 3 (LLM synthesis/exploration — after B1/B2):** `<drafting, code generation, simulation, adversarial challenge>`
  - **Bucket 4 (Human-only irreversible):** `<prod deploy, external send/publish, signed partner doc, spend, or default-branch push when policy requires review / in doubt>`

## 2. Depth (Rawest Material, Professional Instruments, and Outside Judge)

1. **What would a top practitioner check here that was not asked for?** `<missing failure mode, holdout test, sensitivity/accessibility check>`
2. **Rawest permitted source material:** `<primary logs, raw CSVs, specs — not secondary summaries; mark gaps [MISSING]>`
3. **Professional instruments:** `<pytest, vitest, playwright, SQLite/DuckDB, openpyxl/recalc, dry-run deploy>`
4. **Outside Judge (never self-grade):**
   - *Deterministic check(s):* `<command that exits non-zero on failure>`
   - *Bounded adversarial rubric (`rubric@1.0.0`):* `<independent reviewer checking raw artifacts against observable criteria; UNCERTAIN escalates>`

## 3. Range (Interdisciplinary Crew — Methods, Not Roleplay)

Pick 2 to 4 lenses driven by the job's verbs and state what each computes or verifies:

- **Builder / Systems Analyst:** `<computes deltas from raw data, tests edge cases, builds minimal verifiable solution>`
- **Domain Practitioner:** `<verifies domain equations, citations, and real-world plausibility>`
- **Adversarial Red Team:** `<assumes failure; attempts to falsify every PASS claim from raw inputs>`
- **Editor / Operator:** `<cuts bloat, checks end-user readability and mobile layout, flags unverified claims>`

## 4. Adversarial Review Gate (Complete Before Human Handoff)

| Check ID | Observable Question | Verdict (`PASS` / `FAIL` / `UNCERTAIN`) | Raw Evidence / Command Output |
|---|---|---|---|
| `J1` | Did deterministic Bucket 1 checks (tests, lint, privacy, guard) run and exit 0? | | |
| `J2` | Is every number, citation, and status traced to a raw source and as-of date? | | |
| `J3` | Did an independent reviewer or red team (not the author) attempt to refute critical claims? | | |
| `J4` | Are all `UNCERTAIN` items, missing inputs, and Bucket 4 approvals isolated at the top? | | |

**Decision-Tape Row:** `(timestamp, pipeline, model_id, rubric_version, item_id, verdict, confidence, escalated, human_override, override_reason)`
