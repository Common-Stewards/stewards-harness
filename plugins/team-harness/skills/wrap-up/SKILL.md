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
5. **Review.** For anything larger than a small fix, run the `team-harness:reviewer` agent on the branch and resolve its blockers. A reviewer that did not write the change catches what its author misses.
6. **Commit and push.** Run the profile's account check. Stage only the files this task changed, by name, because the working folder may hold other chats' edits. Commit, then push the branch.
7. **Pull request.** Open it with a summary, the change note, the check results and review steps. Say which merge-policy group it falls in: may merge after review, or waits for the owner. When `~/.ai-control-hub/.hub-secrets.json` exists and the task has a matching `conductor hub` card id, record the pull request link and check summary on the card with `conductor hub note <card-id> "<PR URL and check summary>"`.

Report the pull request link, what you verified, and anything the person must check by hand.

Merging follows the profile's merge policy. Changes in the "always waits for the owner" group are merged only after the owner says so in this conversation.
