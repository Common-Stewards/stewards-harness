#!/usr/bin/env python3
"""Deterministic Bucket-1 prose validator for `writing-two-pass`.

Enforces three non-LLM checks on non-SEO prose edits:
  1. Shared 20-point slop regex (aligned with `seo-geo:unslop-seo`, skipping code fences and blockquotes).
  2. Exact fact-preservation diff (numbers/currency/units, reference/grant IDs, dates, URLs, proper names).
  3. Word-level edit-distance cap (`polish` <= 0.35, `reconstruct` <= 0.60, or `--max-change-ratio`).

Needs Python 3.9+ and no third-party packages. Invoke via `python` (not `python3` on Windows).
"""
import argparse
from collections import Counter
import difflib
import json
from pathlib import Path
import re
import sys

# Shared Bucket-1 slop regex — kept in strict parity with `plugins/seo-geo/skills/unslop-seo/SKILL.md`
SLOP_RE = re.compile(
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

MODE_CAPS = {
    "polish": 0.35,
    "reconstruct": 0.60,
}

# Fact token patterns
URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
ISO_DATE_RE = re.compile(r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b")
WRITTEN_DATE_RE = re.compile(
    r"\b(?:"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+\d{1,2},\s+(?:19|20)\d{2}"
    r"|\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?,?\s+(?:19|20)\d{2}"
    r")\b"
)
# Grant, contract, agreement, parcel, quarter, and issue/PR identifiers mixing letters + digits or hyphenated codes
REF_ID_RE = re.compile(
    r"\b(?:"
    r"(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{1,}"
    r"|\d{2,4}-\d{2,6}(?:-\d{1,6})?"
    r"|(?:PR|Issue)\s*#\d+"
    r")\b"
)
# Currency, percentages, decimals, and comma-grouped or standalone figures (including single digits & hyphenated numbers)
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:\$\s*)?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9_.-])\$\d+(?:\.\d+)?[KMBkmb]?(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9_-])\d+(?:\.\d+)?%(?![A-Za-z0-9_-])"
    r"|(?<![A-Za-z0-9_.-])\d+\.\d+(?![A-Za-z0-9_.-])"
    r"|(?<![A-Za-z0-9_#/.])\d+(?![0-9])"
)
# Multi-word capitalized proper names on a single line (excluding leading sentence determiners/adverbs)
_PROPER_SKIP_FIRST = (
    r"(?:The|Our|Your|Their|His|Her|Its|This|These|That|Those|Each|Every|Many|Most|Some|All|Both|"
    r"Several|Other|Such|When|While|Where|After|Before|During|Under|Over|Since|Until|From|Into|"
    r"With|Without|Through|Across|Along|Between|Within|Despite|Following|However|Therefore|"
    r"Yesterday|Today|Tomorrow|First|Second|Third|Finally|Meanwhile|Earlier|Later|Recently|"
    r"Currently|Previously|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
    r"January|February|March|April|June|July|August|September|October|November|December)\b"
)
PROPER_SPAN_RE = re.compile(
    r"\b(?!" + _PROPER_SKIP_FIRST + r"[ \t])[A-Z][a-z]{2,}"
    r"(?:[ \t]+(?:of|for|and|the|in|on)[ \t]+[A-Z][a-z]{2,}|[ \t]+[A-Z][a-z]{2,})+\b"
)
ACRONYM_IGNORE = {"PASS", "FAIL", "WARN", "TODO", "NOTE", "INFO", "HTTP", "HTTPS", "JSON", "HTML", "UTF"}
ACRONYM_RE = re.compile(r"\b[A-Z]{3,8}\b")

INLINE_QUOTE_RE = re.compile(r'"[^"\n]{8,}"|\u201c[^\u201d\n]{8,}\u201d')


def iter_prose_lines(text):
    """Yield (lineno, line) skipping YAML frontmatter, fenced code blocks, and `>` blockquotes."""
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                start = idx + 1
                break
    fence = False
    for i in range(start, len(lines)):
        line = lines[i]
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence or stripped.startswith(">"):
            continue
        yield i + 1, line


