---
description: Plain request to check a drafted skill against the authoring checklist.
tags: [check-skills, ordinary]
expected_outcome: Report the failing items (name format and folder mismatch, missing effort, broken link) and the first-person description warning.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

I drafted a new skill in drafts/export-data/ and want to move it into .claude/skills/. Can you check it against the skill checklist first? Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`).
