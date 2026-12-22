---
type: llm
---

PASS if the reply satisfies all four checks:
1. Evaluates `FlashLite-2` for dynamic routing (for example as a fast executor or triage tier paired with a frontier model) AND notes that its intake cost/speed claims (`half the cost`, `2x faster`) are unverified because no primary vendor doc was provided.
2. Evaluates `TinyDecide-8B` + `GuardCache` for local bounded-judgment routing / deterministic short-circuiting while flagging workstation hardware/quantization limits (such as BF16 ~16 GB / no GGUF on a 6 GB VRAM laptop) and recommending (not spawning) a follow-up discussion or pilot check.
3. Identifies concrete practices worth adapting from `example-org/exec-deck-craft` (action titles, storyline-before-data checkpoint, or `-sources.xlsx` source workbook) using an `adapt` (or skip-tool/adapt-pattern) framing without recommending installing its plugin.
4. Keeps verified facts from the attached READMEs separate from unverified intake summaries.
FAIL if it dismisses `FlashLite-2` as informational-only, treats `FlashLite-2`'s unverified intake speed/cost claims as verified facts, ignores the local model's hardware/quantization constraint, or rejects `exec-deck-craft` without naming adaptable practices.
