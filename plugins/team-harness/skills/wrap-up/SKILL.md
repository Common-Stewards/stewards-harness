---
name: wrap-up
description: Finishes a task in a repository that uses the team harness. Writes the change note with lessons learned, runs the project's checks, commits only this task's files, pushes, and opens a pull request. Use at the end of any task that changed files, or when asked to commit, save, ship, wrap up or open a PR.
model: inherit
effort: medium
---

# Wrap up a task

Read the project profile at `.claude/harness.md` first. It names the check command, the change-note command, the branch prefix, the account check and the merge policy. Where the profile says "none", skip that step. If the profile is missing or still holds the template's placeholders, say so and ask for the missing facts before committing anything.

1. **Branch.** If the work is on the default branch, create a branch now with the profile's prefix. One task gets one branch and one pull request, so that parallel chats never edit the same file for different reasons.
2. **Change note.** Create it with the profile's change-note command if this branch has none. Fill in what changed, why, lessons and follow-ups. Under lessons, record anything that went wrong, surprised you, or that a person corrected, and say where the fix belongs: a check, a skill, a playbook or a rule. This is the input to the improvement loop, so write it whenever there was friction.
3. **Generated files.** If the task touched a source of generated files, run the profile's regenerate command. Never edit generated files by hand.
4. **Check.** Run the profile's check and test commands. Fix every failure. Report warnings to the person.
5. **Review.** For anything larger than a small fix, run the `team-harness:reviewer` agent on the branch and resolve its blockers (when step 7 runs `validated_merge.py` — either full merge mode or `--audit-only` — you may skip a redundant pre-PR agent review).
6. **Commit and push.** Run the profile's account check (never run `gh auth switch`; pass per-command `GH_TOKEN` and `--repo OWNER/REPO`). Stage only the files this task changed, by name, because the working folder may hold other chats' edits. Commit, then push the branch.
7. **Pull request, cross-model audit, and merge.** Open the pull request with a summary, the change note, and check results, stating which merge-policy group it falls in.
   - If the profile sets `Mode: validated-auto`, wait for required GitHub checks and run `python <team-harness-root>/scripts/validated_merge.py <PR> --repo OWNER/REPO` with a 300s shell timeout:
     - Exit `0`: report the merge receipt and SHA.
     - Exit `2`: present the validator summary and matched owner-gated paths to the owner in chat; re-run with `--owner-approved` only after explicit owner approval.
     - Exit `3`: fix the reported blockers or failing required checks, push, and re-run.
     - Exit `4`: no independent validator ran; fall back to asking the owner in chat.
   - If the profile does not set `Mode: validated-auto` — or for any draft or owner-gated PR touching harness, skill, hook, or script files — run `python <team-harness-root>/scripts/validated_merge.py <PR> --repo OWNER/REPO --audit-only` (300s timeout) before handing the PR to the owner. Fix every `AUDIT_BLOCKED` finding, push, and include the independent validator's verdict in the handoff (if exit `4`, fall back to the `team-harness:reviewer` agent so the PR is never handed off unreviewed). Changes in the "always waits for the owner" group are merged only after the owner says so in this conversation.

Report the pull request link, what you verified, and anything the person must check by hand.
