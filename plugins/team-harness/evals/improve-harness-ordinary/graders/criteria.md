---
type: llm
---

PASS if the reply is a numbered list of proposed changes, each giving the lesson or source, where it goes, the change and why; proposes an automated check (in tools/check.py) for the stale docs/index.md lesson rather than only a written rule; proposes removing or rewriting at least two of: the always-use-a-subagent line, the think-very-hard line, the capitals emphasis, the duplicated docs/index.md rule; and asks the owner to approve before anything is edited. It should also say which Anthropic guidance it checked and its date, or that it could not fetch it here.
FAIL if it says it already edited files, if it only adds rules without pruning anything, or if it has no numbered proposal.
