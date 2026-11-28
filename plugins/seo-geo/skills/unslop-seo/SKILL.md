---
name: unslop-seo
description: Runs an in-place editorial de-slopping and answer-engine (GEO) chunking pass across Markdown, MDX, Astro, TSX, or HTML pages, backed by a deterministic Python slop checker. Use when tightening AI-drafted web copy, grounding claims in real project data, optimizing headings and opening paragraphs for LLM citations, or removing em dashes and filler.
license: MIT (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: medium
---

# Unslop SEO and Answer-Engine Pass

Edit Markdown, MDX, Astro, TSX, or HTML files **in place** in three passes: ground facts first, fix answer-engine structure second, and strip AI slop third. Ground facts first so time is not wasted polishing paragraphs that lack verifiable evidence.

## Target Selection

1. If files or URLs were named, edit those exact files.
2. Otherwise inspect recent content diffs (`git diff --name-only HEAD~5 -- '*.md' '*.mdx' '*.astro' '*.tsx' '*.html'`) or the newest unpublished posts.
3. If the repository includes a brand voice or style guide (such as `brand/voice.md`), check its tone rules before rewriting prose.

## Phase 1: Fact Grounding

Confirm every metric, capability, price, date, or methodology against `seo/kb/brand-ssot.md` (if present), primary project data files, or source code. Never invent numbers; mark missing facts `[NEEDS FACT: <what>]` in HTML/MDX comments when editing live-deployable files and delete the unverified claim from visible copy.

1. **Mechanism over adjectives:** Replace feeling words (`seamless`, `blazing-fast`, `world-class`) with concrete mechanics or measured figures (`builds static routes in 1.4s`).
2. **Competitor-swap test:** If a sentence could sit unchanged on any unrelated site, delete it or anchor it to real file paths, parameters, policies, or measured outputs.
3. **Name sources or drop attribution:** Cut `"experts agree"`, `"studies show"`, and `"many teams find"`. Cite the first-party source or state the mechanism plainly.

## Phase 2: Answer-Engine (GEO) Chunking

Answer engines extract heading-bounded chunks that stand alone:

1. **Direct answer in the first 40 words:** State the core answer, verdict, or key metric in the opening 1–2 sentences without throat-clearing preambles.
2. **Headings:**
   - Long guides (`1,200+` words) carry `5+` `<h2>` headings without skipping levels (`<h1>` -> `<h3>`).
   - Phrase at least one `<h2>` as an exact reader question and follow it immediately with a 1–2 sentence direct answer before tables or code.
   - Use sentence case on headings (`## How watershed runoff is measured`).
3. **Self-contained comparison blocks:** Give each compared option the same compact structure (verdict, best for, trade-offs, cost/limits) so partial chunk lifts never misattribute traits.

## Phase 3: 20-Point Slop Table

Eliminate every hit across the target files:

| # | Pattern | Rule |
|---|---|---|
| 1 | Em dashes (`—`) and en dashes (`–`) | Zero in prose; use period, comma, or colon (numeric ranges use plain `-`) |
| 2 | Negative contrast frames | Cut `"Not just X, but Y"` / `"It's not X, it's Y"` — state `Y` directly |
| 3 | AI vocabulary | Cut `delve`, `pivotal`, `tapestry`, `landscape`, `testament`, `underscore`, `foster`, `garner`, `interplay`, `intricate`, `crucial`, `vibrant`, `showcase`, `additionally`, `moreover`, `furthermore` |
| 4 | Abstract metaphor nouns | `substrate`->`base`, `vector`->`method`, `locus`->`spot`, `nexus`->`center`, `bedrock`->`foundation`, `paradigm`->`model`, `north star`->`goal`, `flywheel`->`loop` |
| 5 | Fancy `is` / `has` | Replace `serves as`, `stands as`, `boasts`, `features` with `is`, `has`, or an active verb |
| 6 | Puffery | Cut `groundbreaking`, `revolutionary`, `game-changing`, `seamless`, `blazing-fast`, `world-class`, `cutting-edge`, `next-generation`, `robust` |
| 7 | Trailing `-ing` participle tails | Cut `"...highlighting its efficiency"` or promote real facts to standalone sentences |
| 8 | Pompous phrasing | `utilize`/`leverage`->`use`, `facilitate`->`help`, `commence`->`start`, `in order to`->`to`, `due to the fact that`->`because` |
| 9 | Passive voice | Name the actor (`"the script validates schema"`, not `"schema is validated"`) |
| 10 | Filler adverbs | Replace `"runs quickly"` / `"significantly reduces"` with measured deltas |
| 11 | Restating bullet labels | Ensure bold bullet lead-ins add new facts rather than echoing the sentence |
| 12 | Padded triplets | If only two real points exist, list two |
| 13 | Synonym cycling | Keep one consistent noun per concept |
| 14 | False ranges | Name real items instead of `"from X to Y"` hyperbole |
| 15 | Colon splices | Use periods between independent clauses |
| 16 | Title Case & emoji headings | Sentence case on `<h2>`/`<h3>`; strip decorative emoji |
| 17 | Curly quotes | Use straight ASCII `"` and `'` in Markdown/MDX |
| 18 | Chatbot phrases | Cut `"In this article"`, `"Let's dive in"`, `"I hope this helps"`, `"As we have seen"` |
| 19 | Formulaic transitions | Cut `"Despite these challenges..."`; state trade-offs directly |
| 20 | Flat cadence | Split sentences over ~30 words and vary sentence length |

## Deterministic Check Script (Run Before and After)

Invoke `python` (not `python3`) against target files; it skips fenced code blocks and exits `1` if any slop pattern remains:

```bash
python - path/to/file.md <<'PY'
import re, sys
pat = re.compile(
    r"[\u2013\u2014\u201c\u201d\u2018\u2019]"
    r"|(?<=[A-Za-z0-9,)]) - (?=[A-Za-z0-9(])"
    r"|\bnot (just|only) [^.]{1,60}?(\bbut\b|[,;] it'?s\b)|\bit'?s not [^.,]{1,40}, it'?s\b"
    r"|\b(delve\w*|pivotal|tapestry|landscape|testament|underscor\w*|foster\w*|garner\w*"
    r"|interplay|intricate|crucial|vibrant|showcas\w*|utiliz\w*|leverag\w*|seamless\w*"
    r"|paradigm|bedrock|substrate|north star|flywheel|nexus|locus"
    r"|blazing-fast|groundbreaking|game-changing|cutting-edge|revolutionary|world-class|next-generation|robust"
    r"|serves as|stands as|boasts|in order to|due to the fact that|facilitat\w*|commenc\w*"
    r"|significantly|easily|experts (believe|say|agree)|industry reports|studies show|many teams find"
    r"|from startups to|in this (article|guide|post)|let'?s dive|i hope this helps|as we have seen|in conclusion"
    r"|in today'?s fast-paced|moreover|furthermore|additionally)\b",
    re.I,
)
hits = 0
for f in sys.argv[1:]:
    fence = False
    with open(f, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            if line.lstrip().startswith(("```", "~~~")):
                fence = not fence
                continue
            if not fence and pat.search(line):
                hits += 1
                print(f"{f}:{i}: {line.strip()[:160]}")
print(f"{hits} hits")
sys.exit(1 if hits else 0)
PY
```

After the script prints `0 hits`, read the full file once to catch passive voice, restated labels, padded triplets, synonym cycling, Title Case, and sentence cadence. Save edits directly on disk and report a concise per-file receipt (first 40 words, headings fixed, `[NEEDS FACT]` count, script `0 hits`).
