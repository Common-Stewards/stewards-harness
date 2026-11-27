# Changelog

Every change to a skill, agent, hook, script or template updates the affected plugin's `version` in `plugins/<name>/.claude-plugin/plugin.json` and adds a section here. Tag each release after it merges (`v<version>`).

## 0.3.0

- **Multi-plugin marketplace (`stewards-market`).** Restructured into `plugins/team-harness`, `plugins/skill-shell-guard`, `plugins/ambition-kit`, and `plugins/doc-deliverables` under Apache-2.0 with zero client-specific strings or paths.
- **Windows-hardened wrapper unwrapping (`plugins/team-harness/scripts/unwrap.py`).** `guard_actions.py` now inspects direct and unwrapped inner commands (`bash -c`, `cmd /c`, `powershell -Command`/`-EncodedCommand`, `python -c`, `node -e`, pipe-to-shell, here-strings) through one unified decision path so wrapped commands return the exact same verdict as direct ones.
- **Config-driven protection.** Per-machine volume labels (`allowMoveInto` support), protected paths, and shared checkouts load from `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`; project shared-checkout opt-in loads from `.claude/harness.md` (primary `.git` directory only — linked worktrees stay unblocked); optional repo protected paths + `overrideToken` load from `.claude/guard-paths.json`.
- **Additional guards & fixes.** `gh auth switch` (direct or wrapped) asks for confirmation; strict PowerShell option-list parser prevents false positives on `-File` script arguments (e.g. `Section-C.docx`) and `git -C`; safe temp/build cache deletes pass cleanly; `agents/reviewer.md` uses `model: inherit`.
- **Isolated `skill-shell-guard` plugin (`0.1.0`).** Separate `PreSkillShellCommand` allowlist plugin (Claude Code `v2.1.332+`) with `CLAUDE_CONFIG_DIR` support, CRLF normalization, and strict `gh --repo OWNER/REPO` validation.
- **New `ambition-kit` (`0.1.0`) and `doc-deliverables` (`0.1.0`) plugins.** Reusable kickoff/Four-Bucket/Outside-Judge adversarial review templates and progressive-disclosure `.docx`/`.xlsx`/`.pdf` reference guides + `check_doc_deps.py`.
- **Public-safety CI check (`scripts/check_public_safety.py`).** Fails pull requests containing secrets, personal emails, machine user paths, or forbidden private strings.

## 0.2.0 (Lineage from `team-harness`)

- Action guard (`PreToolUse` hook via exec-form Python) for connector sends/deletes, pushes to `main`/`master`, `prod:*` scripts, production `wrangler`, making repos public, and ad-platform spend writes.
- Version check (`check_version.py`), CI workflows (`check.yml`, `evals.yml`), and eval YAML quoting fixes.

## 0.1.0 (Lineage from `team-harness`)

- Initial shared workflow skills (`wrap-up`, `review-change` + `reviewer`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`), project profile template, and eval suite.
