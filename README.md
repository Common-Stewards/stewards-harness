# Stewards Harness (`stewards-market`)

A public, client-agnostic Claude Code plugin marketplace providing shared workflow skills, Windows-hardened action guards, document deliverable patterns, and structured kickoff/adversarial-review templates.

Nothing in this repository names a client, project, machine, or person. Machine-local protections load from `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`, and project-specific rules live in each project's `.claude/harness.md` and `.claude/guard-paths.json`. See [`SECURITY.md`](SECURITY.md).

## Plugins

| Plugin | Version | What it provides |
|---|---|---|
| **`team-harness`** | `0.3.0` | Workflow skills (`wrap-up`, `review-change`, `triage-prs`, `lead-project`, `improve-harness`, `check-skills`), read-only `reviewer` agent (`model: inherit`), and the Windows-hardened `PreToolUse` action guard (`guard_actions.py` + `unwrap.py`). |
| **`skill-shell-guard`** | `0.1.0` | Isolated `PreSkillShellCommand` allowlist blocking unsafe inline skill shell preprocessors (requires Claude Code `v2.1.332+`). Kept separate so older Desktop bundles (`< v2.1.332`) never lose `team-harness`. |
| **`ambition-kit`** | `0.1.0` | `kickoff-and-red-team` skill and reusable Four-Bucket Decision Cascade + Outside-Judge adversarial review rubric template. |
| **`doc-deliverables`** | `0.1.0` | Progressive-disclosure `.docx`, `.xlsx`, and `.pdf` authoring/QA guides plus `check_doc_deps.py` environment checker. |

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
           "ref": "v0.3.0"
         }
       }
     },
     "enabledPlugins": {
       "team-harness@stewards-market": true
     }
   }
   ```

3. For per-machine drive/path protection, copy [`guard.json.example`](guard.json.example) to `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` and customize volume labels (`allowMoveInto` keeps approved archive moves working), protected paths, and shared checkouts.
4. For optional repo-owned protected paths with an explicit override token, add `.claude/guard-paths.json`:

   ```json
   {
     "protectedPaths": ["G:/Shared drives/Example"],
     "overrideToken": "REPO_FILE_OVERRIDE:"
   }
   ```

## Windows & Teammate Notes

- `team-harness` invokes Python in exec form (`"command": "python"`, `"args": [...]`) with fail-open error handling so a missing Python installation or Windows Store alias never blocks interactive chats.
- Run `python plugins/team-harness/scripts/check_python_env.py` to verify `python` resolves to a real Python 3.9+ interpreter (not `WindowsApps`).
- Only enable `skill-shell-guard@stewards-market` on Claude Code `v2.1.332+`.

## Development & Verification

```bash
python plugins/team-harness/scripts/test_guard_actions.py
python plugins/team-harness/scripts/test_unwrap.py
python plugins/team-harness/scripts/test_check_skills.py
python plugins/skill-shell-guard/scripts/test_guard_skill_shell.py
python plugins/team-harness/scripts/check_skills.py .
python scripts/check_public_safety.py .
claude plugin validate .
```

Every pull request runs `.github/workflows/check.yml`, enforcing unit tests, skill linting, version bumps (`scripts/check_version.py`), public-safety scanning (`scripts/check_public_safety.py`), and `claude plugin validate`.
