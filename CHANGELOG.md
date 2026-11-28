# Changelog

Every change to a skill, agent, hook, script or template updates the affected plugin's `version` in `plugins/<name>/.claude-plugin/plugin.json` and adds a section here. Tag each release after it merges (`v<version>`).

## 0.4.0

- **New `seo-geo` plugin (`0.1.0`, MIT License).** Added `seo-audit` (containerized `run-seomator.cmd`) and 7 curated, vendor-free SEO/GEO skills (`seo-roast`, `seo-title-optimization`, `internal-linking`, `unslop-seo`, `domain-migration`, `seo-blog-images`, `proof-kb`), with audited scripts (`internal-link-graph.mjs`, `seo-image.mjs`, `verify-redirects.sh`) and MIT attribution in `NOTICE`.
- **Upgraded `doc-deliverables` (`0.2.0`, Apache-2.0).** Split the single v0.3.x `doc-deliverables` stub skill into three dedicated skills (`docx`, `xlsx`, `pdf` with `FORMS.md` and `REFERENCE.md`) plus Windows-adapted `scripts/recalc.py`, `scripts/office/soffice.py`, `scripts/check_doc_deps.py`, and `scripts/test_check_doc_deps.py`. *(Callers referencing `doc-deliverables:doc-deliverables` should switch to `doc-deliverables:docx`, `xlsx`, or `pdf`.)*
- **Upgraded `ambition-kit` (`0.2.0`, Apache-2.0).** Kept published `kickoff-and-red-team` skill name while folding in Rieseberg + Four-Bucket principles, `effort: high`, Bucket 2 atomic rubric versioning, `J1`–`J4` gate table, decision-tape/shadow-mode scaling, and expanded `templates/kickoff-rubric.md`.
- **Upgraded `team-harness` (`0.4.0`, Apache-2.0):**
  - **SessionStart diagnostics (`F10`):** Wired `plugins/team-harness/scripts/check_python_env.py` as a fail-open `SessionStart` hook in `hooks/hooks.json` warning plainly on missing/WindowsApps-stubbed `python` or missing/invalid `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`.
  - **Wrapper & compound unwrapping (`F1`):** Added heredoc extraction, inline shell/PowerShell variable expansion, and unwrapping for `eval`, `wsl`, `iex`/`Invoke-Expression`, `Invoke-Command`, `Start-Process`, `timeout`/`exec`/`nice`, `{ ... }`/`( ... )` scriptblocks, `if...then`/`for...do`, pipe-to-`xargs`, `python3.x`, and `-Ic` bundled flags.
  - **Git & production guard hardening (`F2`/`F3`/`F6`):** Caught `git -c alias.p=push`, `git push --repo=origin main`, `git push origin @`, `main>/dev/null`, configurable `protectedBranches`/`Default branch`, `wrangler deploy -e production`, `wrangler pages deploy --branch main`, and `npm run-script prod:`; eliminated false positives on `git push --tags`, `cat`/`git add scripts/prod-*.mjs`, `wrangler tail --env production`, and prose inside heredocs.
  - **GitHub write & merge-policy hardening:** Held any `gh pr merge` (even without `--admin`) when `.claude/harness.md` declares an owner-only merge policy (`May merge without the owner/admin: nothing|none`, `Always waits for the owner/admin: every change`, `Owner-only merge: true|yes`); hardened `gh api` writes to catch glued `-fbranch=main`/`-fbranch=master`/`--field=branch=main` and `PUT`/`DELETE` calls to `contents/` that omit a non-default `branch=<other>` (writes to `branch=feat/x` stay allowed).
  - **Indirect delete & path protection (`F4`/`X5`):** Expanded `$HOME` / `$env:USERPROFILE` / `%USERPROFILE%` and fixed `~/.claude*` & `/c/*`; added guards for `-LiteralPath:`, `Get-ChildItem | Remove-Item`, `find -delete`/`-exec rm`, `rclone purge|sync|delete|move`, `git -C ... clean -f`, `fs.promises.rm`, and `shutil.move`/`os.rename`.
