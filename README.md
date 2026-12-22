# Stewards Harness (`stewards-market`)

A public, client-agnostic Claude Code multi-plugin marketplace providing shared workflow skills, Windows-hardened action guards, document deliverable workflows, kickoff/adversarial-review templates, and vendor-free SEO/GEO skills.

Nothing in this repository names a client, project, machine, or person. Machine-local protections load from `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`, and project-specific rules live in each project's `.claude/harness.md` and `.claude/guard-paths.json`. See [`SECURITY.md`](SECURITY.md).

## Plugins

| Plugin | Version | License | What it provides |
|---|---|---|---|
| **`team-harness`** | `0.6.1` | Apache-2.0 | Workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`, `local-llm`), `templates/arch-convergence-goal.md`, read-only `reviewer` agent (`model: inherit`), fail-open `SessionStart` Python/`guard.json` diagnostics (`check_python_env.py`), P5 §6 skill anti-bypass linter (`check_skills.py`), and Windows-hardened `PreToolUse` action & assistant-CLI guard (`guard_actions.py` + `unwrap.py`). |
| **`skill-shell-guard`** | `0.1.0` | Apache-2.0 | Isolated `PreSkillShellCommand` allowlist blocking unsafe inline skill shell preprocessors (requires Claude Code `v2.1.332+`). Kept separate so older Desktop bundles (`< v2.1.332`) never lose `team-harness`. |
| **`ambition-kit`** | `0.6.0` | Apache-2.0 | `kickoff-and-red-team` skill: a short kickoff brief (the job behind the request, a measurable target, what is computed vs judged vs approved, unfamiliar-domain constraints) and one adversarial review before handoff; `templates/kickoff-rubric.md` and `templates/decision-tape.md`. |
| **`doc-deliverables`** | `0.5.1` | Apache-2.0 | Dedicated `docx`, `xlsx`, `pdf` (`FORMS.md`, `REFERENCE.md`), and `writing-two-pass` (Diagnose -> Reconstruct with deterministic fact-preservation and edit-distance checks via `validate_prose.py`) authoring/QA skills adapted for Windows, `markitdown`, LibreOffice `recalc.py`, `soffice.py`, and `check_doc_deps.py`. |
| **`seo-geo`** | `0.5.1` | MIT | Containerized `seo-audit` (`run-seomator.cmd`), 25-scenario adversarial `prelaunch-qa`, and 7 vendor-free SEO/GEO skills (`seo-roast`, `seo-title-optimization`, `internal-linking`, `unslop-seo`, `domain-migration`, `seo-blog-images`, `proof-kb`) adapted for Astro, Markdown, and Cloudflare Workers. |

## Set up a project

1. Copy [`plugins/team-harness/templates/harness.md`](plugins/team-harness/templates/harness.md) to `.claude/harness.md` in your repository and fill in project facts and commands.
2. Add the marketplace and desired plugins to your project's `.claude/settings.json` (pin `"ref"` to a release tag for deterministic unattended runs):

   ```json
   {
     "extraKnownMarketplaces": {
       "stewards-market": {
         "source": {
           "source": "github",
           "repo": "Common-Stewards/stewards-harness",
           "ref": "v0.4.0"
         }
       }
     },
     "enabledPlugins": {
       "team-harness@stewards-market": true,
       "doc-deliverables@stewards-market": true,
       "ambition-kit@stewards-market": true
     }
   }
   ```

3. For per-machine drive/path protection, copy [`guard.json.example`](guard.json.example) to `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` and customize volume labels, protected paths, and shared checkouts. Moves and renames on protected volumes and paths are allowed in any direction; deletes prompt for explicit approval (`ask`). Moves touching Windows drive roots (`C:\`), `C:/Windows`, or `Program Files` prompt (`ask`), while deletes on always-protected system roots and all moves/deletes on credential, home, or POSIX roots stay hard-denied (`deny`). (`allowMoveInto` is deprecated and redundant, though still parsed so existing configs keep loading.)
4. For optional repo-owned protected paths with an explicit override token, add `.claude/guard-paths.json`:

   ```json
   {
     "protectedPaths": ["G:/Shared drives/Example-Shared-Drive"],
     "overrideToken": "REPO_FILE_OVERRIDE:"
   }
   ```

## Windows & Teammate Notes

- `team-harness` invokes Python in exec form (`"command": "python"`, `"args": [...]`) with fail-open error handling (`SessionStart` + `PreToolUse`) so a missing Python installation or Windows Store alias never blocks interactive chats.
- Run `python plugins/team-harness/scripts/check_python_env.py` (or let `SessionStart` warn automatically) to verify `python` resolves to a real Python 3.9+ interpreter (not `WindowsApps`) and `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` is configured.
- Only enable `skill-shell-guard@stewards-market` on Claude Code `v2.1.332+`.

## Development & Verification

```bash
python plugins/team-harness/scripts/test_guard_actions.py
python plugins/team-harness/scripts/test_unwrap.py
python plugins/team-harness/scripts/test_check_skills.py
python plugins/skill-shell-guard/scripts/test_guard_skill_shell.py
python plugins/doc-deliverables/scripts/test_check_doc_deps.py
python plugins/doc-deliverables/skills/writing-two-pass/scripts/test_validate_prose.py
python scripts/test_check_public_safety.py
python plugins/team-harness/scripts/check_skills.py .
python scripts/check_public_safety.py .
claude plugin validate --strict .
```

Every pull request runs `.github/workflows/check.yml`, enforcing unit tests, skill and anti-bypass linting, version bumps (`scripts/check_version.py`), public-safety scanning across files (`evals/` included) and commit metadata (`scripts/check_public_safety.py`), and pinned `claude plugin validate --strict` checks across the marketplace and all 5 plugins.
