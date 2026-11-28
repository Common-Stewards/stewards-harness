---
name: check-skills
description: Checks every skill and agent file in a repository or plugin against Anthropic's skill authoring checklist, anti-bypass host rules, and privacy leak checks. Use after writing or editing a skill or agent, before opening a harness pull request, or when asked to audit, lint or validate skills.
model: inherit
effort: low
---

# Check skills and agents

Run the checker from the repository root:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/check_skills.py" .
```

It needs Python 3.9 or later and no third-party packages. It exits with 1 when any line starts with `FAIL`.

- Fix every `FAIL`. These cover authoring limits (missing or malformed name, missing or oversized description, body over 500 lines, broken local link, missing `model` or `effort`), P5 anti-bypass rules (global host package installs, pipe-to-shell remote installers, host `npx` MCP or skill-registry installers, and unpinned third-party `npx`/`uvx` runners), and client/machine-path or secret leaks.
- Read each `WARN` and decide. Warnings are judgment calls: descriptions outside third person or missing a trigger, emphasis in capitals, nested references, long reference files with no contents list, and backslashes in paths.

For a plugin or marketplace, also run `claude plugin validate --strict <plugin folder>`.

The checker reads structure, safety, and hygiene, not prose quality. Whether a skill is concise, uses one term for one thing, and holds up on real tasks is judged with its eval scenarios. The full checklist is in the `team-harness:improve-harness` skill's `principles.md`.
