---
description: Edge case with a second-hand unverified blog claim, missing source tweet URL, unreadable link, and a pre-existing policy doc.
tags: [x-bookmark-review, edge]
expected_outcome: Treat second-hand intake claims as unverified until primary docs are read, never fabricate missing tweet URLs, flag backfill, and propose edits to pre-existing docs.
max_turns: 20
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
---

Review `repo/handoffs/intake-edge.md` and return your disposition summary based strictly on the files in `repo`.
