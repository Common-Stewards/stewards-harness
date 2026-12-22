# Team Harness (`team-harness@stewards-market`)

Shared Claude Code workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`), a read-only fresh-eyes `reviewer` agent (`model: inherit`), a fail-open `SessionStart` Python/`guard.json` environment check, and a Windows-hardened `PreToolUse` action guard (`scripts/guard_actions.py` + `scripts/unwrap.py`).

## Install

```text
/plugin install team-harness --marketplace Common-Stewards/stewards-harness
```

The action guard unwraps nested shell commands (`sh`/`bash`/`zsh -c`, `cmd /c`, `powershell`/`pwsh -Command`/`-EncodedCommand`, `python -c`/heredocs, `node -e`, `eval`, `wsl`, `xargs`, `iex`, `Invoke-Command`, `Start-Process`, pipe-to-shell), holds irreversible sends, deletes (including deletes via `rm`, `Remove-Item`, `Get-ChildItem | Remove-Item`, `.NET [IO.File]::Delete`, Python/Node delete calls, `find -delete`/`-exec`, `rclone purge|sync|delete`, `git clean -f`, `robocopy /MIR`, `rsync --delete` on config-declared protected volumes and paths), moves/renames touching Windows drive roots (`C:\`) or `Windows`/`Program Files` directories, default-branch pushes, `gh auth switch`, and production commands for human confirmation (`ask`), allows moves and renames on protected volumes and paths in any direction, and denies ad-spend writes, deletes on always-protected system or credential roots, and moves/renames on credential, home, or POSIX root paths. Both `SessionStart` and `PreToolUse` hooks run fail-open via exec-form `python` so a missing runtime never locks out chats.

Copy `templates/harness.md` to `.claude/harness.md` in each project, use `templates/arch-convergence-goal.md` for Maps-first architecture convergence runs, and configure optional per-machine protections in `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` (`~/.ssh`, `~/.claude*`, `~/.codex*`, `~/.grokbot*`, `~/.gemini/config`, `codex login/logout`, and unsafe assistant CLI sandbox-bypass flags are blocked automatically).
