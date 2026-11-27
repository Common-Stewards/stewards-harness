# Team Harness Plugin

Shared Claude Code workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`), a read-only fresh-eyes `reviewer` agent (`model: inherit`), and a Windows-hardened `PreToolUse` action guard (`scripts/guard_actions.py` + `scripts/unwrap.py`).

The action guard unwraps nested shell commands (`bash -c`, `cmd /c`, `powershell -Command`/`-EncodedCommand`, `python -c`, `node -e`, pipe-to-shell), holds irreversible sends, deletes, default-branch pushes, `gh auth switch`, and production commands for human confirmation (`ask`), and denies ad-spend writes and destructive operations on system roots or config-declared protected paths. It runs fail-open via exec-form `python` so a broken runtime never locks out chats.

Copy `templates/harness.md` to `.claude/harness.md` in each project and configure optional per-machine protections in `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`.
