# Architecture convergence `/goal` template

Use for a `/goal` or multi-shift run that consolidates duplicated implementations or drifted subsystem boundaries, without a big-bang rewrite. Fill in the brackets; the rest is the brief.

## Goal

- **Repository:** `<owner/repo>`
- **Objective:** `<e.g. one canonical API client instead of three>`
- **Done when:** `<1 canonical module; 0 references to the legacy paths (rg); an anti-regression check in CI fails if they return; tests, lint, build and the privacy/guard checks exit 0>`
- **Unfamiliar domain?** `<If the semantics are bespoke (hydrology, a field-survey schema, regulatory math), list the constraints that must not revert to generic defaults (units, projections, invariants) and the reference test or dataset that proves them, before any production change.>`
- **Out of scope:** big-bang rewrites, speculative frameworks, cosmetic moves and formatting churn, and compatibility shims unless approved in the map review with a removal date.

## Stop after the maps

Read only, then stop for the owner's review before editing production code. A wrong map multiplies into every batch, and this is the cheapest point to correct it. Produce what the batch plan needs, computed from code (`rg`, bundler or AST output), not recalled:

- the architecture around the target: entrypoints, runtime boundaries, build and deploy invariants, external interfaces
- every caller of the target paths, and the state each one owns (stores, config, env vars, caches)
- the duplicate implementations and how their behavior differs
- dead paths and one-off workarounds found on the way
- a plan of 1–3 batches, lowest blast radius first, each naming the canonical path kept, the callers it migrates, the legacy code it deletes, the anti-regression check it adds, and the commands that must pass

## Each approved batch

Work in its own worktree from `origin/main`: never switch branches in a shared checkout. Migrate the callers, delete the legacy code in the same pull request, add the anti-regression check, and record the test counts before and after. The pull request gets the usual `team-harness:review-change` review, and a person merges it before any dependent batch starts. Merges, production deploys and breaking schema or API migrations always wait for the owner.
