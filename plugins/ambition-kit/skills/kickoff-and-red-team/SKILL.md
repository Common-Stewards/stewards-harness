---
name: kickoff-and-red-team
description: Structures ambitious project kickoffs and adversarial pre-human reviews using Rieseberg's Altitude, Depth, Outside Judge, and Range dimensions mapped onto the Four-Bucket Decision Cascade. Use when kicking off a new project, scoping a deliverable, designing an evaluation rubric, or running a pre-handoff adversarial review for Bucket 4 sign-off.
model: inherit
effort: high
---

# Kickoff and Adversarial Review

Frame every non-trivial project as a verifiable decision system rather than prose. Copy or fill [kickoff-rubric.md](../../templates/kickoff-rubric.md) before starting implementation, and run its adversarial review gate (`J1`–`J5`) before handing the result to the human owner.

## Core Principles

1. **Speed comes last.** Never optimize prose speed before sorting steps into the Four-Bucket Decision Cascade.
2. **Altitude (goal behind the goal).** Lift the request from an isolated artifact to the system or decision it serves. State the job as a verb ("who needs to decide, verify, prevent, or adopt what under which constraints") and set a hard, measurable Locke–Latham target treated as feasible until proven impossible.
3. **Partition every workflow upfront into four explicit buckets:**
   - **Bucket 1 (Deterministic code — never LLM):** arithmetic, date math, schema validation, deduplication, banned-literal checks, privacy/leak scans, git/file guards. Models miscount and treat dates as strings, so compute these deterministically.
   - **Bucket 2 (Bounded judgment & selection):** atomic rubric checks (`yes/no`, fixed `choice`, ordered `score`) with one judgment per question, observable criteria, standalone levels, a mandatory `"uncertain"` / `"other"` exit, and semantic version tags (`<name>@1.0.0`) tested against a labeled golden set.
   - **Bucket 3 (Frontier LLM / Vision — only after B1 and B2):** open-ended drafting, code synthesis, free-text extraction, simulation, and adversarial red-teaming on items that clear Bucket 1 and either pass or escalate out of Bucket 2.
   - **Bucket 4 (Human-only irreversible):** merges to `main`, production deploys, external sends/publishes, payments, deleting records, changing permissions, or overwriting shared team docs. Agents prepare drafts and proposals only.
4. **Distribution Check (In-Distribution vs. Out-of-Distribution / OOD).** Before writing implementation code, classify whether the domain semantics, equations, data schemas, or regulatory rules are standard (`In-Distribution`) or novel/bespoke (`OOD` — for example watershed hydrology modeling, custom agroforestry schemas, or field-survey pipelines). When a task is `OOD`:
   - Freeze non-default domain constraints explicitly in the brief (units, coordinate systems, invariants, edge cases) so models cannot silently fall back to training-distribution defaults.
   - Separate open exploration/prototyping from production implementation (spike first, lock invariants, then implement).
   - Define at least one objective Bucket 1 or Bucket 2 check (unit test, reference dataset, or explicit rubric) *before* writing production code.

## Step 1: Kickoff Brief (Altitude, OOD Gate, Depth, Range)

Complete Sections 1–3 of [kickoff-rubric.md](../../templates/kickoff-rubric.md):

1. **Depth — rawest material & real instruments.** Work from primary logs, raw CSVs, schemas, or specifications rather than pre-digested summaries, while obeying project privacy rules (no PII, no secrets, no restricted folders). Use real instruments (`python`, `openpyxl`, `recalc.py`, SQLite/DuckDB, test runners, build/dry-run checks) and ask what a top practitioner would check unasked. Mark missing inputs `[MISSING]`.
2. **Outside Judge (never self-grade).** Define the exit gate upfront: exact Bucket 1 commands that exit non-zero on failure, paired with an independent Bucket 2 bounded rubric checked by a fresh reviewer or model that did not write the draft.
3. **Range — interdisciplinary crew by method, not roleplay.** When a task spans distinct failure modes, fan out 2–4 parallel lenses defined by what each computes or refutes (Builder/Systems Analyst, Domain Practitioner, Adversarial Red Team, Editor/Operator).
4. **Optional Stage 1–2 spec & drift pass (hosts with `egm` installed).** If the host has `egm` installed and the deliverable is a major multi-file spec, architecture brief, high-stakes plan, or architecture-convergence sweep (or when `docs/designs/` or `SPEC.md` may have drifted from code), offer `/egm:egm-review <spec>` or `/egm:egm-drift-report <dir>` (or `/egm:egm-review-loop` for non-code docs) as an optional Stage 1–2 fresh-eyes pass before implementation and wait for human approval before running it, while keeping `team-harness:review-change` + `J1`–`J5` as the universal Stage 3 merge gate.

## Step 2: Adversarial Review Gate (`J1`–`J5`)

Before handing work to the human owner, complete Section 4 of [kickoff-rubric.md](../../templates/kickoff-rubric.md) using raw outputs:

| Check | Requirement | Action if not `PASS` |
|---|---|---|
| `J1` | All Bucket 1 checks (`check`, unit tests, privacy scan, `recalc`, guards) ran after the final edit and exited `0` | Fix or block release |
| `J2` | Every metric, citation, and status traces to a raw source and as-of date | Mark `[CHECK]` or `[MISSING]` |
| `J3` | An independent reviewer / red team attempted to refute each critical claim | Re-run review or downgrade claim |
| `J4` | All `"UNCERTAIN"` items, missing inputs, and Bucket 4 approvals appear at the top of the handoff | Reorder handoff summary |
| `J5` | Distribution classified (`In-Distribution` vs. `OOD`); if `OOD`, non-default constraints were frozen, exploration separated from implementation, and an objective check ran | Freeze constraints & add objective check |

## Step 3: Decision-Tape & Shadow-Mode Scaling

When automating recurring Bucket 2 triage or rubric gates:

- Log every automated judgment to an append-only decision tape: `(timestamp, pipeline, model_id, rubric_version, item_id, verdict, confidence, escalated, human_override, override_reason)` so human overrides grow the golden eval set automatically.
- Run new gates in shadow mode for 1–2 weeks alongside the existing path and promote only confidence bands (`0.80`, `0.90`, `0.95`) that match human calls.
- Keep general frontier models until a pipeline exceeds ~50 bounded decisions per week or hits measurable cost/latency limits with a verified golden set.
