---
name: kickoff-and-red-team
description: Structures a high-stakes project kickoff and adversarial review by separating work into deterministic code, bounded rubrics, specialist analysis, and human-only approvals, verified by an independent Outside Judge. Use when kicking off a new project, designing an evaluation rubric, or running a pre-handoff adversarial review.
model: inherit
effort: medium
---

# Kickoff and Adversarial Review

Frame the work around the real decision behind the deliverable before writing code or prose, then verify results with an independent Outside Judge rather than self-grading.

## Procedure

1. Copy the brief template at [`../../templates/kickoff-rubric.md`](../../templates/kickoff-rubric.md) into the task or project plan.
2. **Altitude (goal behind the goal):** State the job as a verb (what a person needs to decide, verify, or prevent), set a concrete target, and assign every step to one of four buckets:
   - **Bucket 1 (deterministic code):** math, dates, schema validation, privacy scans, file/git guards.
   - **Bucket 2 (bounded rubric):** atomic observable `PASS` / `FAIL` / `UNCERTAIN` checks with an explicit escalation path.
   - **Bucket 3 (LLM synthesis and exploration):** drafting, code generation, modeling, and adversarial refutation only after Bucket 1 and Bucket 2 constraints are defined.
   - **Bucket 4 (human-only irreversible):** deploying to production, sending external messages, publishing, spending money, or pushing directly to `main` when project policy requires review or when in doubt.
3. **Depth (rawest permitted material and instruments):** Work from primary logs, raw CSVs, schemas, or official specs rather than secondary summaries. Mark missing inputs `[MISSING]` instead of guessing. Run real deterministic tools (tests, linters, spreadsheets, scripts) as your first Outside Judge.
4. **Range (interdisciplinary crew, not roleplay):** Assign 2 to 4 concrete analytical roles driven by the job's verbs (systems analyst, domain practitioner, adversarial red team, operator/editor) and specify what each computes or tries to falsify.
5. **Adversarial review gate:** Before handing work to a human reviewer, complete checks `J1` through `J4` in the template using raw command output and isolate all `UNCERTAIN` items and Bucket 4 decisions at the top.
