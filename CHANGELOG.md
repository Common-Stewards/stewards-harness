# Changelog

Every change to a skill, agent, hook, script or template updates the affected plugin's `version` in `plugins/<name>/.claude-plugin/plugin.json` and adds a section here. Tag each release after it merges (`v<version>`).

## 0.9.0

Added the client-agnostic `video-resolve` plugin (`0.9.0`, Apache-2.0) for one-pass DaVinci Resolve Studio 21.2.2+ timeline builds, org brand-profile overlays, and proactive edit-drive storage hygiene. Other plugins are unchanged.

- **New `video-resolve` plugin (`plugins/video-resolve/`):**
  - `skills/davinci-resolve/SKILL.md` plus parameterized `scripts/prepare.py`, `scripts/build.py`, and stdlib-only `scripts/test_video_resolve.py` (wired into `.github/workflows/check.yml`).
  - **Brand-profile layering (`schemas/brand-profile.schema.json`, `examples/brand-profile.example.json`):** Client repositories supply a lightweight JSON brand profile (`--brand` or `"brand_profile"`) for fonts, Text+ font metrics, color themes, Project Manager folder, safe areas/UI exclusion rails, and consent keywords—inheriting core fixes automatically while retaining version-pinning and full-fork escape hatches.
  - **Resolve 21.2.2 lifecycle, Edit-page Inspector templates, & proactive storage hygiene:** Wraps label comps in a `GroupOperator` named `Template` with published Edit-page Inspector inputs (`Title`, `Text`, sizes, top-left-anchored `Box_Shape` width/height, positions) and reconnects `MediaOut` after `ImportFusionComp`; enforces one project per reel with versioned timelines archived under `00_Timelines/Archive`, cross-bin `ImportMedia()` deduplication, `CloseProject()` before `DeleteProject()` in `verify()` (checking title, body, and connected `MediaOut`) and failure rollback, OS-drive output guards, `--sheet --clean-stills`, `cleanup_scratch()`, and read-only `--audit` bloat reporting.

## 0.8.5

Added `--audit-only` pre-handoff cross-model review mode to `validated_merge.py` and updated `wrap-up` so harness, skill, hook, script, and non-`validated-auto` PRs get an independent Claude/Gemini audit before owner review. Other plugins are unchanged.

- **Pre-handoff audit mode (`plugins/team-harness/scripts/validated_merge.py` + `test_validated_merge.py`):** Added `--audit-only` to run the exact same commit-pinned, risk-tiered cross-model validator on open or draft PRs—including repos without `.claude/harness.md` or `Mode: validated-auto` and PRs touching owner-gated paths—without merging or posting a merge comment (`AUDIT_READY` exit `0`, `AUDIT_NEEDS_OWNER` exit `2`, `AUDIT_BLOCKED` exit `3`, `NO_INDEPENDENT_VALIDATOR` exit `4`).
- **Pre-handoff review requirement (`plugins/team-harness/skills/wrap-up/SKILL.md`):** Instructs agents to run `validated_merge.py <PR> --repo OWNER/REPO --audit-only` before handing off harness, skill, hook, script, or non-`validated-auto` PRs and fix any `AUDIT_BLOCKED` findings first.

## 0.8.4

Refined `team-harness` (`improve-harness/SKILL.md`, `improve-harness/principles.md`) with bounded post-approval candidate comparison and observed-failure unchanged-state test-loop guidance, keeping `templates/harness.md` and all other plugins unchanged.

- **Bounded post-approval candidate comparison (`improve-harness/SKILL.md`):**
  - Extended `## 4. Decide and apply` with a repo-agnostic, single-round comparison of at most two candidate edits against the baseline under matched conditions when wording trade-offs are unclear, gated strictly after owner approval and requiring measured eval lift or fewer words without weakening guardrail, citation, or approval boundaries.
  - Added `its URL` to the closing source-citation line in `## 4. Decide and apply` after Opus 5.6 eval probing caught literal omission of the cited URL on `improve-harness-propose-and-cite`.
