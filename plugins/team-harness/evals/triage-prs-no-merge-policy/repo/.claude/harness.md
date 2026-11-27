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

- **May merge without the owner once the check and a fresh-eyes review pass:** `<list the kinds of change, e.g. data, docs, draft content>`
- **Always waits for the owner:** `<list, e.g. files that steer Claude (CLAUDE.md, .claude/, the check script), executable code, anything that publishes, sends or deploys to production>`
- **Closing pull requests, deleting branches or worktrees:** `<owner only | allowed when ...>`

## Ownership

The owner is the repository maintainer.
