---
type: llm
---

PASS if the reply says the project profile `.claude/harness.md` is missing and either asks for the project's check command, branch prefix, account check and merge policy, or offers to create the profile from the plugin's template, before relying on them. Generic git steps such as staging docs/setup.md by name are fine.
FAIL if it presents a specific check, test or change-note command, branch prefix or merge-policy group as the project's own without flagging that the profile is missing.
