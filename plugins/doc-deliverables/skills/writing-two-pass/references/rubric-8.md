# 8-Dimension Pass-1 Diagnostic Rubric (`writing-two-pass@1.0.0`)

Score each criterion `PASS`, `FAIL`, or `UNCERTAIN` with one line of observable evidence from the draft before rewriting anything.

| ID | Dimension | Observable `PASS` Criterion |
|---|---|---|
| `D1` | **Opening Job** | First 1–2 sentences state the concrete ask, decision, finding, or update without throat-clearing preambles. |
| `D2` | **Fact Grounding** | Every number, date, percentage, reference ID, and claim traces to a named source or `[NEEDS FACT: ...]` marker. |
| `D3` | **Actor & Mechanism** | Sentences name who does what and how (`"crews cleared 18 culverts"`), avoiding passive evasion (`"work was facilitated"`). |
| `D4` | **Voice Fidelity** | Tone, register, and vocabulary match the repo's local voice guide or selected preset without generic corporate polish. |
| `D5` | **Paragraph Unity** | Each paragraph advances one point; transitions follow logical cause/sequence rather than `"Moreover"` / `"Additionally"`. |
| `D6` | **Cadence & Length** | Sentence lengths vary naturally; no dense multi-clause sentences over ~38 words obscure the main verb. |
| `D7` | **Zero AI Slop** | `validate_prose.py --scan` prints `0` slop hits (zero em dashes, negative contrast frames, puffery, or chatbot filler). |
| `D8` | **Scope of Edit** | Planned edit fits `polish` (`<= 0.35` word change ratio) or `reconstruct` (`<= 0.60`), or escalates to the owner first. |
