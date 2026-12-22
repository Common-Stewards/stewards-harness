# Project profile: stewards-harness

Shared workflow skills read this file for repository-specific check commands, branch rules, and merge policy.

## Owner

Common Stewards repository maintainer. Every pull request waits for owner approval because plugins in this repository execute hooks across downstream workstations.

## Commands

- **Check:** `python scripts/check_public_safety.py . && python plugins/team-harness/scripts/check_skills.py . && python scripts/check_version.py origin/main`
- **Tests:** `python plugins/team-harness/scripts/test_guard_actions.py && python plugins/team-harness/scripts/test_unwrap.py && python plugins/team-harness/scripts/test_check_skills.py && python plugins/skill-shell-guard/scripts/test_guard_skill_shell.py && python plugins/doc-deliverables/scripts/test_check_doc_deps.py && python plugins/doc-deliverables/skills/writing-two-pass/scripts/test_validate_prose.py && python scripts/test_check_public_safety.py`
- **Change note:** none. Update the touched plugin's `.claude-plugin/plugin.json` version and add an entry to `CHANGELOG.md`.

## Git

- **Lane:** `cs`
- **Default branch:** `main`
- **Branch prefix:** `feat/` or `fix/`
- **Direct pushes to the default branch:** blocked by GitHub branch protection and local pre-tool hooks; always open a pull request.
- **Shared checkout:** Shared checkout: never switch branch

## Merge policy

- **May merge without the owner:** nothing.
- **Always waits for the owner:** every change.

## Review

- **Blockers specific to this project:** any client name, personal email, real workstation user path, or secret (`check_public_safety.py` must pass with 0 findings), any unbumped plugin version when behavior files change, or any weakened hook rule without test coverage.
