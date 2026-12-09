# Decision tape and shadow mode

For automating a recurring bounded judgment (triage, eligibility screens, rubric gates), not for one-off projects.

- Give each automated check a closed set of answers with an `"uncertain"` exit that escalates to a person, one judgment per question, and a version tag (`<name>@1.0.0`). Test it against a labeled golden set.
- Log every automated judgment to an append-only tape: `timestamp, pipeline, model_id, rubric_version, item_id, verdict, confidence, escalated, human_override, override_reason`. Human overrides become new golden-set cases.
- Run a new gate in shadow mode for 1–2 weeks beside the existing path. Promote only the confidence bands (for example 0.80, 0.90, 0.95) whose verdicts match the human calls.
- Stay on a general model until a pipeline exceeds about 50 bounded decisions a week or hits a measured cost or latency limit with a verified golden set.
