---
name: improve-harness
description: Improves how Claude works in a repository (CLAUDE.md files, skills, agents, checks, playbooks, memory notes) from recorded lessons, review findings, repeated mistakes and Anthropic's current guidance. Use in a regular retro, when asked to improve, tune, prune or clean up the Claude setup, or when someone shares an Anthropic article and asks to apply it.
model: inherit
effort: high
---

# Improve the harness

The harness is the instructions, skills, agents and checks that make Claude useful in a project. The aim is a next chat that is faster and makes fewer mistakes, with fewer words, not more. Read [principles.md](principles.md) first; every proposal is measured against it.

## 1. Gather

- Lessons recorded in change notes and in the project's lessons file
- Review findings on recent pull requests, and which check failures came up
- Memory notes and carried-over instructions that hold workflow rules
- Anthropic's current guidance: fetch the sources listed in [principles.md](principles.md) and read anything newer than the date recorded there. Read the source itself. If a link cannot be fetched, say so and ask for the text.

## 2. Find each lesson's strongest home

In this order: an automated check, then a skill step, then a playbook or reference file, then a folder rule, then the root `CLAUDE.md`. A check runs every time and never forgets; a root rule costs every chat its attention. When you add to the root file, remove something.

For each rule you keep, write its scope and its reason in the rule itself. A rule with an exception states the exception inside the rule ("ask before X unless the owner has already said Y"), because a separate line granting the exception is often not applied.

When recurring mistakes come from duplicated code paths or drifted subsystem boundaries rather than missing prompt rules, propose a Maps-first convergence run using [arch-convergence-goal.md](../../templates/arch-convergence-goal.md) (Phase 0 maps + human review -> 1–3 isolated worktree batches that migrate callers, delete the old path, and add a CI anti-regression check).

## 3. Prune

Propose deleting or rewriting:

- cautions whose reason no longer holds, including ones Claude wrote for itself
- standing instructions to delegate work to subagents, and fixed subagent roles
- review or check steps partway through the work; keep one check on the finished work against clear criteria, plus checks before steps that can't be undone
- limits, budgets or clocks that Claude can't see or that are smaller than the task; keep hard limits as backstops
- emphasis in capitals, repeated rules, and step-by-step guidance for things current models already do well
- instructions to think more, think less, or write reasoning into the reply
- rules that a check already enforces
- dead paths, old dates and retired tools

Keep a copy of anything removed from memory or notes until its replacement has merged.

## 4. Decide and apply

Show the owner a numbered list: **lesson or source · where it goes · exact change · why**. Close with one line naming the Anthropic guidance you checked, its URL and its date. Edit only what the owner approves after seeing the list; a request made before the list existed, such as "find improvements and apply them", covers gathering and proposing, not the edits.

- Put the edits in their own branch and pull request. Changes to steering files wait for the owner under every merge policy.
- Run the `team-harness:check-skills` skill after editing any skill or agent.
- Run the affected eval scenarios before and after a change that could alter behavior, and report which ones flipped; after approval, when a wording trade-off is unclear, compare at most two candidate edits against the baseline under matched conditions (one round) and keep the winner only if it improves eval outcomes or holds parity with fewer words without dropping guardrail, citation, or approval boundaries.
- Update [principles.md](principles.md) in this plugin when the guidance it cites changes.

If the total instruction text grows, say why.