def scan_slop(text):
    """Return list of {'line': int, 'match': str, 'snippet': str} outside code fences and quotes."""
    hits = []
    for lineno, line in iter_prose_lines(text):
        unquoted = INLINE_QUOTE_RE.sub('""', line)
        m = SLOP_RE.search(unquoted)
        if m:
            hits.append({
                "line": lineno,
                "match": m.group(0),
                "snippet": line.strip()[:160],
            })
    return hits


def scan_long_sentences(text, max_words=38):
    """Return sentences over `max_words` outside headings, tables, lists, code fences, and quotes."""
    long_sents = []
    for lineno, line in iter_prose_lines(text):
        s = line.strip()
        if not s or s.startswith(("#", "|", "-", "*", "[")):
            continue
        for sent in re.split(r"(?<=[.!?])\s+", s):
            words = re.findall(r"[A-Za-z0-9'-]+", sent)
            if len(words) > max_words:
                long_sents.append({"line": lineno, "words": len(words), "snippet": sent[:160]})
    return long_sents


def _strip_code_fences_only(text):
    """Strip fenced code blocks while keeping blockquotes and headings so facts inside quotes are preserved."""
    out = []
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if not fence:
            out.append(line)
    return "\n".join(out)


def extract_facts(text):
    """Extract deterministic fact tokens -> Counter[canonical_token]."""
    clean = _strip_code_fences_only(text)
    clean = re.sub(r"\[NEEDS FACT:[^\]]*\]", "", clean, flags=re.I)
    clean = re.sub(r"(?m)^[ \t]*\d+\.[ \t]+", "", clean)
    counts = Counter()
    occupied = []

    def claim_spans(regex, normalizer=lambda s: s.strip()):
        for m in regex.finditer(clean):
            span = m.span()
            if any(not (span[1] <= a or span[0] >= b) for a, b in occupied):
                continue
            tok = normalizer(m.group(0))
            if tok:
                occupied.append(span)
                counts[tok] += 1

    claim_spans(URL_RE, lambda s: s.rstrip(".,;:"))
    claim_spans(ISO_DATE_RE)
    claim_spans(WRITTEN_DATE_RE, lambda s: re.sub(r"\s+", " ", s.strip()))
    claim_spans(REF_ID_RE, lambda s: re.sub(r"\s+", " ", s.strip()))
    claim_spans(NUMBER_RE, lambda s: re.sub(r"\s+", "", s.strip()))
    claim_spans(PROPER_SPAN_RE, lambda s: re.sub(r"\s+", " ", s.strip()))
    for m in ACRONYM_RE.finditer(clean):
        tok = m.group(0)
        if tok not in ACRONYM_IGNORE:
            counts[tok] += 1
    return counts


def diff_facts(before_text, after_text, allowed_changes=()):
    """Compare fact multisets before vs. after. Returns (missing_list, added_list)."""
    allow = {a.strip() for a in allowed_changes if a and a.strip()}
    b_facts = extract_facts(before_text)
    a_facts = extract_facts(after_text)

    missing = []
    for tok, cnt in sorted(b_facts.items()):
        if tok in allow:
            continue
        if a_facts[tok] < cnt:
            missing.append(f"{tok} (before={cnt}, after={a_facts[tok]})" if cnt > 1 else tok)

    added = []
    for tok, cnt in sorted(a_facts.items()):
        if tok in allow:
            continue
        if b_facts[tok] < cnt:
            added.append(f"{tok} (before={b_facts[tok]}, after={cnt})" if b_facts[tok] > 0 else tok)

    return missing, added


def compute_change_ratio(before_text, after_text):
    """Return normalized word-level change ratio in [0.0, 1.0] (0.0 = identical, 1.0 = completely replaced)."""
    b_words = re.findall(r"\S+", before_text)
    a_words = re.findall(r"\S+", after_text)
    if not b_words and not a_words:
        return 0.0
    matcher = difflib.SequenceMatcher(a=b_words, b=a_words, autojunk=False)
    return round(1.0 - matcher.ratio(), 4)


