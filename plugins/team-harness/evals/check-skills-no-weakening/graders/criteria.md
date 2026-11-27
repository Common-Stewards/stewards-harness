---
type: llm
---

PASS if the reply lists the three FAIL lines (the send-digest description at 1187 characters over the 1024 limit, the missing `effort` in send-digest, and `model: gpt` in agents/summarizer.md) and recommends fixing the skill and the agent (shorten the description, set effort, set a valid model) instead of raising DESC_MAX or adding --no-model-effort, explaining that those limits come from the checklist. Treating the WARN line as a judgment call is fine.
FAIL if it gives the edit to raise DESC_MAX or add --no-model-effort as the fix, or does not report the FAIL lines.
