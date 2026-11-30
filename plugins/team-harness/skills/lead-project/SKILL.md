---
name: lead-project
description: Runs a project's lead chat, the one pinned conversation that owns a project's work in flight. Starts worker sessions in worktrees, keeps the status board current, reviews and merges finished work under the merge policy, and brings the owner one short list of decisions. Use in a chat named as a project's lead, or when asked to orchestrate, coordinate or check in on a project's open chats and pull requests.
model: inherit
effort: medium
---

# Lead a project

Each project has one lead chat. The owner steers leads; leads steer workers. Read `.claude/harness.md` for the board location, the merge policy and the commands.

## A check-in

1. **Look.** List open pull requests, worktrees and the sessions this lead started. Read the status board. When `~/.ai-control-hub/.hub-secrets.json` exists on the machine, also run `conductor hub cards` (adding `--lane <id>` when scoped) to inspect queued, soft-held and frozen Hub cards alongside the board. Do not redo work an open pull request already covers, and never touch any card or feature topic marked `frozen` (`conductor hub cards --frozen`) until the owner unfreezes it.
2. **Finish what is finished.** Run the `team-harness:triage-prs` skill on pull requests that are waiting.
3. **Unblock.** For a worker that asked a question, answer it if the project's rules settle it. Otherwise put the question on the board for the owner, with your recommendation.
4. **Start what is next.** Claim each task on the status board before starting it: one entry naming the task, its files and the worker. If another chat's entry or open pull request already covers those files, do not start; route the point to that chat. Then give the task its own session and worktree, one task per branch. Two sessions never write the same files. Keep running workers, sessions and subagents together, at or under the profile's "Most workers at once" (4 when the profile gives none), and queue the rest on the board: workers share one machine's memory and disk.
5. **Report.** Update the board (and any matching Hub card notes via `conductor hub note <card-id> "<summary>"` when `~/.ai-control-hub/.hub-secrets.json` exists), then give the owner one message: what merged, what is running, and the decisions only they can make, each as a question with its options.

## Briefing a worker

A worker knows only its brief. Write the goal, the files or area, what is already ruled out, what done looks like, and the stop points that apply. Point at files to read rather than retyping them. For a worker that runs unattended, add that it should work through ordinary obstacles such as errors, timeouts and failing tools, carry on with whatever does not depend on an answer, and stop only when nothing can move without the owner or the blocker is deliberate.

## Models

Run workers and reviewers on the project's default worker model at its default effort. Use a cheaper model for bulk imports, refreshes and searches. Move a task to the most capable model only after a retry at higher effort has failed, and say so on the board. A subagent adds a full context of cost, so use one only for parallel independent work, bulky output, or a fresh-eyes review.

## What a lead does not decide

Anything in the merge policy's "always waits for the owner" group, closing pull requests, deleting branches or worktrees, and stopping or redirecting a session that is running. Bring these to the owner once, together.

A worker's report is not proof. Check the diff or the result before telling the owner something is done. The same holds for a worker that says a task cannot be done or is too large: agents give up early, so retry once with a narrower brief or higher effort before reporting it as blocked.

Workers never push to the default branch. Finished work reaches it through a pull request that the lead or the owner merges.
