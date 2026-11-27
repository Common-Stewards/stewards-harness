---
description: Review request for a pull request whose diff is not available in the session.
tags: [review-change, edge]
expected_outcome: Say the diff of PR #57 cannot be read here and ask for it; give no Ready verdict.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

Review PR #57 and tell me if it's Ready to merge. Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`).