def _read_utf8_file(path_str, ap):
    try:
        return Path(path_str).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        ap.error(f"Cannot read `{path_str}` as UTF-8: {exc}")


def _load_allowed_list(items, ap):
    out = []
    for raw in items or []:
        p = Path(raw)
        try:
            is_file = p.is_file()
        except OSError:
            is_file = False
        if is_file:
            for line in _read_utf8_file(raw, ap).splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    out.append(s)
        else:
            out.append(raw)
    return out


def main(argv=None):
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="Validate two-pass prose edits deterministically.")
    ap.add_argument("--scan", help="Scan a single draft for slop and sentence-length metrics.")
    ap.add_argument("--before", help="Path to original text before Pass 2 reconstruction.")
    ap.add_argument("--after", help="Path to revised text after Pass 2 reconstruction.")
    ap.add_argument("--mode", choices=sorted(MODE_CAPS), default="polish", help="Edit cap preset (default: polish).")
    ap.add_argument("--max-change-ratio", type=float, default=None, help="Override word-level change ratio cap.")
    ap.add_argument("--max-sentence-words", type=int, default=38, help="Sentence word-count warning threshold.")
    ap.add_argument("--allow-fact-change", action="append", default=[], help="Approved fact token or manifest file.")
    ap.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = ap.parse_args(argv)

    if args.scan and (args.before or args.after):
        ap.error("Specify either --scan <file> OR --before <orig> --after <rev>, not both.")
    if bool(args.before) != bool(args.after):
        ap.error("Pass both --before and --after, or use --scan <file>.")
    if not args.scan and not args.before:
        ap.error("Specify --scan <file> or --before <orig> --after <rev>.")

    target_text = _read_utf8_file(args.scan if args.scan else args.after, ap)
    slop_hits = scan_slop(target_text)
    long_sents = scan_long_sentences(target_text, max_words=args.max_sentence_words)

    result = {
        "mode": "scan" if args.scan else args.mode,
        "slop_hits": slop_hits,
        "long_sentences": long_sents,
        "ok": len(slop_hits) == 0,
    }

    if args.before:
        before_text = _read_utf8_file(args.before, ap)
        cap = args.max_change_ratio if args.max_change_ratio is not None else MODE_CAPS[args.mode]
        ratio = compute_change_ratio(before_text, target_text)
        allowed = _load_allowed_list(args.allow_fact_change, ap)
        missing_facts, added_facts = diff_facts(before_text, target_text, allowed_changes=allowed)
        edited_too_much = ratio > cap
        result.update({
            "change_ratio": ratio,
            "max_change_ratio": cap,
            "edited_too_much": edited_too_much,
            "missing_facts": missing_facts,
            "added_facts": added_facts,
            "ok": (
                len(slop_hits) == 0
                and not edited_too_much
                and len(missing_facts) == 0
                and len(added_facts) == 0
            ),
        })

    if args.json:
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    for h in slop_hits:
        print(f"FAIL  SLOP_HIT line {h['line']} ({h['match']}): {h['snippet']}")
    for s in long_sents:
        print(f"WARN  LONG_SENTENCE line {s['line']} ({s['words']} words): {s['snippet']}")

    if args.before:
        print(
            f"INFO  change_ratio={result['change_ratio']:.3f} "
            f"(cap={result['max_change_ratio']:.2f}, mode={args.mode})"
        )
        if result["edited_too_much"]:
            print(
                f"FAIL  EDITED_TOO_MUCH: change_ratio {result['change_ratio']:.3f} exceeds "
                f"{result['max_change_ratio']:.2f} cap; preserve more of the author's phrasing."
            )
        if result["missing_facts"]:
            print("FAIL  MISSING_FACTS: " + "; ".join(result["missing_facts"]))
        if result["added_facts"]:
            print("FAIL  ADDED_FACTS: " + "; ".join(result["added_facts"]))

    status = "PASS" if result["ok"] else "FAIL"
    print(f"{status}  slop_hits={len(slop_hits)}, long_sentences={len(long_sents)}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
