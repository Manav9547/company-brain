"""Assemble every labellable candidate from the five evaluated documents.

Phase G2.3.1, step B1. Three sources, kept distinct:

1. **quote-first occurrences** — recovered by read-back from
   ``CompanyBrainG23Pilot``. These are occurrence-level: one row per
   extracted relationship with its own quote and offsets.
2. **SDK-default merged edges** — read back from
   ``CompanyBrainG23Baseline``. These are edge-level: the default
   writer keeps no occurrence record, so one row per merged edge is
   the finest grain available.
3. **source-derived candidates** — dependency statements found by
   scanning the documents themselves, whether or not either extractor
   produced them. Without these, recall cannot be measured at all:
   labelling only what the extractors emitted can measure precision
   and nothing else.

The two extractor units are never merged into one denominator.

Validator output is attached for comparison only. It does not decide
any label, and the labelling step does not read it.

    python scripts/build_candidate_universe.py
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

from relationship_validator import mentions  # noqa: E402
from retrieval import GraphRetriever  # noqa: E402

CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
PILOT = PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot.json"
OUT = PROJECT_ROOT / "reports" / "phase-g2-3-candidate-universe.json"

QUOTE_FIRST_GRAPH = "CompanyBrainG23Pilot"
DEFAULT_GRAPH = "CompanyBrainG23Baseline"

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+|(?:\\n)+")

# Sentences that assert a technical dependency in some form. Used only
# to surface candidates a reviewer should look at; asserts nothing.
SOURCE_DEPENDENCY_CUE = re.compile(
    r"\b(?:depends?\s+on|depend(?:s|ed|ing|ent)?\s+upon|requires?|"
    r"rel(?:y|ies)\s+on|calls?\s+the|invokes?|routes?\s+(?:to|through)|"
    r"backed\s+by|served\s+by|powered\s+by|blocked\s+by|"
    r"prerequisite|upstream\s+of|downstream\s+of)\b",
    re.IGNORECASE)


def stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"{prefix}_{digest[:16]}"


def load_corpus() -> dict[str, dict]:
    out = {}
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        out[payload["doc_id"]] = payload
    return out


def evaluated_doc_ids() -> list[str]:
    """The exact five, taken from the pilot report -- never from graph
    ordering, which carries no identity guarantee."""
    pilot = json.loads(PILOT.read_text(encoding="utf-8"))
    return [d["doc_id"] for d in pilot["documents"]]


def chunk_document_map(graph_name: str) -> dict[str, str]:
    g = GraphRetriever(graph_name=graph_name).connect()
    rows = g.query(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) RETURN c.id, d.id"
    ).result_set
    return {chunk: doc for chunk, doc in rows}


def strip_prefix(document_id: str) -> str:
    """'erb:github:dsid_x' -> 'dsid_x'."""
    return document_id.rsplit(":", 1)[-1] if document_id else ""


def quote_first_candidates() -> list[dict]:
    g = GraphRetriever(graph_name=QUOTE_FIRST_GRAPH).connect()
    rows = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "RETURN s.id, s.name, s.type, r.rel_type, t.id, t.name, t.type, "
        "r.source_quote, r.quote_chunk_id, r.quote_start, r.quote_end"
    ).result_set
    chunk_to_doc = chunk_document_map(QUOTE_FIRST_GRAPH)

    out = []
    for (sid, sname, stype, predicate, tid, tname, ttype,
         quote, chunk_id, start, end) in rows:
        document_id = strip_prefix(chunk_to_doc.get(chunk_id, ""))
        out.append({
            "candidate_id": stable_id(
                "cq", chunk_id or "", sid or "", predicate or "", tid or ""),
            "arm": "quote_first",
            "unit": "occurrence",
            "document_id": document_id,
            "chunk_id": chunk_id,
            "subject_id": sid, "subject": sname, "subject_type": stype,
            "predicate": predicate,
            "object_id": tid, "object": tname, "object_type": ttype,
            "quote": quote or "", "quote_start": start, "quote_end": end,
            "has_quote": bool(quote),
        })
    return out


def default_candidates() -> list[dict]:
    g = GraphRetriever(graph_name=DEFAULT_GRAPH).connect()
    rows = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "OPTIONAL MATCH (s)-[:MENTIONED_IN]->(c:Chunk)<-[:MENTIONED_IN]-(t) "
        "RETURN s.id, s.name, s.type, r.rel_type, t.id, t.name, t.type, "
        "r.fact, collect(DISTINCT c.id)[0..3]"
    ).result_set
    chunk_to_doc = chunk_document_map(DEFAULT_GRAPH)

    out = []
    for (sid, sname, stype, predicate, tid, tname, ttype,
         fact, chunk_ids) in rows:
        chunk_ids = [c for c in (chunk_ids or []) if c]
        document_id = strip_prefix(
            chunk_to_doc.get(chunk_ids[0], "") if chunk_ids else "")
        out.append({
            "candidate_id": stable_id(
                "cd", sid or "", predicate or "", tid or ""),
            "arm": "sdk_default",
            "unit": "merged_edge",
            "document_id": document_id,
            "chunk_id": chunk_ids[0] if chunk_ids else None,
            "shared_chunk_ids": chunk_ids,
            "subject_id": sid, "subject": sname, "subject_type": stype,
            "predicate": predicate,
            "object_id": tid, "object": tname, "object_type": ttype,
            # The default extractor records no quote. 'fact' is model
            # prose and must never be presented as source evidence.
            "quote": "", "generated_fact": fact or "",
            "has_quote": False,
        })
    return out


def source_derived_candidates(corpus, doc_ids, captured_spans) -> list[dict]:
    """Dependency sentences in the source, flagged if nothing captured them.

    ``captured_spans`` holds the quotes both arms produced. A source
    sentence is counted as captured when an extracted quote overlaps
    it textually -- a deliberately lenient test, so 'missed' means
    clearly missed.
    """
    out = []
    for doc_id in doc_ids:
        document = corpus[doc_id]
        text = document["content"]
        captured = captured_spans.get(doc_id, [])
        cursor = 0
        for separator in list(SENTENCE_SPLIT.finditer(text)) + [None]:
            end_at = separator.start() if separator else len(text)
            piece = text[cursor:end_at]
            cursor = separator.end() if separator else len(text)
            sentence = piece.strip()
            if not (40 <= len(sentence) <= 320):
                continue
            if not SOURCE_DEPENDENCY_CUE.search(sentence):
                continue
            overlap = any(
                quote and (quote in sentence or sentence in quote)
                for quote in captured)
            start = text.find(sentence)
            out.append({
                "candidate_id": stable_id("cs", doc_id, sentence[:80]),
                "arm": "source_derived",
                "unit": "source_sentence",
                "document_id": doc_id,
                "source_type": document["source_type"],
                "chunk_id": None,
                "char_start": start,
                "char_end": start + len(sentence) if start >= 0 else -1,
                "quote": sentence,
                "has_quote": True,
                "captured_by_an_extractor": overlap,
                "subject": None, "predicate": None, "object": None,
                "note": ("A reviewer must decide whether this states a "
                         "technical dependency and between which entities. "
                         "Cue match alone asserts nothing."),
            })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    corpus = load_corpus()
    doc_ids = evaluated_doc_ids()

    quote_first = quote_first_candidates()
    default = default_candidates()

    captured: dict[str, list[str]] = {}
    for row in quote_first:
        if row["document_id"] and row["quote"]:
            captured.setdefault(row["document_id"], []).append(row["quote"])
    source_rows = source_derived_candidates(corpus, doc_ids, captured)

    missed = [r for r in source_rows if not r["captured_by_an_extractor"]]

    summary = {
        "phase": "G2.3.1",
        "step": "B1 - candidate universe",
        "built_at": date.today().isoformat(),
        "evaluated_documents": doc_ids,
        "document_count": len(doc_ids),
        "source_of_extractor_rows": (
            "Read back from the pilot graphs. compare_extractors.py did "
            "not persist per-row candidates, so the graphs are the "
            "authoritative record. Occurrences whose quote failed the "
            "exactness check produced no edge and are therefore NOT "
            "recoverable: the quote-first arm reported 68 occurrences "
            "and 66 edges, so 2 invalid-quote occurrences are absent "
            "from this universe."),
        "counts": {
            "quote_first_occurrences_recovered": len(quote_first),
            "sdk_default_merged_edges": len(default),
            "source_derived_sentences": len(source_rows),
            "source_sentences_not_captured_by_quote_first": len(missed),
        },
        "quote_first_predicates": dict(
            Counter(r["predicate"] for r in quote_first)),
        "sdk_default_predicates": dict(
            Counter(r["predicate"] for r in default)),
        "per_document": {
            doc_id: {
                "quote_first": sum(
                    1 for r in quote_first if r["document_id"] == doc_id),
                "sdk_default": sum(
                    1 for r in default if r["document_id"] == doc_id),
                "source_sentences": sum(
                    1 for r in source_rows if r["document_id"] == doc_id),
                "source_sentences_missed": sum(
                    1 for r in missed if r["document_id"] == doc_id),
            } for doc_id in doc_ids
        },
        "units_are_not_comparable": (
            "quote_first rows are occurrences; sdk_default rows are "
            "merged edges; source_derived rows are sentences. Three "
            "different denominators."),
        "candidates": quote_first + default + source_rows,
    }

    printable = {k: v for k, v in summary.items() if k != "candidates"}
    print(json.dumps(printable, indent=2))

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
