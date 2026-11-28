# Skill Shell Guard (`skill-shell-guard@stewards-market`)

Isolated `PreSkillShellCommand` allowlist hook (`scripts/guard_skill_shell.py`) that blocks unsafe inline skill shell preprocessors (`` !`cmd` `` and fenced ```` ```! ```` blocks) before Claude sees a skill's output. Requires Claude Code `v2.1.332+`.

## Install

```text
/plugin install skill-shell-guard --marketplace Common-Stewards/stewards-harness
```

Adapted for Windows and Unix with exec-form `python` invocation, `CLAUDE_CONFIG_DIR`-aware allowlist loading (`skill-shell-guard.json`), CRLF line-ending normalization (rejecting stray bare `\r`), and strict `gh ... --repo OWNER/REPO` validation without permitting external hosts or URLs.

Shipped separately from `team-harness` so older Claude Desktop runtimes (`< v2.1.332`) never lose `PreToolUse` protection when `PreSkillShellCommand` is unsupported.