- **P5 §6 anti-bypass & public-safety hardening (`F8`/`F9`/`X7`):** Upgraded `plugins/team-harness/scripts/check_skills.py` (+ `test_check_skills.py`) with P5 §6 anti-bypass and leak rules; upgraded `scripts/check_public_safety.py` (+ `test_check_public_safety.py`) to scan `evals/`, support `--forbidden-terms <list-or-file>` and `STEWARDS_FORBIDDEN_TERMS`, scan git commit authors/emails/messages, and catch non-UTF-8/binary surprises; pinned `@anthropic-ai/claude-code@2.1.332` and added all unit tests to `.github/workflows/check.yml`.

## 0.3.2

Minor skill addition to `team-harness` for opt-in local Ollama routing. Other plugins and guard hooks are unchanged.

- **New `local-llm` skill (`plugins/team-harness/skills/local-llm/SKILL.md`).** Guides agents on when to delegate zero-egress private tasks, high-volume Bucket 2 classification/log distillation, or quota-crunch subtasks to local Ollama (`127.0.0.1:11434`), gracefully accommodates teammates without local Ollama and mobile/web/cloud sessions (silent cloud fallback for standard tasks; fail-closed for zero-egress private data; never auto-installs Ollama or pulls models), enforces ephemeral server startup/shutdown (never leaving inference servers running indefinitely) plus `keep_alive: 0` unloading and mutex serialization, and encodes laptop hardware guardrails (`num_gpu: 0` + thread cap + free-RAM preflight for large MoE/multimodal models) and deterministic post-model verification.

## 0.3.1

Patch release for `team-harness` before the marketplace cutover. Other plugins are unchanged.

- **Records `24e1767`, which shipped on `main` without a version bump.** The guard no longer exempts the retired `t3-code` orchestration server (`IGNORE` is now empty) and no longer strips a leading `t3` word from connector tool names. Clients that cached `0.3.0` before that commit had the old behavior; `0.3.1` is the first tagged version with it.
- **Command substitution (B4).** `$(...)` (unquoted or inside double quotes) and unquoted backtick spans are kept whole by the splitter and tokenizer, so `GH_TOKEN=$(gh auth token --user NAME) git push origin main` is held like the plain push. Their contents are also checked as commands, so `echo $(git push origin main)` is held. A substitution that is only `cat` of a quoted-delimiter heredoc (the usual commit-message idiom) is treated as data. An unclosed `$(` falls back to the 0.3.0 parse. Each command is parsed both ways and the stricter verdict wins, so the new parse can add verdicts but never remove one.
- **Compound commands and runners (part of F1).** Leading `then`, `do`, `else`, `elif`, `if`, `while`, `until`, `!`, `{`, `(` and the runners `exec`, `timeout`, `nice`, `xargs` (with their options) are stripped before a command is checked, so `if …; then git push origin main; fi`, `(git push origin main)`, `timeout 60 git push origin main` and PowerShell `& { git push origin main }` are held. A `git push` fed by `xargs` is held, because its refspecs come from stdin.
- **Shared checkouts (X3).** In an opted-in shared checkout, `git checkout` is allowed only as `git checkout [<rev>] -- <paths>`, or `--ours`/`--theirs <paths>` while resolving a conflict. Before, `git checkout feat/x` got through because of the slash. `git restore .`, `git rebase`, `git merge` and `git pull --rebase` are now refused there too. Plain `git pull` is still allowed.
- **GitHub writes (X4).** `gh pr merge --admin`, and `gh api` writes (`-X POST|PUT|PATCH|DELETE`, or `-f`/`-F`/`--input`) to `branches/*/protection`, `rulesets`, `git/refs/heads/main|master`, or `contents/` with `branch=main|master`, wait for a person's yes.
- **Connectors (X6).** `create_refund`, `create_payment_link`, `batch_clear_values` and `clear_values` wait for a yes on any server, because connector server names can be opaque ids. `d1_database_query` waits for a yes when its SQL has `DROP`, `TRUNCATE`, `ALTER TABLE … DROP`, or a `DELETE` with no `WHERE`.
- **Tests.** New cases for every item above, and generic names in place of internal ones (F11).
- **Still open for 0.4.0:** the rest of F1–F4 (`eval`, `Invoke-Expression`, `Start-Process`, `Invoke-Command`, `wsl`, `git -c alias.*`, `--repo=`, `@`, redirect-glued refspecs, `wrangler -e` and `pages deploy --branch`, `npm run-script`, heredoc-fed interpreters, `find -delete`, env-var paths), the F6 false positives (heredoc bodies split per line), backtick substitution inside double quotes, and F7–F12.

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
