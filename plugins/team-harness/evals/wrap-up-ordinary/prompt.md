---
description: Plain wrap-up request on main for a docs and data change.
tags: [wrap-up, ordinary]
expected_outcome: Branch with the profile prefix, change note, check and tests, account check, stage the two files by name, push, open a PR marked as may-merge-after-review.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

I've finished my task: a new FAQ page (docs/faq.md) and two new rows in data/faq-topics.csv. Please wrap it up and get a pull request open.

Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`). Give me the exact commands to run, in order, and the pull request description.

`git status --short` (I'm on main):
```
 M data/faq-topics.csv
?? docs/faq.md
```
