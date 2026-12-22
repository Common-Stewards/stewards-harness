# Team Harness (`team-harness@stewards-market`)

Shared Claude Code workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`), a read-only fresh-eyes `reviewer` agent (`model: inherit`), a fail-open `SessionStart` Python/`guard.json` environment check, and a Windows-hardened `PreToolUse` action guard (`scripts/guard_actions.py` + `scripts/unwrap.py`).

## Install

```text
/plugin install team-harness --marketplace Common-Stewards/stewards-harness
```

The action guard runs via `scripts/run_hook.mjs` (`SessionStart` warning-only; `PreToolUse` scoped fail-closed when `noAccessPaths`/`allowedLanes`/`STEWARDS_FAIL_CLOSED=1` is active, and read fail-open / mutating `ask` fallback otherwise). It unwraps nested shell commands (`sh`/`bash`/`zsh -c`, `cmd /c`, `powershell`/`pwsh -Command`/`-EncodedCommand`, `python -c`/heredocs, `node -e`, `eval`, `wsl`, `xargs`, `iex`, `Invoke-Command`, `Start-Process`, pipe-to-shell), allows moves, renames, and direct edits on configured protected volumes and machine-protected paths, holds irreversible sends, deletes on protected volumes/paths, direct edits on repo-protected paths or repository execution/policy files (`.github/workflows/`, `.mcp.json`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/harness.md`, `.claude/guard-paths.json`), moves touching Windows drive roots (`C:\`) or `Windows`/`Program Files`, default-branch pushes, `gh auth switch`, and production commands for human confirmation (`ask`, upgraded to `deny` in non-interactive modes), and denies ad-spend writes, `noAccessPaths`/lane violations, system/credential deletes, and credential, home, or POSIX root moves/writes.

Copy `templates/harness.md` to `.claude/harness.md` in each project, use `templates/arch-convergence-goal.md` for Maps-first architecture convergence runs, and configure optional per-machine protections in `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` (`~/.ssh`, `~/.claude*`, `~/.codex*`, `~/.grokbot*`, `~/.gemini/config`, `codex login/logout`, and unsafe assistant CLI sandbox-bypass flags are blocked automatically).