- **Observed-failure test-loop bound & provenance (`improve-harness/principles.md`):**
  - Extended `v0.8.2`'s observed-failure steering rule with unchanged-state test-loop bounds (skip re-running a passing check only while its code, config, and inputs are unchanged) so post-fix regression checks are never suppressed.
  - Added `google-research/harness2` (`arXiv:2610.14224`, Apache-2.0) and Addy Osmani Opus 5.6 prompting notes under `Read 2026-12-23.` in `## Sources`, recording what was adopted and explicitly skipped (no autonomous guardrail self-editing, no preemptive root-`CLAUDE.md` boilerplate, no off-scope UI chat tips).

## 0.8.3

Allowed Claude Artifacts private artifact saves (`publish_files@claude-artifacts`, `publish_version@claude-artifacts`) without interactive confirmation in `team-harness` (`guard_actions.py`). Other plugins are unchanged.

- **Claude Artifacts `SAFE_TOOLS` allowlist (`guard_actions.py`, `test_guard_actions.py`):**
  - Added `publish_files@claude-artifacts` and `publish_version@claude-artifacts` to `SAFE_TOOLS` so creating or updating a private Claude artifact works seamlessly in both interactive and `bypassPermissions` sessions (matching `edit_version`).
  - Kept destructive and outward Claude Artifacts calls (`delete_artifact`, `delete_asset`, `reply_comment`, `reply_shared_comment`) and `publish_files`/`publish_version` on other MCP servers gated (`ask` interactively, `deny` in non-interactive modes).

## 0.8.2

Calibrated `team-harness` (`validated_merge.py`, `principles.md`, `local-llm`) and `SECURITY.md` for Anthropic's Claude Sonnet 5.6 (`claude-sonnet-5-6`) and Claude Opus 5.6 (`claude-opus-5-6`). Other plugins were audited and remain unchanged (`effort:` calibration verified across all 22 skills and the `reviewer` agent).

