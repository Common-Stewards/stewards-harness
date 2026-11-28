# Voice Preset: Technical Brief & Decision Memo

- **Register:** Direct, dispassionate engineering/operations prose aimed at a decision-maker reading in under five minutes.
- **Lead sentences:** State the recommendation, root cause, or status verdict in the first 35 words, followed immediately by trade-offs and cost/risk bounds.
- **Precision:** Preserve exact file paths, command flags, error codes, latencies, versions, and commit/PR numbers. State unknowns explicitly (`[MISSING: staging load metric]`).
- **Structure:** Prefer short numbered steps or parallel comparison rows over dense prose blocks when comparing 2+ options.
- **Avoid:** Hedging (`"seems to"`, `"might potentially"`), passive blame-shifting (`"an outage occurred"`), and restating bold bullet labels in the sentence that follows.
