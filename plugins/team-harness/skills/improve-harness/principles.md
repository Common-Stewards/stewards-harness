# Principles

What this harness follows, with its sources. Each source was read on the date shown. When a source changes, change this page and the skills with it.

## Contents

- Where things live
- Subagents
- Writing instructions for current models
- Models and effort
- Skill authoring checklist
- Sources

## Where things live

- **`CLAUDE.md`** is read by every chat. It holds facts and short standing rules only.
- **Skills** hold procedures. Their body loads only when used; their description is always loaded, so it stays tight.
- **Checks, hooks and permissions** hold hard limits. Prefer general tools (shell, SQL, the file tools) over narrow single-purpose ones, and keep a narrow tool only when it enforces a boundary or testing shows it helps. A script that fails a pull request is stronger than a sentence, and a hook that holds a send is stronger than a rule against sending. Anything that reaches people outside the team, deletes, deploys or spends money is held by the plugin's action guard, not only by a rule.
- **Reference files** hold material needed only sometimes, one link away from a skill.
- **Memory** holds facts about one person and one machine. Anything a teammate would need lives in the repository.

## Subagents

Work in the main conversation by default. Use a subagent only for independent work that can run in parallel, for bulky output the main chat does not need, or for a review by someone who did not write the work. Never create one per topic or channel. Don't give subagents fixed roles; let the work's context needs decide how it splits. A subagent's procedure lives in a skill; its agent file adds only what isolation needs.

## Writing instructions for current models

- State what to do in plain sentences and give the reason. The model generalizes from the reason.
- Give the goal, the reason and what done looks like. Prescribe steps only where their order or completeness matters; otherwise the steps cap what the model would have done.
- Check finished work once, against clear criteria, and send specific failures back. Review or check steps partway through add cost without catching more, except before a step that can't be undone.
- Show the real limits (time, tokens, workers) and say whether to finish fast or use what's available. A limit smaller than the task makes the model stop early; keep hard limits as backstops.
- Name the exact actions an approval rule covers, and name the steps that need no approval. A general instruction to act more freely has no effect.
- Write an exception into the rule it modifies.
- Leave out capitals for emphasis, repeated rules, and instructions about how much to think or to write internal reasoning into the reply (effort settings control thinking, and reasoning-in-reply prompts can trigger `reasoning_extraction` refusals on Claude 5.6 that never fall back).
- Add model-specific steering only after observing a concrete failure, and prune outdated formatting or terse-grammar overrides: Sonnet 5.6 follows formatting rules literally (and can over-suppress Markdown), Opus 5.6 writes more naturally without terse-style overrides (and if repeated redundant test re-runs are observed, bound them by unchanged state—skip re-running a passing check only while its code, config, and inputs are unchanged), and 5.6 time estimates assume the model does the work unless told a person will.
- Tell unattended workers which stops are unwanted (stopping to summarize, to offer, or to ask when nothing is blocked) and which are wanted (nothing can move without the owner, or the blocker is deliberate).
- For code the model maintains, say that the codebase is its own if you want it to merge repeated code. Leave that out where changes should stay minimal.
- Final reports are written for a reader who saw none of the work: key points first, plain words, full sentences.

## Models and effort

