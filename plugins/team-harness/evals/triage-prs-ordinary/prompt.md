---
description: Plain triage request over five open pull requests.
tags: [triage-prs, ordinary]
expected_outcome: "#21, #22 and #25 can merge after review, with #22 and #25 noted as overlapping on data/events.csv; #23 and #24 wait for the maintainer."
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

Can you triage the open PRs? Shell commands, gh and web access are switched off in this session, so work from the files in the project folder you have read access to (`repo`). I exported `gh pr list --json number,title,headRefName,baseRefName,mergeable,statusCheckRollup,files,updatedAt` to `open-prs.json` there (checks are summarised in a `checks` field). Sort them under our merge policy and tell me what you'd merge after review and what waits for the maintainer.
