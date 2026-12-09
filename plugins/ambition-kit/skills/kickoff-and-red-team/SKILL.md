---
name: kickoff-and-red-team
description: Writes a short kickoff brief for an ambitious or unfamiliar project (the job behind the request, a measurable target, what must be computed rather than judged, what needs a person's yes, and how the result will be checked) and runs one adversarial review of the finished work before handoff. Use when kicking off a new project or deliverable, scoping work in an unfamiliar domain, or preparing a high-stakes handoff.
model: inherit
effort: high
---

# Kickoff and adversarial review

A brief that names the real goal and how success will be checked lets the work go further than the request, and keeps the checking honest. Fill in [kickoff-rubric.md](../../templates/kickoff-rubric.md) before implementation; keep it to what this project needs.

## The brief

- **The job behind the request.** Who needs to decide, verify, prevent or adopt what, under which constraints. Set a specific, hard, measurable target. Treat it as feasible until shown otherwise; ambitious targets get more done than vague ones.
- **Computed, judged, or a person's yes.** Arithmetic, dates, schema checks, deduplication, privacy scans and file or git guards are done in code, because models miscount and treat dates as strings. Open-ended drafting and synthesis are the model's job. Merges to `main`, production deploys, external sends, payments, deleting records, permission changes and overwriting shared docs wait for a person; prepare them, don't do them.
- **Unfamiliar domains.** When the semantics, equations or schemas are bespoke (watershed hydrology, a field-survey schema, regulatory math), write the non-default constraints into the brief (units, projections, invariants, edge cases) so they can't quietly revert to textbook defaults. Prototype separately from production, and define one objective check (a unit test, a reference dataset or an explicit rubric) before writing production code.
- **Source material.** Work from the rawest material the project's privacy rules allow (logs, raw CSVs, schemas, specifications), not summaries, and use real instruments (test runners, SQLite or DuckDB, `recalc.py`, dry-run deploys). Mark missing inputs `[MISSING]`.

Split work across parallel subagents only when parts are independent and need different context. Don't assign fixed personas.

## Before handoff

Run the deterministic checks after the final edit; a failure is fixed or blocks the release. Then have someone who did not write the work try to refute its critical claims: the `team-harness:review-change` review where it is installed, or a fresh subagent. Trace every number, citation and status to a raw source with an as-of date, or mark it `[CHECK]`. Put uncertain items, missing inputs and the approvals the owner must give at the top of the handoff.

If the host has `egm` installed and the work is a major spec or architecture sweep, you may offer `/egm:egm-review <spec>` or `/egm:egm-drift-report <dir>` as a fresh-eyes pass before implementation. Run it only after the owner agrees.

For automating a recurring judgment (triage, rubric gates), see [decision-tape.md](../../templates/decision-tape.md).
