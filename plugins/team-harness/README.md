# Team Harness (`team-harness@stewards-market`)

Shared Claude Code workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`, `local-llm`, `x-bookmark-review`), a read-only fresh-eyes `reviewer` agent (`model: inherit`), a validated auto-merge gatekeeper (`scripts/validated_merge.py`), a fail-open `SessionStart` Python/`guard.json` environment check, and a Windows-hardened `PreToolUse` action guard (`scripts/guard_actions.py` + `scripts/unwrap.py`).

## Install

```text
/plugin install team-harness --marketplace Common-Stewards/stewards-harness
```

The action guard runs via `scripts/run_hook.mjs` (`SessionStart` warning-only; `PreToolUse` scoped fail-closed when `noAccessPaths`/`allowedLanes`/`STEWARDS_FAIL_CLOSED=1` is active, and read fail-open / mutating `ask` fallback otherwise). It unwraps nested shell commands (`sh`/`bash`/`zsh -c`, `cmd /c`, `powershell`/`pwsh -Command`/`-EncodedCommand`, `python -c`/heredocs, `node -e`, `eval`, `wsl`, `xargs`, `iex`, `Invoke-Command`, `Start-Process`, pipe-to-shell), allows moves, renames, and direct edits on configured protected volumes and machine-protected paths, holds irreversible sends, deletes on protected volumes/paths, direct edits on repo-protected paths or repository execution/policy files (`.github/workflows/`, `.mcp.json`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/harness.md`, `.claude/guard-paths.json`), moves touching Windows drive roots (`C:\`) or `Windows`/`Program Files`, default-branch pushes, direct `gh pr merge` / REST & GraphQL PR merges in `validated-auto` or `owner-only` repos, `validated_merge.py --owner-approved`, `gh auth switch`, and production commands for human confirmation (`ask`, upgraded to `deny` in non-interactive modes), and denies ad-spend writes, `validated_merge.py --admin`, `noAccessPaths`/lane violations, system/credential deletes, and credential, home, or POSIX root moves/writes.

For repositories opting into `Mode: validated-auto` in `.claude/harness.md`, `scripts/validated_merge.py <PR> --repo OWNER/REPO` verifies multi-account `ghAccountByOwner` routing, PR preconditions, base-branch owner-gated paths (including renamed sources), required GitHub CI (`gh pr checks --required`), and an independent cross-model read-only CLI review (`codex` or `claude`) on the commit-pinned diff before squash-merging with `--match-head-commit`.

Copy `templates/harness.md` to `.claude/harness.md` in each project, use `templates/arch-convergence-goal.md` for Maps-first architecture convergence runs, and configure optional per-machine protections in `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` (`~/.ssh`, `~/.claude*`, `~/.codex*`, `~/.grokbot*`, `~/.gemini/config`, `codex login/logout`, and unsafe assistant CLI sandbox-bypass flags are blocked automatically).
