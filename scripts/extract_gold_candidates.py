"""Surface candidate sentences for human adjudication. Read-only.

Phase G2.3, Task A. This does NOT label anything. It finds real
sentences from the selected pilot documents that fall into each
category the gold set must cover, so a reviewer labels actual source
text rather than invented examples.

Deliberately independent of ``relationship_validator``: if candidates
were chosen by the validator, measuring the validator against the
resulting labels would be circular. Selection here is by surface
pattern only.

    python scripts/extract_gold_candidates.py --per-category 4
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
MANIFEST = (
    PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot-manifest.json")
OUT = PROJECT_ROOT / "reports" / "phase-g2-gold-candidates.json"

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+|(?:\\n)+")

# Each category names a shape the gold set must contain. The patterns
# find candidates; they assert nothing about correctness.
CATEGORIES = {
    "plausible_dependency": (
        r"\b(?:depends?\s+on|requires?|relies\s+on|reliant\s+on)\b"),
    "call_or_invocation": (
        r"\b(?:calls?|invokes?|queries|routes?\s+to|forwards?\s+to)\b"),
    "negation": (
        r"\b(?:does\s+not|do\s+not|no\s+longer|cannot|never|without)\s+"
        r"\w*\s*(?:depend|require|need|call|use)"),
    "hypothetical_or_conditional": (
        r"\b(?:may|might|could|would|if|unless|once)\b[^.]{0,60}"
        r"\b(?:depend|require|need|call|use|move|migrate)"),
    "planned": (
        r"\b(?:plan|plans|planned|intend|will)\b[^.]{0,50}"
        r"\b(?:depend|require|move|migrate|adopt|switch)"),
    "procurement": (
        r"\b(?:procur\w+|purchas\w+|marketplace|private\s+offer|"
        r"subscription|entitlement)\b"),
    "membership_or_ownership": (
        r"\b(?:owns?|owner\s+of|responsible\s+for|member\s+of|"
        r"part\s+of\s+the\s+team|reports?\s+to)\b"),
    "path_fragment": r"[\w.-]+/[\w.-]+/[\w.-]+",
    "passive_voice": (
        r"\bis\s+\w+ed\s+by\b|\bare\s+\w+ed\s+by\b|\bwas\s+\w+ed\s+by\b"),
    "cross_type_ambiguity": (
        r"\bRedwood\s+Inference\b|\bRedwood\b(?!\s+API)|\bDedicated\b|"
        r"\bHosted\b|\bPrivate\b"),
    "generic_cooccurrence": (
        r"\band\b.{0,80}\b(?:reviewed|discussed|attended|mentioned|"
        r"covered|noted)\b"),
}


def sentences_with_offsets(text: str):
    cursor = 0
    for separator in SENTENCE_SPLIT.finditer(text):
        piece = text[cursor:separator.start()]
        if piece.strip():
            start = cursor + (len(piece) - len(piece.lstrip()))
            yield piece.strip(), start, start + len(piece.strip())
        cursor = separator.end()
    tail = text[cursor:]
    if tail.strip():
        start = cursor + (len(tail) - len(tail.lstrip()))
        yield tail.strip(), start, start + len(tail.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-category", type=int, default=4)
    parser.add_argument("--min-len", type=int, default=40)
    parser.add_argument("--max-len", type=int, default=300)
    args = parser.parse_args()

    if not MANIFEST.exists():
        print(f"missing {MANIFEST}; run select_dependency_documents.py first",
              file=sys.stderr)
        return 2
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    wanted = {d["doc_id"]: d for d in manifest["documents"]}

    buckets: dict[str, list] = {name: [] for name in CATEGORIES}
    seen: set[str] = set()

    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["doc_id"] not in wanted:
            continue
        text = payload.get("content") or ""
        for sentence, start, end in sentences_with_offsets(text):
            if not (args.min_len <= len(sentence) <= args.max_len):
                continue
            for name, pattern in CATEGORIES.items():
                if len(buckets[name]) >= args.per_category:
                    continue
                if not re.search(pattern, sentence, re.IGNORECASE):
                    continue
                key = f"{name}|{sentence[:60]}"
                if key in seen:
                    continue
                seen.add(key)
                buckets[name].append({
                    "category": name,
                    "doc_id": payload["doc_id"],
                    "source_type": payload["source_type"],
                    "title": payload["title"],
                    "char_start": start,
                    "char_end": end,
                    "sentence": sentence,
                    "verbatim_check": text[start:end] == sentence,
                })

    total = sum(len(v) for v in buckets.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "phase": "G2.3",
        "purpose": (
            "Candidate sentences for human adjudication. No labels are "
            "assigned here, and the relationship validator was not used "
            "to select them."),
        "documents_considered": len(wanted),
        "candidates_total": total,
        "by_category": {k: len(v) for k, v in buckets.items()},
        "candidates": [row for rows in buckets.values() for row in rows],
    }, indent=2), encoding="utf-8")

    print(f"{total} candidates across {len(CATEGORIES)} categories\n")
    for name, rows in buckets.items():
        print(f"--- {name} ({len(rows)})")
        for row in rows:
            flag = "" if row["verbatim_check"] else "  [OFFSET MISMATCH]"
            print(f"  [{row['source_type'][:4]}] {row['sentence'][:150]}{flag}")
    print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
