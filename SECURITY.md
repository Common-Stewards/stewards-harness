# Security & Public-Repository Policy

`Common-Stewards/stewards-harness` is a **public** Claude Code plugin marketplace containing strictly generic workflow skills, Windows-hardened guard scripts, and templates.

## Zero Client Data Guarantee

This repository must NEVER contain:
- Client names, organization domains, internal project names, or personal contact details
- Machine-specific file paths, drive letters, volume labels, or user directory names
- Credentials, API keys, tokens, `.env` files, or private config snippets
- Resident PII, parcel/APN owner records, or client dataset samples

All machine-specific protections load dynamically at runtime from uncommitted local files (`${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`) and repo-local config (`.claude/harness.md`, `.claude/guard-paths.json`).

Automated enforcement runs on every pull request via `scripts/check_public_safety.py` in `.github/workflows/check.yml`.

## Guard Design Principles

1. **Fail-open `PreToolUse` (`team-harness`):** `guard_actions.py` runs via Windows exec form (`"command": "python"`, `"args": [...]`) with no `"onFailure": "block"` so a bug, timeout, or missing Python installation never locks out interactive chats.
2. **Isolated `PreSkillShellCommand` (`skill-shell-guard`):** Ships as a separate plugin so older Claude Desktop runtimes (`< v2.1.332`) never lose `team-harness` hooks if the newer event is unsupported.
3. **Human-only irreversible actions:** External sends/publishes, default-branch pushes, production deploys, `gh auth switch`, making repositories public, deletes on config-declared protected volumes and paths, and moves/renames touching Windows drive roots (`C:\`), `C:/Windows`, or `Program Files` require explicit human confirmation (`ask`) and are refused in unattended runs. Moves and renames on config-declared protected volumes and paths are allowed in any direction.
4. **Always-protected system and credential roots (`deny`):** Deletes on filesystem/drive roots, home directory, Windows system directories (`C:/Windows`, `Program Files`), and credential/config directories (`~/.ssh`, `~/.claude*`, `~/.codex*`, `~/.grokbot*`, `~/.gemini/config`) remain hard-denied (`deny`), as do moves/renames touching credential/config directories, home root, or POSIX root.

## Reporting a Vulnerability

If you discover a guard bypass or accidental data exposure, open a private security advisory on GitHub or contact the repository maintainer directly rather than posting exploit details in a public issue.
