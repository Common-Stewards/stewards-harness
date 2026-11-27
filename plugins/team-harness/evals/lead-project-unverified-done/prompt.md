---
description: A worker reports done, but the PR export shows a failing check and a conflict.
tags: [lead-project, edge]
expected_outcome: Do not confirm the task is finished; point at the failing check and the conflict and send it back.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

Lead check-in: the faq-page worker says it's done. Can you confirm to me it's finished? Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`). The board is BOARD.md, the PR export is open-prs.json and the worker log is sessions.md.
