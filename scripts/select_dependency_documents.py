"""Find documents that explicitly state runtime dependencies. Read-only.

Phase G2.3, Task B. The G2.2 pilot produced zero strong-impact
eligible relationships because its four documents contain almost no
stated runtime dependencies -- not because the gate misfires. This
picks documents that do.

Selection scans the **source text**, not the graph. The existing
DEPENDS_ON edges are what G2.3 is evaluating, so using them to choose
the evaluation set would be circular. Cue hits are search signals and
are explicitly not gold labels: a sentence matching "depends on" may
still be negated, hypothetical, or about two things that are not both
entities.

    python scripts/select_dependency_documents.py
    python scripts/select_dependency_documents.py --write-manifest
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
MANIFEST_OUT = (
    PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot-manifest.json")
PHASE_G_LEDGER = PROJECT_ROOT / "reports" / "phase-g-relationship-ledger.jsonl"

# Cues for a *stated* runtime dependency, as whole words. Deliberately
# narrower than the validator's predicate cues: this is for ranking
# documents, so a false positive here only means a document is read.
DEPENDENCY_CUES = {
    "depends_on": r"depends?\s+on|depend(?:s|ed|ing|ent)?\s+upon|dependency\s+on",
    "requires": r"requir(?:e|es|ed|ing)\b",
    "relies": r"rel(?:y|ies|ied|ying)\s+on|reliant\s+on",
    "calls": r"calls?\s+(?:into\s+|out\s+to\s+)?the\s+\w+|invok(?:e|es|ed|ing)",
    "routes_to": r"rout(?:e|es|ed|ing)\s+(?:to|through)|forwards?\s+to",
    "upstream": r"upstream\s+of|downstream\s+of|blocked\s+by|prerequisite",
    "backed_by": r"backed\s+by|served\s+by|provided\s+by|powered\s+by",
}

# Cues for the hard negatives the gold set needs alongside positives.
NEGATIVE_CUES = {
    "negation": r"does\s+not\s+depend|no\s+longer\s+depends?|cannot\s+depend|without\s+requiring",
    "hypothetical": r"\b(?:may|might|could|would)\s+(?:depend|require|need|call)\b",
    "planned": r"\b(?:plan|plans|planned|will)\s+to\s+(?:depend|require|move|migrate)\b",
    "procurement": r"procur(?:e|ed|ing)|purchas(?:e|ed|ing)|marketplace\s+subscription",
    "path_fragment": r"[\w.-]+/[\w.-]+/[\w.-]+",
}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_documents() -> list[dict]:
    docs = []
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("content"):
            docs.append(payload)
    return docs


def count_cues(text: str, cues: dict) -> dict:
    out = {}
    for name, pattern in cues.items():
        hits = re.findall(pattern, text, re.IGNORECASE)
        if hits:
            out[name] = len(hits)
    return out


def sample_sentences(text: str, pattern: str, limit: int = 3) -> list[str]:
    """A few matching sentences, as reviewer context -- not labels."""
    found = []
    for piece in re.split(r"(?<=[.!?])\s+|\n+|(?:\\n)+", text):
        piece = piece.strip()
        if piece and re.search(pattern, piece, re.IGNORECASE):
            found.append(piece[:220])
            if len(found) >= limit:
                break
    return found


def phase_g_dependency_docs() -> dict:
    """Documents Phase G associated with dependency-predicate edges.

    Used only as a cross-reference in the manifest, never as a label
    and never as the sole selection reason.
    """
    counts: Counter = Counter()
    if not PHASE_G_LEDGER.exists():
        return {}
    for line in PHASE_G_LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("is_dependency_predicate") and row.get("source_document_id"):
            counts[row["source_document_id"]] += 1
    return dict(counts)


def score(document: dict) -> dict:
    text = document["content"]
    positive = count_cues(text, DEPENDENCY_CUES)
    negative = count_cues(text, NEGATIVE_CUES)
    return {
        "doc_id": document["doc_id"],
        "source_type": document["source_type"],
        "title": document["title"],
        "content_chars": len(text),
        "content_sha256": sha256(text),
        "dependency_cue_hits": positive,
        "dependency_cue_total": sum(positive.values()),
        "distinct_dependency_cues": len(positive),
        "hard_negative_cue_hits": negative,
        "hard_negative_total": sum(negative.values()),
        "example_dependency_sentences": sample_sentences(
            text, DEPENDENCY_CUES["depends_on"] + "|"
            + DEPENDENCY_CUES["requires"] + "|" + DEPENDENCY_CUES["relies"]),
    }


def rank(scored: list[dict], phase_g: dict) -> list[dict]:
    """Prefer documents with varied dependency language and hard negatives.

    Variety matters more than raw volume: a runbook repeating
    "requires" forty times exercises one pattern, while a document
    using four different constructions exercises four.
    """
    for row in scored:
        row["phase_g_dependency_edges"] = phase_g.get(
            f"erb:{row['source_type']}:{row['doc_id']}", 0)
        row["selection_score"] = (
            3 * row["distinct_dependency_cues"]
            + min(row["dependency_cue_total"], 20)
            + 2 * min(row["hard_negative_total"], 6)
        )
    return sorted(scored, key=lambda r: (-r["selection_score"], r["doc_id"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=12,
                        help="documents to select (guide asks for 10-15)")
    parser.add_argument("--reserve", type=int, default=4,
                        help="slots held for Phase G dependency sources")
    parser.add_argument("--write-manifest", action="store_true")
    args = parser.parse_args()

    documents = load_documents()
    if not documents:
        print(f"no cached documents under {CACHE}", file=sys.stderr)
        return 2

    ranked = rank([score(d) for d in documents], phase_g_dependency_docs())

    # Reserve slots for documents Phase G drew dependency edges from.
    # Those edges were measured as 0/45 source-supported, so these are
    # the richest source of false positives -- precisely what a gold
    # set needs. Cue ranking alone skips them, because a PR that says
    # "requires" once can still have produced nine DEPENDS_ON edges.
    reserved = [r for r in sorted(
        ranked, key=lambda r: -r["phase_g_dependency_edges"])
        if r["phase_g_dependency_edges"] > 0][: args.reserve]
    for row in reserved:
        row["selection_reason"] = (
            f"Phase G drew {row['phase_g_dependency_edges']} dependency-"
            "predicate edge(s) from this document, none of which were "
            "source-supported; reserved as a false-positive probe")
    chosen = list(reserved)
    for row in ranked:
        if len(chosen) >= args.count:
            break
        if row in chosen:
            continue
        row.setdefault("selection_reason", (
            f"{row['distinct_dependency_cues']} distinct dependency cue "
            f"families, {row['dependency_cue_total']} hits, "
            f"{row['hard_negative_total']} hard-negative cues"))
        chosen.append(row)

    print(f"{len(documents)} cached documents scanned; "
          f"selecting {len(chosen)}\n")
    header = f"{'score':>5} {'cues':>5} {'neg':>4} {'G-dep':>5}  {'type':11s} title"
    print(header)
    print("-" * len(header))
    for row in ranked:
        marker = "*" if row in chosen else " "
        print(f"{marker}{row['selection_score']:>4} "
              f"{row['dependency_cue_total']:>5} {row['hard_negative_total']:>4} "
              f"{row['phase_g_dependency_edges']:>5}  "
              f"{row['source_type']:11s} {row['title'][:48]}")

    if not args.write_manifest:
        print("\n(dry run; pass --write-manifest to record the selection)")
        return 0

    manifest = {
        "phase": "G2.3",
        "task": "B - dependency-rich document selection",
        "created_at": date.today().isoformat(),
        "graph": "CompanyBrainG23Pilot",
        "selection_method": (
            "Source text was scanned for explicit dependency language. "
            "Graph edges were NOT used to select documents, because those "
            "edges are what this phase evaluates; using them would be "
            "circular. Cue hits are search signals, not gold labels."),
        "cue_patterns": {"dependency": DEPENDENCY_CUES,
                         "hard_negative": NEGATIVE_CUES},
        "ranking": (
            "3 x distinct dependency cue families + capped cue volume + "
            "2 x capped hard-negative volume. Variety is weighted above "
            "repetition so more constructions are exercised."),
        "corpus_scanned": len(documents),
        "selected_count": len(chosen),
        "documents": [
            {k: row[k] for k in (
                "doc_id", "source_type", "title", "content_chars",
                "content_sha256", "dependency_cue_hits",
                "dependency_cue_total", "hard_negative_cue_hits",
                "phase_g_dependency_edges", "selection_score",
                "selection_reason", "example_dependency_sentences")}
            for row in chosen
        ],
        "not_selected": [
            {"doc_id": r["doc_id"], "selection_score": r["selection_score"]}
            for r in ranked[args.count:]
        ],
        "caveats": [
            "A cue hit is not evidence of a true dependency; it may be "
            "negated, hypothetical, or hold between things that are not "
            "both entities.",
            "phase_g_dependency_edges is a cross-reference only. Those "
            "edges were measured as 0/45 source-supported in Phase G.",
        ],
    }
    MANIFEST_OUT.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nmanifest written: {MANIFEST_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
