# Project profile: stewards-harness

Shared workflow skills read this file for repository-specific check commands, branch rules, and merge policy.

## Owner

Common Stewards repository maintainer. Routine changes may merge automatically via `validated_merge.py` once required CI (`check`) and an independent cross-model review pass; owner-gated guard, hook, workflow, and policy paths always require explicit owner approval in chat after verification.

## Commands

- **Check:** `python scripts/check_public_safety.py . && python plugins/team-harness/scripts/check_skills.py . && python scripts/check_version.py origin/main`
- **Tests:** `python plugins/team-harness/scripts/test_guard_actions.py && python plugins/team-harness/scripts/test_unwrap.py && python plugins/team-harness/scripts/test_validated_merge.py && python plugins/team-harness/scripts/test_check_skills.py && python plugins/skill-shell-guard/scripts/test_guard_skill_shell.py && python plugins/doc-deliverables/scripts/test_check_doc_deps.py && python plugins/doc-deliverables/skills/writing-two-pass/scripts/test_validate_prose.py && python scripts/test_check_public_safety.py`
- **Change note:** none. Update the touched plugin's `.claude-plugin/plugin.json` version and add an entry to `CHANGELOG.md`.

## Git

- **Lane:** `cs`
- **Default branch:** `main`
- **Branch prefix:** `feat/` or `fix/`
- **Direct pushes to the default branch:** blocked by GitHub branch protection and local pre-tool hooks; always open a pull request.
- **Shared checkout:** Shared checkout: never switch branch

## Merge policy

- **Mode:** `validated-auto`
- **Owner-gated paths:** `.github/workflows/`, `.claude/harness.md`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/guard-paths.json`, `.mcp.json`, `plugins/team-harness/scripts/`, `plugins/skill-shell-guard/scripts/`, `plugins/*/hooks/`, `scripts/`
- **May merge without the owner once required CI checks and independent cross-model review pass:** code, skills, agents, templates, tests, docs, data
- **Always waits for the owner:** owner-gated paths (require explicit owner approval in chat after cross-model verification), live production deploys, external sends/publishes, making repositories public
- **Closing pull requests, deleting branches or worktrees:** allowed after merge; owner approval required to close unmerged PRs

## Review

- **Blockers specific to this project:** any client name, personal email, real workstation user path, or secret (`check_public_safety.py` must pass with 0 findings), any unbumped plugin version when behavior files change, or any weakened hook rule without test coverage.