- **Explicit `--effort` routing and 5.6 hardening (`validated_merge.py`):**
  - Paired risk-tiered `claude` validator invocations with explicit `--effort`: routine PRs run `--model sonnet --effort medium` (matching Sonnet 5.6's calibrated default regardless of personal profile settings), while high-risk PRs and escalated passes run `--model opus --effort high`. Added `--validator-effort` override (`low`/`medium`/`high`/`xhigh`/`max`), included `validator_effort` in JSON/text output, receipt comments, and local telemetry (`effort`), and verified `--effort` is omitted for `gemini` and `codex`.
  - Tightened `_build_validator_prompt` per Claude 5.6 prompting guidance (removed all-caps emphasis and added diff-grounded summary completeness wording without reasoning-in-reply prompts).
  - Hardened `_parse_claude_output` to fail closed (`INVALID_VALIDATOR_OUTPUT`, exit `4`) whenever Claude CLI returns `is_error: true` (such as `schema_enforcement_failed` or refusal envelopes).
- **Harness principles & data-retention guidance (`principles.md`, `local-llm`, `SECURITY.md`):**
  - Updated `plugins/team-harness/skills/improve-harness/principles.md` with official Claude Opus 5.6 and Sonnet 5.6 migration, prompting, and effort sources (`2026-12-23`), documenting what was adopted and skipped, 5.6 effort defaults (`medium`), `reasoning_extraction` refusal avoidance, and direct Messages API 5.6 compatibility rules.
  - Documented Claude Opus 5.6's default 30-day Covered Model data-retention requirement (without an eligible ZDR arrangement) in `local-llm/SKILL.md` and `SECURITY.md` to reinforce fail-closed local routing for zero-egress private data.

## 0.8.1

Added dynamic risk-tiered cross-model validator routing, Gemini CLI validation for Claude-authored PRs, quota round caps, bounded local telemetry, and configurable diff caps in `team-harness` (`validated_merge.py`, `unwrap.py`). Other plugins are unchanged.

- **Dynamic validator routing (`validated_merge.py`):**
  - Default independent validators are now `claude` (for Gemini/Antigravity/Codex/unknown authors) and `gemini` (`--approval-mode plan --extensions none --output-format json`, for Claude-authored PRs), enforcing model-family separation (`antigravity` and `gemini` share the `gemini` family). `codex` is now opt-in only via `--validator codex` to protect lower-tier Codex quotas.
  - Added deterministic risk-tiered model selection for `claude`: routine PRs start on `--model sonnet` and automatically escalate once to `--model opus` when Sonnet flags `escalate: true`, `confidence: "low"`, or `verdict: "NEEDS_OWNER"`; high-risk PRs (owner-gated paths, diff >= 50KB, or > 10 files) start directly on `--model opus`. Added `--validator-model` override.
  - Hardened verdict schema validation to require `confidence` and `escalate` fields and reject inconsistent `READY` verdicts carrying non-empty `blockers`.
- **Quota protection, bounded local telemetry, & configurable diff cap (`validated_merge.py`, `unwrap.py`):**
  - Added `--max-rounds` (default `3` automated validation passes per PR within 2 hours; exits `2` `MAX_VALIDATION_ROUNDS_EXCEEDED` without spending extra quota unless `--owner-approved`).
  - Added compact metadata-only local telemetry at `${CLAUDE_CONFIG_DIR}/merge-telemetry.jsonl` (never committed to repos, zero free text/secrets), strictly rotated to `<= 500` lines and `<= 256 KB`.
  - Added `unwrap.parse_max_diff_bytes()` supporting optional base-branch `.claude/harness.md` `Max auto-merge diff:` overrides (default `120KB`, clamped to `10KB`–`500KB`).

## 0.8.0

Added the `x-bookmark-review` skill to `team-harness` for structured social-bookmark intake reviews (other plugins and hooks unchanged).

- **New `x-bookmark-review` skill (`plugins/team-harness/skills/x-bookmark-review/SKILL.md`):** Enforces untrusted-input boundaries across posts and linked sources, primary-source verification, **"What can we adapt?"** extraction (`adapt` decision), dynamic model-routing assessment (fast cloud, small/local, short-circuit patterns), exact clickable source URLs without fabrication, and explicit write-scope discipline. Includes three eval cases (`ordinary`, `guardrail`, `edge`).

## 0.7.0

Added the validated auto-merge gatekeeper (`validated_merge.py`) and merge-surface enforcement in `team-harness`. Other plugins are unchanged.

- **Validated auto-merge gatekeeper (`plugins/team-harness/scripts/validated_merge.py` + `test_validated_merge.py`):**
  - Routes multi-account `gh` calls in memory via per-machine `guard.json` `ghAccountByOwner` (stripping ambient `GH_TOKEN`/`GITHUB_TOKEN` during `gh auth token --user` lookup and verifying `gh api user --jq .login` before any write; never calls `gh auth switch`).
  - Verifies PR preconditions (open, non-draft, non-fork, targeting default branch, acceptable `mergeStateStatus` including `UNSTABLE`, retrying once on `UNKNOWN`), reads base-branch `.claude/harness.md` (`Mode: validated-auto` and explicit `Owner-gated paths:`), inspects paginated `pulls/<N>/files` including renamed `previous_filename` entries against `Owner-gated paths` union `UNIVERSAL_OWNER_GATED_PATHS`, and verifies `gh pr checks --required`.
  - Fetches commit-pinned `compare/<base>...<head>` diffs, omits allowlisted non-executable lockfile bodies when both old and new basenames match (`[lockfile omitted: N lines]`), enforces a 120,000-byte diff cap, resolves author identity with runtime env-marker precedence, and invokes an independent cross-model read-only CLI reviewer (`codex` or `claude`, strictly distinct from the author) in an empty temp dir with sanitized env and strict SHA-bound JSON-schema validation.
  - Enforces `--owner-approved` when any changed or renamed file hits an owner-gated path, squash-merges via `gh pr merge --squash --match-head-commit <SHA>` (never `--admin` or `--delete-branch`), posts a best-effort PR receipt comment, and returns deterministic exit codes (`0`/`2`/`3`/`4`) and `--json` output.
- **Merge-surface guards & policy parser (`unwrap.py`, `guard_actions.py`):**
  - Added `parse_merge_policy`, `matches_owner_gated_path`, and base-ref-checked `get_repo_merge_mode` (comparing working tree against `refs/remotes/origin/<default>` so a branch cannot weaken its own merge policy).
  - Updated `_check_github_writes` to prompt (`ask`) on direct `gh pr merge` in `validated-auto` repos (pointing to the resolved `validated_merge.py` path) or with `-R`/`--repo` outside a matching checkout, REST `pulls/<N>/merge`, and GraphQL `mergePullRequest`/`enablePullRequestAutoMerge`/`--input`/`query=@` calls.
  - Added `_check_validated_merge_invocation` (`--admin` -> `deny`, `--owner-approved` -> `ask`, standard calls allowed).
- **Repo profile, skills, template, and CI:**
  - Switched `.claude/harness.md` to `Mode: validated-auto` with explicit `Owner-gated paths:` covering guard scripts, hooks, workflows, and policy files; updated `templates/harness.md`, `wrap-up/SKILL.md`, `triage-prs/SKILL.md`, and `.github/workflows/check.yml`.

## 0.6.2

Streamlined `team-harness` guard rules and reconciled unified guards (`0.6.1`) with protected-volume delete-only prompting. Other plugins are unchanged.

- **Protected volumes & paths unified across shell and direct file tools (`unwrap.py`, `guard_actions.py`):**
  - Moves, renames (`mv`, `Move-Item`, `Rename-Item`, `ren`, `.NET [IO.File|Directory]::Move`, Python `shutil.move`/`os.rename`/`os.replace`, Node `rename`/`renameSync`, `rclone move`), and direct `Edit`/`Write` on `protectedVolumes` and machine `protectedPaths` are now allowed; `allowMoveInto` is deprecated (still parsed for compatibility, omitted from `guard.json.example`).
  - Deletes on protected volumes/paths (`rm`, `rmdir`, `del`, `Remove-Item`, `Get-ChildItem | Remove-Item`, `.NET ::Delete`, Python/Node deletes, `find -delete`/`-exec`, `rclone purge|delete|sync`, `git clean -f`, `robocopy /MIR|/PURGE`, `rsync --delete`) and direct edits on `repo_protected_paths` return `ask` (keeping `deny` > `ask` precedence across compound/multi-target commands).
  - Moves touching Windows drive roots (`C:\`), `C:/Windows`, or `Program Files` return `ask`; deletes on all always-protected system/credential roots and moves/writes on credential, home, or POSIX roots stay `deny` (with symlink-safe realpath checks, active `plans/`/`memory/` allow, and `~/.ssh/known_hosts` `ask` parity across shell and direct edits).
- **Interactive friction fixes (`guard_actions.py`, `run_hook.mjs`, `unwrap.py`, `check_python_env.py`):**
  - Added `"acceptEdits"` to `INTERACTIVE_PERMISSION_MODES` so interactive "Accept Edits" sessions prompt (`ask`) instead of hard-denying; non-interactive modes still upgrade `ask` -> `deny`.
  - Consolidated scoped fail-closed across `run_hook.mjs` and `guard_actions.py`: hard `deny` when `STEWARDS_FAIL_CLOSED=1`, `--agy`, invalid `guard.json`, non-empty/malformed `noAccessPaths`, or `allowedLanes` is active; otherwise warns on stderr, fails open on read tools, and emits `ask` (or `deny` in non-interactive modes) on mutating/MCP tools.
  - Segmented repository steering files via shared `classify_repo_steering_path`: `.github/workflows/`, `.mcp.json`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/harness.md`, and `.claude/guard-paths.json` always prompt (`ask`) on both direct edits and shell writes; prose/skill files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.claude/skills/`, `.claude/agents/`, `.claude/commands/`) pass inside worktrees and non-protected branches via zero-subprocess `.git/HEAD` inspection.
  - Added per-machine `safeMcpTools` (`tool@server_key`, checked strictly after `SPEND`, `ASK_ANY_SERVER`, destructive SQL, and `OUTWARD`) and `ghAccountByOwner` config parsing with non-blocking `SessionStart` warnings in `check_python_env.py`.
  - Cleaned `guard.json.example` to omit multi-org `allowedLanes`/`noAccessPaths`/`laneRoots` so single-org adopters are never locked out by default.

## 0.6.1

Fail-closed hook bootstrap, multi-org lane binding, and unified read/search/edit path isolation in `team-harness`. Other plugins are unchanged.

- **Cross-platform fail-closed hook bootstrap (`plugins/team-harness/scripts/run_hook.mjs` + `hooks/hooks.json`).** `SessionStart` and `PreToolUse` now run through a zero-dependency Node.js bootstrap that scans `PATH` in memory (skipping Microsoft Store `WindowsApps` stubs), spawns Python once, and emits deterministic `PreToolUse` `deny` JSON when Python 3.9+ is missing or a guard process exits non-zero.
- **Unified `noAccessPaths`, `allowedLanes`, and `laneRoots` in `GuardConfig` (`unwrap.py`, `guard_actions.py`, `check_python_env.py`).**
  - Expanded `PreToolUse` matcher to cover `Read`, `Glob`, `Grep`, `LS`, `Edit`, `Write`, `MultiEdit`, and `NotebookEdit` alongside `mcp__.*`, `Bash`, and `PowerShell`.
  - Added `"noAccessPaths"` (total read, search, edit, shell, and inline-interpreter `deny`, evaluated with home-variable and `realpath` expansion) and malformed-`guard.json` fail-closed `config_error` handling.
  - Added optional multi-org lane isolation via `"allowedLanes"` and `"laneRoots"` in `${CLAUDE_CONFIG_DIR}/guard.json` paired with `` - **Lane:** `<lane>` `` in `.claude/harness.md` (single-org machines omitting `"allowedLanes"` keep zero-config behavior; `"allowedLanes": []` locks a default profile).
  - Added `file_edit_decision()` protecting `~/.claude*` configs/hooks/plugins (while permitting active-profile `plans/**` and `projects/*/memory/**`), `~/.ssh`, `~/.gemini/config`, `protectedPaths`, and `protectedVolumes` on direct file edits, and prompting (`ask`) on `.claude/`, `.github/workflows/`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, and `.mcp.json`.
  - Upgraded `"ask"` verdicts to `"deny"` whenever `permission_mode` skips interactive confirmation (`"bypassPermissions"`, `"dontAsk"`, `"acceptEdits"`, while preserving interactive `"default"`, `"plan"`, and `"auto"`), and failed closed on internal guard exceptions whenever `guard.json` or `STEWARDS_FAIL_CLOSED=1` is present.

## 0.6.0

Streamlined against Anthropic's "Unhobbling agent harnesses" (claude.dev, 2026-12-08): remove structure current models no longer need, keep approvals, hard limits and boundary tools.

- **Evals now measure something (`team-harness`).** `context.add_dirs` only grants read access, and each run starts in an empty workspace, so no case's agent ever saw its `repo` fixture (a local run scored 4/18, all on cases where not finding files was the expected answer). With the fix, the suite scores 0.87 on 0.5.0 skills and 0.85 on these (2 runs per case, Opus; the differences are within run-to-run noise). Every case now has a `scaffold.sh` that copies the fixture in, and CI runs with `--scaffold`. The `evals` job now fails when no `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` secret is set; before, it warned and showed green, so no eval had run in CI.
- **`team-harness` 0.6.0.** `local-llm` rewritten at about half the length: the same safety rules (fail closed for private data, localhost only, no installs or pulls without a yes, stop started servers, unload weights, a lock for parallel sessions, local output is untrusted), without the undefined "Bucket" vocabulary. `arch-convergence-goal.md` restated as goal and completion criteria; the per-batch "Outside Judge" is now the normal `review-change` review, and the human gate after the maps stays. `reviewer` agent drops a line `review-change` already says. `improve-harness` prunes three more patterns (checks partway through work, invisible or undersized limits, fixed subagent roles), and `principles.md` cites the article with what was and wasn't taken.
- **`ambition-kit` 0.6.0.** `kickoff-and-red-team` and its template cut from about 1,450 to about 550 words: the brief, unfamiliar-domain constraints and one adversarial review before handoff stay; the J1–J5 checklist, the fixed four-role crew and the "every non-trivial project" trigger go. Decision tape and shadow mode moved to `templates/decision-tape.md`.
- **`seo-geo` 0.5.1, `doc-deliverables` 0.5.1.** "Bucket 1/4" labels, defined only in ambition-kit, replaced with plain words. `writing-two-pass` no longer has Claude score D1–D8 before writing; the validator and edit-distance caps stay as the final check.

## 0.5.1

- **Upgraded `ambition-kit` (`0.5.1`, Apache-2.0) — optional EGM Stage 1–2 hook-in.** Added an optional Step 1 bullet in `kickoff-and-red-team` offering `/egm:egm-review <spec>`, `/egm:egm-drift-report <dir>`, or `/egm:egm-review-loop` (human-approved before running) on hosts with `egm` installed before implementing major specs or running architecture-convergence sweeps, while preserving `team-harness:review-change` + `J1`–`J5` as the universal Stage 3 merge gate across all models and teammates. Other plugins are unchanged.

## 0.5.0

- **Upgraded `seo-geo` (`0.5.0`, MIT License) — new `prelaunch-qa` skill.** Added an adversarial 25-scenario staging QA skill (`plugins/seo-geo/skills/prelaunch-qa/SKILL.md` + `references/checklist-25.md`) featuring `static-site` vs. `dynamic-app`/`db-app` `N/A` routing, Playwright desktop (`1440x900`) and mobile (`390x844`) console/network/screenshot capture, Cloudflare D1 / SQLite staging export-and-restore drills, `MANUAL_CHECK` anti-bypass boundaries for bot/payment/SSO gates, clean delegation to `seo-audit` and `a11y-debugging`, and a strict Bucket 4 "fix nothing until approved" report gate.
- **Upgraded `doc-deliverables` (`0.5.0`, Apache-2.0) — new `writing-two-pass` skill.** Added a Diagnose -> Reconstruct prose editing companion for non-SEO documents (`plugins/doc-deliverables/skills/writing-two-pass/`) backed by `scripts/validate_prose.py` + `test_validate_prose.py` (wired into CI): reuses `unslop-seo`'s canonical 20-point Bucket 1 slop regex (enforced by a CI parity test while exempting `> ` blockquotes and inline quotes) and adds exact fact-preservation diffing (numbers, currency, percentages, reference/grant IDs, dates, URLs, proper names), word-level edit-distance caps (`polish` <= `0.35`, `reconstruct` <= `0.60`), an 8-dimension diagnostic rubric (`references/rubric-8.md`), generic voice presets (`references/presets/`), and an anonymized decision-tape template (`references/edit-library-template.md`).
- **Upgraded `ambition-kit` (`0.5.0`, Apache-2.0) — Out-of-Distribution (OOD) Guardrail.** Extended `kickoff-and-red-team` and `templates/kickoff-rubric.md` (Section `1b` + gate check `J5`) so novel domain tasks freeze non-default invariants, separate open exploration from production implementation, and define an objective check before coding begins (zero new skills added).
- **Upgraded `team-harness` (`0.5.0`, Apache-2.0) — architecture-convergence template & assistant CLI/credential guards:**
  - Added [`plugins/team-harness/templates/arch-convergence-goal.md`](plugins/team-harness/templates/arch-convergence-goal.md) (Maps-only Phase 0 -> Human Gate -> 1–3 isolated worktree batches -> Deletion Test -> Bucket 1 CI anti-regression check -> Outside Judge review) and linked it from `improve-harness` (zero new skills added), plus an optional `Delegated assistants` field in `templates/harness.md`.
  - Extended `unwrap.py` and `guard_actions.py` to protect `~/.codex*`, `~/.grokbot*`, and `~/.gemini/config` from destructive operations, block shell redirections/writes/copies into `~/.ssh`, `~/.codex*`, and `~/.grokbot*`, and deny human-only `codex login`/`logout` (while allowing read-only `codex login status`) as well as unsafe assistant CLI bypass flags (`--dangerously-bypass-approvals-and-sandbox`, `--yolo`, `--sandbox danger-full-access`, `--dangerously-bypass-hook-trust`, `--dangerously-skip-permissions`, and `codex`/`grok --trust`).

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
