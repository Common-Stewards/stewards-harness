# Anonymized Before/After Edit Library Template (Decision Tape)

Copy this template into a **private project repository** (for example `.claude/voice/edit-library.md`) to capture recurring human edits on Pass-2 drafts. Never store client names, personal data, or private strategy in a public shared plugin.

## Decision-Tape Row Schema

`(date, preset_or_doc_type, rubric_ids, change_ratio, before_snippet, human_after_snippet, durable_rule)`

## Anonymized Examples

| Date | Preset | Trigger (`D1`–`D8`) | Before (Agent Draft) | After (Human Override) | Durable Voice Rule |
|---|---|---|---|---|---|
| `2026-11-01` | `grant-narrative` | `D3`, `D7` | `The coalition leveraged regional partnerships in order to foster watershed resilience across 140 acres.` | `Three partner districts cleared invasive reed across 140 creek acres under joint permit 24-09.` | Name the partner count, physical work, acreage, and permit ID; cut `leveraged`, `in order to`, and `foster`. |
| `2026-11-10` | `community-update` | `D1`, `D4` | `We are thrilled to share an exciting milestone from our autumn harvest season.` | `Rain held off through Tuesday, and the crew brought in 3,400 pounds of fruit from the upper block.` | Start with concrete field conditions and measured harvest weight rather than promotional adjectives. |
| `2026-11-18` | `technical-brief` | `D1`, `D6` | `Following an extensive investigation into several potential caching approaches, it was determined that SQLite FTS5 satisfies latency targets.` | `Use read-only SQLite FTS5: local queries finish in 12 ms with zero network dependencies.` | Lead with the decision and measured latency in sentence one. |
