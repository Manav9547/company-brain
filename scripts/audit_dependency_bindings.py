"""Audit every dependency edge the sentence-level verifier flagged.

Day 3 checked 45 dependency-predicate edges with `verify_binding()`:
12 passed, 33 were flagged `entities_not_co_located`. **That is a
heuristic failure, not proof an edge is false.** A real relation can be
missed because of aliases, pronouns, headings, bullets, or a reference
spread across sentences.

This produces one ledger record per flagged edge with the evidence
needed to judge it, and assigns exactly one outcome:

    confirmed_source_supported    the cited text asserts this exact
                                  subject-predicate-object relation
    confirmed_false_or_misbound   the source disproves it
    plausible_needs_human_review  not decidable from deterministic
                                  checks; a person must read it
    unverifiable_missing_source   the source text cannot be recovered

Deliberately conservative. Nothing is promoted to source-supported by
a verifier pass alone, nothing is deleted, and the default outcome is
`plausible_needs_human_review` rather than a guess. The goal is an
honest classification, not 33 green ticks.

    python scripts/audit_dependency_bindings.py
    python scripts/audit_dependency_bindings.py --out reports/dependency_binding_review.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402
from content_retrieval import find_heading  # noqa: E402
from evidence import (  # noqa: E402
    DEPENDENCY_PREDICATES,
    BindingVerdict,
    verify_binding,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "reports" / "dependency_binding_review.jsonl"

OUTCOMES = (
    "confirmed_source_supported",
    "confirmed_false_or_misbound",
    "plausible_needs_human_review",
    "unverifiable_missing_source",
)

# The SDK writes the fact as "(Subject, PREDICATE, Object): sentence".
# Parsing it back gives the triple the extractor *believed* it wrote,
# which can be compared with the triple the graph actually holds.
_FACT_TRIPLE = re.compile(r"^\(([^,]+),\s*([A-Z_]+),\s*(.+?)\):\s*(.*)$", re.DOTALL)

MAX_PASSAGE_CHARS = 600


def parse_fact(fact: str | None):
    """(subject, predicate, object, sentence) as written on the edge."""
    if not fact:
        return None
    match = _FACT_TRIPLE.match(fact.strip())
    if not match:
        return None
    return tuple(part.strip() for part in match.groups())


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().casefold()


def best_passage(chunks: list[tuple[str, str]], *names) -> tuple[str, str | None, str | None]:
    """Shortest chunk window containing any of `names`.

    Returns (excerpt, chunk_id, locator). The excerpt is sliced from
    the stored text and verified to be a literal substring; nothing is
    paraphrased or generated.
    """
    for chunk_id, text in chunks:
        if not text:
            continue
        lowered = text.casefold()
        positions = [
            lowered.find(name.casefold())
            for name in names
            if name and name.casefold() in lowered
        ]
        if not positions:
            continue
        start = max(0, min(positions) - 200)
        end = min(len(text), max(positions) + 400)
        excerpt = text[start:end]
        if excerpt not in text:  # defensive; slicing cannot normally fail
            continue
        return excerpt[:MAX_PASSAGE_CHARS], chunk_id, find_heading(text, start)
    return "", None, None



def proximity_signal(texts, source_name: str, target_name: str) -> dict:
    """How close the two names get, short of one sentence.

    A flat list of 33 "needs review" items is not actionable. Distance
    is a weak signal, but it orders the queue: names in the same
    paragraph are far more likely to be genuinely related than names in
    different sections of a long runbook.
    """
    best = None
    same_paragraph = False
    for text in texts:
        lowered = text.casefold()
        source_positions = [
            m.start() for m in re.finditer(re.escape(source_name.casefold()), lowered)
        ]
        target_positions = [
            m.start() for m in re.finditer(re.escape(target_name.casefold()), lowered)
        ]
        if not source_positions or not target_positions:
            continue
        for a in source_positions:
            for b in target_positions:
                distance = abs(a - b)
                if best is None or distance < best:
                    best = distance
                low, high = (a, b) if a < b else (b, a)
                if chr(10)*2 not in text[low:high]:
                    same_paragraph = True
    return {
        "min_char_distance": best,
        "same_paragraph": same_paragraph,
    }


def review_priority(record: dict) -> str:
    """Order the human-review queue. Not a verdict."""
    if record["warnings"]:
        return "high"
    proximity = record.get("proximity") or {}
    if proximity.get("same_paragraph"):
        return "low"
    distance = proximity.get("min_char_distance")
    if distance is not None and distance < 800:
        return "medium"
    return "high"


def classify_edge(api: GraphRetriever, record: dict, chunks, ambiguous_names) -> dict:
    """Assign one outcome, with a rationale, from deterministic checks."""
    source_name = record["subject"]["name"]
    target_name = record["object"]["name"]
    texts = [text for _, text in chunks if text]

    # -- no recoverable source ----------------------------------------
    if not texts:
        record.update(
            manual_review_outcome="unverifiable_missing_source",
            rationale=(
                "No chunk text is reachable from either endpoint, so the "
                "claim cannot be checked against any source."
            ),
            proposed_action="leave in place; flag as uncitable",
            human_review_required=True,
        )
        return record

    joined = " ".join(texts).casefold()
    source_present = source_name.casefold() in joined
    target_present = target_name.casefold() in joined

    # -- the extractor's own triple disagrees with the graph edge -----
    parsed = parse_fact(record["fact"])
    if parsed:
        fact_subject, fact_predicate, fact_object, _ = parsed
        record["fact_triple"] = {
            "subject": fact_subject,
            "predicate": fact_predicate,
            "object": fact_object,
        }
        subject_matches = _norm(fact_subject) == _norm(source_name)
        object_matches = _norm(fact_object) == _norm(target_name)
        if _norm(fact_subject) == _norm(target_name) and _norm(fact_object) == _norm(
            source_name
        ):
            record.update(
                manual_review_outcome="confirmed_false_or_misbound",
                rationale=(
                    f"Direction is inverted. The fact states "
                    f"({fact_subject}, {fact_predicate}, {fact_object}) but the "
                    f"edge runs {source_name} -> {target_name}."
                ),
                proposed_action="propose reversing the edge direction",
                human_review_required=True,
            )
            return record
        if not subject_matches or not object_matches:
            record["warnings"].append(
                "the fact's own triple does not match the edge endpoints "
                f"(fact: {fact_subject} / {fact_object})"
            )

    # -- an endpoint the document never mentions ----------------------
    missing = [
        name
        for name, present in ((source_name, source_present), (target_name, target_present))
        if not present
    ]
    if missing:
        record.update(
            manual_review_outcome="confirmed_false_or_misbound",
            rationale=(
                f"{', '.join(repr(n) for n in missing)} does not appear in any "
                "chunk reachable from this relationship, so the cited source "
                "cannot support it."
            ),
            proposed_action="propose quarantining the edge as unsupported",
            human_review_required=True,
        )
        return record

    # -- same-sentence support (recheck, with both endpoints' chunks) --
    check = verify_binding(source_name, target_name, texts)
    if check.verdict is BindingVerdict.SUPPORTS_BINDING:
        record.update(
            manual_review_outcome="plausible_needs_human_review",
            rationale=(
                "A sentence containing both entities was found on recheck. "
                "Co-location raises confidence but does not prove the "
                "predicate, so this is not promoted automatically."
            ),
            supporting_sentence=check.supporting_sentence,
            proposed_action=(
                "human review: confirm the predicate, then optionally mark "
                "source_supported"
            ),
            human_review_required=True,
        )
        return record

    # -- both present, never co-located -------------------------------
    ambiguity = [n for n in (source_name, target_name) if n in ambiguous_names]
    rationale = (
        "Both entities appear in the cited text but never in one sentence. "
        "That is consistent with a real relation stated across sentences, a "
        "heading, or a bullet list, and equally consistent with the "
        "extractor joining two unrelated mentions. Deterministic checks "
        "cannot separate those cases."
    )
    if ambiguity:
        rationale += (
            f" Additionally {', '.join(repr(n) for n in ambiguity)} is "
            "cross-type ambiguous, so the mention found may belong to a "
            "different entity of the same name."
        )
        record["warnings"].append(
            f"cross-type ambiguous name(s): {ambiguity}"
        )

    record.update(
        manual_review_outcome="plausible_needs_human_review",
        rationale=rationale,
        proposed_action="human review of the cited passage",
        human_review_required=True,
    )
    return record


def build_ledger(api: GraphRetriever) -> list[dict]:
    graph = api.connect()
    ambiguous_names = {entry["name"] for entry in api.ambiguities()}

    rows = graph.query(
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "WHERE r.rel_type IN $types "
        "RETURN a.id, a.name, a.type, a.spans, r.rel_type, r.fact, "
        "       b.id, b.name, b.type, b.spans "
        "ORDER BY a.name, r.rel_type, b.name",
        {"types": sorted(DEPENDENCY_PREDICATES)},
    ).result_set

    chunk_cache: dict[str, list[tuple[str, str]]] = {}

    def chunks_for(entity_id: str):
        if entity_id not in chunk_cache:
            chunk_cache[entity_id] = [
                (row[0], row[1])
                for row in api._run(
                    "chunk_texts_for_entity", {"id": entity_id, "limit": 25}
                )
            ]
        return chunk_cache[entity_id]

    ledger = []
    for (
        src_id, src_name, src_type, src_spans,
        rel_type, fact,
        tgt_id, tgt_name, tgt_type, tgt_spans,
    ) in rows:
        source_chunks = chunks_for(src_id)
        target_chunks = [c for c in chunks_for(tgt_id) if c not in source_chunks]
        all_chunks = source_chunks + target_chunks

        # Reproduce Day 3's check exactly: GraphRetriever.verify_claim
        # reads the chunks of BOTH endpoints, not just the source. Using
        # only the source side yields 36 flagged rather than 33, because
        # 3 edges are supported by a sentence in the target's chunk.
        # Reconciled against the live graph:
        #     45 dependency edges
        #      9 pass on the source side alone
        #      3 more pass once the target's chunks are included  -> 12
        #     33 never co-located                                 -> this ledger
        day3_check = verify_binding(
            src_name, tgt_name, [text for _, text in all_chunks]
        )
        if day3_check.verdict is BindingVerdict.SUPPORTS_BINDING:
            continue  # one of the 12 that already passed

        passage, passage_chunk, locator = best_passage(
            all_chunks, src_name, tgt_name
        )
        documents = [
            row[0]
            for row in api._run("documents_for_entity", {"id": src_id})
            if row[0]
        ]
        meta = api.document_metadata()
        warnings: list[str] = []
        from retrieval import _is_grounded

        if not _is_grounded(src_spans):
            warnings.append(f"{src_name!r} is ungrounded (no span in any chunk)")
        if not _is_grounded(tgt_spans):
            warnings.append(f"{tgt_name!r} is ungrounded (no span in any chunk)")

        record = {
            "edge_id": f"{src_id}|{rel_type}|{tgt_id}",
            "subject": {"id": src_id, "name": src_name, "type": src_type},
            "object": {"id": tgt_id, "name": tgt_name, "type": tgt_type},
            "predicate": rel_type,
            "direction": f"{src_name} -> {tgt_name}",
            "physical_type": "RELATES",
            "document_ids": documents,
            "document_paths": [
                (meta.get(d) or {}).get("title") for d in documents
            ],
            "source_types": sorted(
                {(meta.get(d) or {}).get("source_type") for d in documents}
                - {None}
            ),
            "chunk_id": passage_chunk,
            "source_passage": passage,
            "passage_is_verbatim_excerpt": bool(passage),
            "source_locator": locator,
            "fact": fact,
            "warnings": warnings,
            "verifier_outcome": day3_check.verdict.value,
            "verifier_detail": day3_check.detail,
        }
        record["proximity"] = proximity_signal(
            [text for _, text in all_chunks], src_name, tgt_name
        )
        classified = classify_edge(api, record, all_chunks, ambiguous_names)
        classified["review_priority"] = review_priority(classified)
        ledger.append(classified)
    return ledger


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit flagged dependency edges.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    try:
        load_config()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        print(f"FAIL - {exc}")
        return 1

    print("=" * 70)
    print("Dependency binding audit")
    print("=" * 70)

    ledger = build_ledger(api)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as handle:
        for record in ledger:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    tally = Counter(r["manual_review_outcome"] for r in ledger)
    print(f"\nFlagged edges reviewed: {len(ledger)}")
    print(f"Ledger: {args.out}\n")
    for outcome in OUTCOMES:
        print(f"  {outcome:32} {tally.get(outcome, 0)}")

    print("\nExamples per outcome")
    print("-" * 70)
    for outcome in OUTCOMES:
        examples = [r for r in ledger if r["manual_review_outcome"] == outcome][:2]
        if not examples:
            continue
        print(f"\n{outcome}:")
        for record in examples:
            print(f"  {record['direction']}  [{record['predicate']}]")
            print(f"    {record['rationale'][:150]}")

    print()
    print("Human-review queue, by priority")
    print("-" * 70)
    priorities = Counter(r.get("review_priority") for r in ledger)
    for level in ("high", "medium", "low"):
        print(f"  {level:8} {priorities.get(level, 0)}")
    same_para = sum(
        1 for r in ledger if (r.get("proximity") or {}).get("same_paragraph")
    )
    print()
    print(f"  {same_para} of {len(ledger)} have both entities in one paragraph")

    needs_review = sum(1 for r in ledger if r["human_review_required"])
    print("\n" + "=" * 70)
    print(f"Human review still required: {needs_review}/{len(ledger)}")
    print("No edge was deleted, promoted, or modified by this script.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