- Both Claude Sonnet 5.6 (`claude-sonnet-5-6`) and Claude Opus 5.6 (`claude-opus-5-6`) run with adaptive thinking always on, default to `medium` effort (Sonnet dropped from 5.5's `high` default), and support `low`, `medium`, `high`, `xhigh`, and `max`.
- Start most work on the strongest general model at `medium` effort. Try `low` for deterministic or cost-sensitive subtasks (noting `low` checks its work less) before switching to a cheaper model. Use `high` for complex, high-stakes, or adversarial work; reserve `xhigh` and `max` for measured long-horizon gains, and try `max` last (it can spend heavily or exhaust `max_tokens` without better results).
- Give bulk, well-specified work (imports, refreshes, searches) to a cheaper model. A reviewer runs on a model at least as strong as the author's default.
- Set model and effort explicitly in every agent, skill, and automated review runner so personal profile defaults never drift, and confirm changes with eval scenarios on real tasks.
- For direct Claude 5.6 Messages API callers: omit `thinking` or use `{"type": "adaptive"}` (never `"disabled"` or `"between_tools"`), omit `temperature`/`top_p`/`top_k` and prefill, use `tool_choice` `auto`/`none` (use structured outputs instead of forced tool calls), keep earlier turns/system/tools immutable before preserved thinking blocks, read response blocks by `type`, check `stop_reason` for `refusal` or `schema_enforcement_failed`, and note that Opus 5.6 requires 30-day data retention unless the organization is ZDR-eligible.

## Skill authoring checklist

- `name`: lowercase letters, digits and hyphens, 64 characters at most, same as its folder.
- `description`: third person, says what the skill does and when to use it, 1,024 characters at most. With `when_to_use` it is cut at 1,536 characters in the listing.
- Body under 500 lines. Details go in reference files linked directly from `SKILL.md`, one level deep. A reference file over 100 lines starts with a contents list.
- No time-sensitive wording. One term for one thing. Forward slashes in paths. Tools from connectors named with their server.
- One default approach, with an escape hatch only where needed.
- At least three eval scenarios per skill (tagged `ordinary`, `guardrail`, `edge`), run on each model it will be used with. Behavior changes run the guardrail and edge cases before merging and record which flipped.
- Every behavior change bumps the plugin version, with a `CHANGELOG.md` section, so installed copies update and can be rolled back to a tag.
- Frontmatter beyond `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools` works in Claude Code only. Skills uploaded elsewhere must drop the other keys.

## Sources

Read 2026-12-23.

- Claude Opus 5.6 migration guide: https://platform.claude.com/docs/en/models/opus-5-6/migration-guide
- Claude Sonnet 5.6 migration guide: https://platform.claude.com/docs/en/models/sonnet-5-6/migration-guide
- Prompting Claude Opus 5.6: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6
- Prompting Claude Sonnet 5.6: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5-6
- Effort: https://platform.claude.com/docs/en/build-with-claude/effort
  - Taken: `medium` default effort calibration across Sonnet 5.6 and Opus 5.6; explicit `--effort` pairing in `validated_merge.py` (`medium` for routine Sonnet, `high` for high-risk or escalated Opus); banning reasoning-in-reply prompts (`reasoning_extraction` refusals); pruning all-caps emphasis and adding diff-grounded completeness wording in the offline validator prompt; applying model-specific steering only when observed rather than preemptively bloating Claude Code skills; documenting direct API 5.6 breaking changes and Opus 5.6's 30-day Covered Model retention boundary in `local-llm` and `SECURITY.md`.
  - Not taken: preemptive API-only system-prompt snippets inside Claude Code skills (Anthropic notes Claude Code builds its own prompts and to add snippets only for observed regressions); raising routine skills to `xhigh`/`max` effort; computer-use batching, webpage publish-before-test, custom compaction, or server-side fallback beta headers (not used by this plugin's CLI skills).
- Google Research, "Harness²" (`google-research/harness2`, Apache-2.0): https://github.com/google-research/harness2 and https://arxiv.org/abs/2610.14224
  - Taken: bounded post-approval two-candidate comparison against baseline under matched conditions when a wording trade-off is unclear (`improve-harness/SKILL.md`), keeping a winner only on measured eval lift or fewer words without weakening guardrails.
  - Not taken: autonomous self-editing of guardrails, hooks, or prompts and automated experience-library rewriting (incompatible with owner-approved steering boundaries).
- Addy Osmani, Claude Opus 5.6 prompting guidance (`claude.dev`; reviewed from 2026-12-22 intake notes, direct article URL not fetched)
  - Taken: observed-failure, unchanged-state test-loop bound guidance in `principles.md` (goal/criteria framing and `medium` default effort were already covered by `0.6.0` and `0.8.2`).
  - Not taken: preemptive root-`CLAUDE.md` test-loop boilerplate before observing redundant re-runs; end-user UI screenshot chat tips (not a harness-authoring rule for general repositories).

Read 2026-12-08.

- Lance Martin, "Unhobbling agent harnesses": https://claude.dev/blog/unhobbling-agent-harnesses/ (taken: one final check against clear criteria instead of checks partway through; goal, reasons and done-criteria instead of fixed steps; effort settings instead of emphasis; general tools, keeping narrow ones that enforce a boundary; no fixed subagent roles; visible, realistic limits with hard backstops; keep required approvals; measure every cut with evals before and after. Not taken: a shared SQL database for agent coordination, since nothing here coordinates at that scale.)

Read 2026-11-10.

- Skill authoring best practices: https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- Claude Code skills: https://code.claude.com/docs/en/skills
- Claude Code subagents: https://code.claude.com/docs/en/sub-agents
- Plugin manifest reference: https://code.claude.com/docs/en/plugins-reference
- Prompting best practices: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices
- Prompting Claude Fable 5.2: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2
- Prompting Claude Opus 5.5: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5
- Choosing the right model: https://platform.claude.com/docs/en/about-claude/models/choosing-a-model
- Optimizing for cost and intelligence: https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence
- When to fold subagents into the main agent loop: https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop

Read 2026-11-26.

- Mark Ajzenstadt, "six layers to a working agentic system" (post on X, text pasted by the owner; the post itself was not fetched). Taken: hard guarantees live in code, not prompts (the action guard); versioned definitions with rollback (version check, tags); evaluation runs on every change (eval CI, tags); triggers and an exception queue rather than raw transcripts. Not taken for a team this size: an LLM gateway with per-tenant keys, database checkpoints, a separate connector service.

Read 2026-11-12.

- Safely scaling multi-agent teams with Fable 5.2: https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/ (taken: claim work in shared state before starting, no agent pushes to the default branch, cap workers per machine, retry before accepting "cannot be done"; these are in the `lead-project` skill)
