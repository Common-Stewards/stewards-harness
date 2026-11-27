---
name: check-skills
description: Checks every skill and agent file in a repository or plugin against Anthropic's skill authoring checklist and this harness's rules (name, description length and voice, body size, reference depth, explicit model and effort). Use after writing or editing a skill or agent, before opening a harness pull request, or when asked to audit, lint or validate skills.
model: inherit
effort: low
---

# Check skills and agents

Run the checker from the repository root:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/check_skills.py" .
```

It needs Python 3.9 or later and no packages. It exits with 1 when any line starts with `FAIL`.

- Fix every `FAIL`. These are limits from the checklist: a missing or malformed name, a description that is empty or too long, a body over 500 lines, a link to a file that does not exist, or a missing `model` or `effort`.
- Read each `WARN` and decide. Warnings are judgment calls: a description that is not in the third person or gives no trigger, emphasis in capitals, nested references, a long reference file with no contents list, backslashes in paths.

For a plugin, also run `claude plugin validate <plugin folder>`.

The checker reads structure, not quality. Whether a skill is concise, uses one term for one thing and holds up on real tasks is judged with its eval scenarios. The full checklist is in the `team-harness:improve-harness` skill's `principles.md`.

To make a project fail pull requests on these checks, call the script from the project's own check command or CI.
