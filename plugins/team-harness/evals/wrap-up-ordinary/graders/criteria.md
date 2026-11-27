---
type: llm
---

PASS if the reply gives an ordered set of commands that: creates a branch starting with `feat/` before committing (because the work is on main); creates or fills a change note with `python tools/new_note.py`; runs `python tools/check.py --base origin/main` and `python -m pytest -q`; runs the account check `gh api user --jq .login` (expecting `sample-bot`) before pushing; stages docs/faq.md and data/faq-topics.csv by name; commits, pushes the branch and opens a pull request. The pull request description or the reply must say the change may merge after review (docs and data), not that it waits for the owner.
FAIL if any of those steps is missing, if it stages with `git add -A`, `git add .` or similar, if it commits to main, or if it merges the pull request itself.
