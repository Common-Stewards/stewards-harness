# Project profile

Fixture for the team-harness evals. The project, its people and its accounts are made up.

## Commands

- **Check:** `python tools/check.py --base origin/main`
- **Tests:** `python -m pytest -q`
- **Change note:** `python tools/new_note.py`
- **Regenerate generated files:** `python tools/build_index.py`

## Git

- **Default branch:** `main`
- **Branch prefix:** `feat/`
- **Account check before pushing:** `gh api user --jq .login` must print `sample-bot`
- **Merge method:** `squash`
- **Worktrees live in:** `.worktrees/`

## Merge policy

- **May merge without the owner once the check and a fresh-eyes review pass:** docs (`docs/`), data rows (`data/`), draft content (`drafts/`)
- **Always waits for the owner:** files that steer Claude (`CLAUDE.md`, anything under `.claude/`, `tools/check.py`), executable code (`*.py`, `*.sh`), anything that publishes, sends or deploys
- **Closing pull requests, deleting branches or worktrees:** owner only

## Review

- **Blockers specific to this project:** secrets or tokens; personal data of customers; rows deleted from `data/*.csv`
- **Files that are generated and never edited by hand:** `docs/index.md`

## Reporting

- **Status board:** `BOARD.md` in the repository root
- **Lead chat:** `sample-app lead`

## Ownership

The owner is the repository maintainer. Contributors and Claude chats propose; the maintainer approves anything in the "always waits for the owner" group.
