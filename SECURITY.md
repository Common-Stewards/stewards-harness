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

1. **Scoped fail-closed `PreToolUse` (`team-harness`):** Hooks run via `scripts/run_hook.mjs` (`SessionStart` is always warning-only). When `STEWARDS_FAIL_CLOSED=1`, `--agy`, malformed `guard.json`, non-empty/malformed `noAccessPaths`, or `allowedLanes` is active, hook errors fail closed (`deny`). On single-org machines without privacy/lane isolation, hook errors warn on stderr, allow read-only tools, and emit `ask` (upgraded to `deny` in non-interactive modes) on mutating/MCP tools.
2. **Isolated `PreSkillShellCommand` (`skill-shell-guard`):** Ships as a separate plugin so older Claude Desktop runtimes (`< v2.1.332`) never lose `team-harness` hooks if the newer event is unsupported.
3. **Human-only irreversible actions (`ask`):** External sends/publishes, default-branch pushes, production deploys, `gh auth switch`, making repositories public, deletes on configured protected volumes and paths, direct edits on repo-protected paths or repository execution/policy files, and moves touching Windows drive roots (`C:\`), `C:/Windows`, or `Program Files` require explicit human confirmation (`ask`, upgraded to `deny` in non-interactive modes outside `default`/`plan`/`auto`/`acceptEdits`). Moves, renames, and direct edits on configured protected volumes and machine-protected paths are allowed.
4. **Always-protected system, credential, and privacy boundaries (`deny`):** Deletes on filesystem/drive roots, home directory, Windows system directories, and credential/config directories (`~/.ssh`, `~/.claude*`, active `CLAUDE_CONFIG_DIR`, `~/.codex*`, `~/.grokbot*`, `~/.gemini/config`), moves/writes on credential, home, or POSIX roots (except active `plans/`/`memory/` and `~/.ssh/known_hosts` `ask`), `noAccessPaths`, `validated_merge.py --admin`, and org lane violations remain hard-denied.
5. **Cooperative validated auto-merge gatekeeper (`validated_merge.py`):** In repositories with `Mode: validated-auto` in base-branch `.claude/harness.md`, routine PRs merge via `validated_merge.py` only after required GitHub CI (`gh pr checks --required`) and an independent cross-model read-only CLI review (`claude` risk-tiered `sonnet` at `medium` effort -> `opus` at `high` effort for non-Claude authors, `gemini` read-only plan mode for Claude-authored PRs, or opt-in `--validator codex`; running in an empty temp dir with `GH_TOKEN`/`GITHUB_TOKEN` and agent markers stripped) return `READY` with zero blockers on the exact commit-pinned diff. PRs touching owner-gated paths (including renamed sources) pause until explicit owner approval (`--owner-approved`, gated as `ask`). Fork PRs, non-default base branches, repeated validation loops past `--max-rounds`, and diffs exceeding base-branch `Max auto-merge diff` (default 120,000 bytes after allowlisted lockfile summary) always require owner review. Local metadata-only merge telemetry (`${CLAUDE_CONFIG_DIR}/merge-telemetry.jsonl`, zero free text or secrets) rotates automatically at 500 lines / 256 KB.
6. **Cloud model data retention & zero-egress boundaries:** Frontier Covered Models such as Claude Opus 5.6 enforce 30-day server-side data retention by default unless an organization holds an eligible zero-data-retention (ZDR) arrangement. Keep zero-egress private or sensitive client data strictly on local models (`local-llm`, fail-closed when unavailable) and out of non-ZDR cloud sessions; `validated_merge.py` transmits only commit-pinned diffs of already-hosted GitHub pull requests to independent validators.

## Reporting a Vulnerability

If you discover a guard bypass or accidental data exposure, open a private security advisory on GitHub or contact the repository maintainer directly rather than posting exploit details in a public issue.
