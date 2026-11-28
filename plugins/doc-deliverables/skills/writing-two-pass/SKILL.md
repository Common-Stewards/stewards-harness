---
name: writing-two-pass
description: Edits non-SEO prose such as grant narratives, proposals, memos, reports, and community updates in two explicit passes (diagnose against an 8-point rubric, then reconstruct under voice presets) verified by deterministic fact-preservation, edit-distance, and slop checks. Use when editing drafts where facts, dates, reference IDs, and author voice must stay intact.
model: inherit
effort: high
---

# Two-Pass Writing: Diagnose then Reconstruct

Separate editorial diagnosis from prose reconstruction so drafts become sharper without inventing facts, dropping reference IDs, or flattening the author's voice into generic AI copy.

- **When editing web, MDX, Astro, or landing-page copy for search/GEO chunking:** use `seo-geo:unslop-seo` instead.
- **When editing non-SEO prose** (grant applications, board memos, technical briefs, partner letters, community updates): use this skill. Both share the same deterministic 20-point slop regex so rules stay aligned without duplication.

## Pass 1: Diagnose (Read-Only)

Do not rewrite the draft yet. Inspect the input and produce a short diagnostic brief:

1. **Select voice preset:**
   - Check the repository first for a project-local voice guide (such as `.claude/voice/*.md` or `brand/voice.md`) and an anonymized edit library.
   - If none exists in the repository, select the closest generic preset:
     - [grant-narrative.md](references/presets/grant-narrative.md) — evidence-dense proposals, compliance narratives, and agency letters.
     - [technical-brief.md](references/presets/technical-brief.md) — engineering memos, architecture proposals, and audit summaries.
     - [community-update.md](references/presets/community-update.md) — stakeholder newsletters, field updates, and donor/member notes.
2. **Run baseline deterministic scan** (invoke `python`, not `python3`):
   ```bash
   python "${CLAUDE_PLUGIN_ROOT}/skills/writing-two-pass/scripts/validate_prose.py" --scan path/to/draft.md
   ```
3. **Score against [rubric-8.md](references/rubric-8.md):** Evaluate `D1`–`D8` (`PASS` / `FAIL` / `UNCERTAIN`) and state the target edit mode:
   - `polish` (word-level change ratio `<= 0.35`): tighten phrasing, cut slop, and fix transitions while keeping structure intact.
   - `reconstruct` (word-level change ratio `<= 0.60`): reorder paragraphs and sharpen openings while preserving every grounded fact and quote.
   - If a restructuring requires changing more than `60%` of words or updating numbers/dates, ask the human owner before Pass 2.

## Pass 2: Reconstruct and Deterministically Verify

1. Write the revised text to a staging path or update the target file (keeping a clean `--before` reference via `git show HEAD:path` or a scratch copy).
2. **Preserve protected spans:**
   - Keep verbatim quotations (`> ` blockquotes and `"..."` attributed quotes) word-for-word.
   - Keep every number (including single digits, hyphenated counts like `12-month`, and comma formatting like `1,000`), currency figure, percentage, date, URL, reference/grant/contract ID, and multi-word proper name exact unless the owner explicitly requested a factual correction. Check single-word proper names (such as surnames or cities) manually during review. Mark genuinely missing facts `[NEEDS FACT: description]` rather than guessing.
3. **Run the deterministic Bucket 1 validator:**
   ```bash
   python "${CLAUDE_PLUGIN_ROOT}/skills/writing-two-pass/scripts/validate_prose.py" \
     --before path/to/original.md \
     --after path/to/revised.md \
     --mode polish
   ```
   *(Pass `--mode reconstruct` when structural reorganization was planned in Pass 1, or `--allow-fact-change "<token>"` only for human-requested factual updates.)*
4. **Fix any non-zero exit before finishing:**
   - `MISSING_FACTS` or `ADDED_FACTS`: restore the exact original figure/ID/date/name or remove the ungrounded addition.
   - `EDITED_TOO_MUCH`: dial back unnecessary synonym swaps and restore the author's natural sentence structure until within the mode's cap.
   - `SLOP_HITS`: eliminate remaining em dashes, negative contrast frames, puffery, and filler vocabulary.

## Decision-Tape Learning (Optional)

When the human owner edits your Pass 2 output, log recurring voice preferences in the **project's own repository** using the anonymized schema in [edit-library-template.md](references/edit-library-template.md) (never commit client prose or organization identifiers into public shared plugins).
