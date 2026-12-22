---
name: triage-prs
description: Works through a backlog of open pull requests in a repository that uses the team harness. Sorts each one, gets a fresh-eyes review, merges what the project's merge policy allows, resolves simple conflicts, and lists the rest for the owner. Use when asked to triage, clear, unjam or merge open PRs, or when a lead chat finds more than a few waiting.
model: inherit
effort: medium
---

# Triage open pull requests

Read the merge policy in `.claude/harness.md` first. It decides what may merge without the owner. If the policy is missing or still holds the template's placeholders, merge nothing: review, sort and report. Apply it as written: a change that mixes an allowed kind with a kind that waits for the owner waits for the owner.

1. **List.** For every open pull request, collect its files, base branch, mergeable state and check results in one pass (`gh pr list --json ...`). Note which files are touched by more than one pull request, and which pull requests are stacked on another's branch.
2. **Sort by what each touches.** Use the files, not the title: steering files, executable code, generated files, content.
3. **Review.**
   - When `.claude/harness.md` sets `Mode: validated-auto`, skip a redundant `team-harness:reviewer` pass for PRs you are about to validate and merge through `validated_merge.py` (which invokes an independent cross-model reviewer per PR).
   - Otherwise, send every pull request that could merge under the policy to the `team-harness:reviewer` agent. Batch five to eight related ones per agent and run the batches in parallel. Tell each batch which overlaps to look at.
4. **Merge** one pull request at a time and keep the branches:
   - Under `Mode: validated-auto`, run `python <team-harness-root>/scripts/validated_merge.py <PR> --repo OWNER/REPO` with a 300s shell timeout for each PR with green required checks:
     - Exit `0`: record the merged SHA and validator receipt.
     - Exit `2`: list the PR as waiting for owner approval with the validator summary and matched owner-gated paths; re-run with `--owner-approved` only after explicit owner approval in chat.
     - Exit `3`: fix blockers or failing required checks, push, and re-run.
     - Exit `4`: no independent validator was available; report and wait for owner approval.
   - Under other policies, merge each pull request that passed its checks, got a Ready verdict, and falls in the policy's allowed group.
5. **Conflicts caused by earlier merges.** Bring the branch up to date in its own worktree, never in a shared working folder:
   - generated files: take either side, then run the regenerate command
   - rows appended to the same table or list: keep every row
   - code or prose changed on both sides: combine them only if you can test the result, and say in the commit what you kept from each side. Otherwise leave it for the owner.
   Re-run the check, push to the pull request's branch, then merge.
6. **Small blockers.** If a reviewer's blocker is a mechanical fix (line endings, a wrong figure you can verify from the data), fix it on the branch and say so in the report, because that fix did not get a second review.
7. **Verify the default branch** after the last merge with the check and test commands.

## Report

Give counts first, then a table with one row per group: merged, waiting for the owner by policy, needs the owner's judgment (with the question), needs a fix, superseded (with what replaced it). Recommend what to close, and close or delete only what the policy allows or the owner approves.

No approval is needed to read, review, create worktrees, push fix commits to a pull request's branch, or retry a failed command.
