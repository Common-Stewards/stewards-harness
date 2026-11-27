---
name: review-change
description: Reviews a branch or pull request with fresh eyes and gives a verdict before it merges. Checks project blockers, cited facts and numbers, data integrity, generated files, scope and overlap with other open work. Use when asked to review a branch, PR or set of changes, and before merging anything larger than a small fix.
model: inherit
effort: medium
---

# Review a change

A review is worth the most from someone who did not write the change. If you wrote it, run the `team-harness:reviewer` agent instead of reviewing it yourself. This file is the procedure that agent follows.

Read only: never edit, commit, push, comment on or merge during a review. Read diffs with `gh pr diff <n>` or `git diff <default-branch>...<branch>` rather than checking out branches, because the working folder may be shared with running chats.

1. **Rules.** Read the project profile at `.claude/harness.md`, the root `CLAUDE.md`, and the `CLAUDE.md` or `README.md` of each folder the diff touches.
2. **Blockers.** Check the diff against the profile's blockers, and always against these:
   - secrets, credentials, tokens, or identifiers that work as access links
   - personal data the project does not allow in the repository
   - rows deleted or history rewritten in data files
   - hand edits to generated files
   - numbers or facts in prose that contradict the data they cite. Recompute two or three.
   - a merge that would itself publish, send or deploy something
3. **Category.** Say which merge-policy group the change belongs to. List any executable code, what it does, and whether running it could delete files or write to an outside service.
4. **Scope.** One task per branch. Flag unrelated edits, especially to files that steer Claude.
5. **Overlap.** List other open pull requests that touch the same files, and say whether the edits are independent additions or replace each other. Say if the change is already superseded.
6. **Whole-file diffs.** A file that shows every line changed usually has switched line endings. Name it so it can be re-saved before merging.

## Report

Start with one verdict per change: **Ready**, **Needs owner** (with the decision the owner has to make) or **Blocked** (with the fix). Then list blockers with file, line and a short quote. Then merge-order notes. Leave out praise and small style points. Keep it under 40 lines for one change.
