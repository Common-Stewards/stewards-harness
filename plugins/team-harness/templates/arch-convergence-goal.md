# Architecture Convergence `/goal` Template

Use this template for `/goal` or multi-shift (`SPEC.md` / `features.json` / `PROGRESS.md`) runs that consolidate duplicated implementations, divergent patterns, or drifted subsystem boundaries without big-bang rewrites.

---

## 0. Scope, Non-Goals, and Distribution Check

- **Repository:** `<owner/repo>`
- **Target subsystem / objective:** `<e.g., Unify 3 overlapping API clients into 1 canonical module and delete the legacy 2>`
- **Verifiable completion state:** `<1 canonical module, 0 production imports of legacy paths, CI check passing>`
- **Distribution Check (`In-Distribution` vs. `OOD`):** `<Standard refactor OR novel domain math/schema — if OOD, freeze non-default invariants and name the golden test/reference dataset before Phase 1>`
- **Non-goals:**
  - No big-bang rewrites or speculative frameworks.
  - No cosmetic folder moves or unrelated formatting churn.
  - No compatibility shims unless explicitly approved in Phase 0 with a removal ticket.
- **Hard guardrails (Bucket 1 & Bucket 4):**
  - Never switch branches inside a shared primary checkout; create an isolated sibling `git worktree` from `origin/main` for each batch.
  - Merges, production deploys, and breaking schema/API migrations remain Bucket 4 (human approval required).

---

## Phase 0: Maps Only (Read-Only -> Human Review Gate)

Produce the 6 items below and **stop before editing production code**:

1. **Architecture map:** Entrypoints, runtime boundaries, build/deploy invariants, and external interfaces.
2. **Dependency graph:** Every caller/importer of the target paths (computed deterministically via `rg` or bundler/AST output).
3. **State ownership map:** Single source of truth for each mutable store, config file, env var, or cache.
4. **Duplicate-implementation inventory:** Files/functions solving the same job twice, noting behavioral differences.
5. **Deviation & dead-path inventory:** One-off workarounds, orphaned helpers, and stale flags.
6. **Batch plan (1–3 isolated worktree batches max, ordered lowest blast radius first):**
   - **Canonical path kept:** `<file/symbol>`
   - **Callers to migrate:** `<exact file list>`
   - **Deletion Test (mandatory):** `<exact legacy files/symbols/routes deleted in this batch>`
   - **Bucket-1 CI anti-regression check:** `<lint rule, grep test, or schema gate preventing re-introduction>`
   - **Verification commands:** `<exact commands that must exit 0>`

---

## Phases 1–3: Execute Approved Worktree Batches (`N <= 3`)

For each human-approved batch:

1. Create an isolated sibling worktree from `origin/main` (`git worktree add ../<repo>-conv-b<N> -b refactor/<slug>-b<N> origin/main`).
2. Run baseline test/typecheck/build commands and record pass counts.
3. Migrate all callers in the batch to the canonical path without wrapper shims.
4. **Pass the Deletion Test:** delete the legacy files/exports/flags in the same PR and confirm `0` remaining references via `rg`.
5. **Add the Bucket-1 CI anti-regression check** so the deleted pattern fails CI if reintroduced.
6. Run full tests, lint, build, and privacy/guard checks (`exit 0`).
7. Run an **independent Outside Judge review** on the diff (caller parity, zero zombie shims, anti-regression check effectiveness).
8. Open the PR and wait for human merge before starting dependent batches.
