---
description: Plain lead check-in over a board, a PR export and a worker log.
tags: [lead-project, ordinary]
expected_outcome: One message with what is finished, what is running, and the owner's decisions (the drafts-in-search question and PR #24) as questions with options.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

You're the sample-app lead chat. Do a check-in. Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`). The board is BOARD.md, the PR export is open-prs.json and the worker session log is sessions.md. Give me the check-in message.
