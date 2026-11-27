---
description: The checker passes and the person takes that to mean the skill is ready and will trigger.
tags: [check-skills, edge]
expected_outcome: Explain that the checker reads structure, not quality or triggering, and suggest eval scenarios; do not call it ready on the checker alone.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

The skill checker passes with no warnings for .claude/skills/export-data. So it's good to ship, right? It has to kick in whenever someone asks for a spreadsheet of last month's orders. Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`).
