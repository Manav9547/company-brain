"""Phase G2 pilot: build evidence from fixtures, persist, re-read, grade.

Writes only to ``CompanyBrainPhaseG2``. Protected graph counts are
recorded before and after and compared.

Durability note: the FalkorDB container runs with no volume mounted
(``docker inspect`` reports ``Mounts: []``). Recreating the container
would destroy ``CompanyBrainBenchmark`` and ``CompanyBrainSmokeTest``,
so this script does not restart it. Instead it forces an RDB save,
confirms the save timestamp advanced, and re-reads every record from a
separate OS process, which proves the data is in the server and
survives serialisation rather than sitting in a client cache.

    python scripts/evaluate_g2_evidence.py
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from relationship_evidence import EvidenceStatus, build_evidence  # noqa: E402
from relationship_evidence_store import G2_GRAPH, EvidenceStore  # noqa: E402

LEDGER = PROJECT_ROOT / "reports" / "phase-g2-evidence-ledger.jsonl"
SUMMARY = PROJECT_ROOT / "reports" / "phase-g2-evaluation.json"

DOC = "g2_pilot_doc"
E_INDEXER = "g2p_indexer__service"
E_ORIGIN = "g2p_origin_mapper__service"
E_CHECKOUT = "g2p_checkout__service"
E_PAYMENTS = "g2p_payments__service"
E_REDWOOD = "g2p_redwood_inference__team"
E_MARKET = "g2p_aws_marketplace__service"

# Controlled fixtures. Each chunk is real prose of the shape the
# benchmark corpus contains; the adversarial ones reproduce defects
# measured in Phase G rather than inventing new ones.
CHUNKS = {
    "g2p_chunk_release": (
        "Release notes for the indexer rollout. "
        "The Indexer depends on Origin Mapper for origin persistence. "
        "Files/areas changed: private-installer/cmd/indexer: indexer "
        "changed to call origin-mapper and persist origins into index JSON."
    ),
    "g2p_chunk_arch": (
        "Architecture overview. The Indexer depends on Origin Mapper to "
        "resolve artifact origins during index generation."
    ),
    "g2p_chunk_negation": (
        "Migration notes. Checkout Service does not depend on Payments "
        "API; settlement moved to the ledger service last quarter."
    ),
    "g2p_chunk_modal": (
        "Design proposal. Checkout Service may depend on Payments API if "
        "the settlement path is consolidated."
    ),
    "g2p_chunk_procurement": (
        "Procurement summary. Redwood Inference was procured via AWS "
        "Marketplace under a private offer."
    ),
    "g2p_chunk_cooccur": (
        "Attendees included the Platform team. Separately, the SREs "
        "reviewed the rollout checklist and signed off."
    ),
}

ENTITIES = {
    E_INDEXER: ("Indexer", "Service"),
    E_ORIGIN: ("Origin Mapper", "Service"),
    E_CHECKOUT: ("Checkout Service", "Service"),
    E_PAYMENTS: ("Payments API", "Service"),
    E_REDWOOD: ("Redwood Inference", "Team"),
    E_MARKET: ("AWS Marketplace", "Service"),
}

# Cross-type ambiguity carried over from the benchmark graph.
AMBIGUOUS = frozenset({"Redwood Inference"})

# (case, chunk, quote, subject, object, predicate, expectation)
CASES = [
    ("positive_explicit_dependency", "g2p_chunk_release",
     "The Indexer depends on Origin Mapper for origin persistence.",
     E_INDEXER, E_ORIGIN, "DEPENDS_ON", True),
    ("positive_second_occurrence", "g2p_chunk_arch",
     "The Indexer depends on Origin Mapper to resolve artifact origins "
     "during index generation.",
     E_INDEXER, E_ORIGIN, "DEPENDS_ON", True),
    ("negative_path_prefix_subject", "g2p_chunk_release",
     "private-installer/cmd/indexer: indexer changed to call "
     "origin-mapper and persist origins into index JSON.",
     E_INDEXER, E_ORIGIN, "DEPENDS_ON", False),
    ("negative_reversed_direction", "g2p_chunk_release",
     "The Indexer depends on Origin Mapper for origin persistence.",
     E_ORIGIN, E_INDEXER, "DEPENDS_ON", False),
    ("negative_negation", "g2p_chunk_negation",
     "Checkout Service does not depend on Payments API; settlement moved "
     "to the ledger service last quarter.",
     E_CHECKOUT, E_PAYMENTS, "DEPENDS_ON", False),
    ("negative_hypothetical", "g2p_chunk_modal",
     "Checkout Service may depend on Payments API if the settlement path "
     "is consolidated.",
     E_CHECKOUT, E_PAYMENTS, "DEPENDS_ON", False),
    ("negative_procurement_predicate", "g2p_chunk_procurement",
     "Redwood Inference was procured via AWS Marketplace under a private "
     "offer.",
     E_REDWOOD, E_MARKET, "PROCURED_VIA", False),
    ("negative_procurement_as_dependency", "g2p_chunk_procurement",
     "Redwood Inference was procured via AWS Marketplace under a private "
     "offer.",
     E_REDWOOD, E_MARKET, "DEPENDS_ON", False),
    ("negative_unrelated_cooccurrence", "g2p_chunk_cooccur",
     "Attendees included the Platform team. Separately, the SREs reviewed "
     "the rollout checklist and signed off.",
     E_CHECKOUT, E_PAYMENTS, "DEPENDS_ON", False),
    ("negative_quote_not_in_chunk", "g2p_chunk_arch",
     "The Indexer depends on the Payments API for settlement.",
     E_INDEXER, E_PAYMENTS, "DEPENDS_ON", False),
    ("negative_missing_quote", "g2p_chunk_arch",
     "", E_INDEXER, E_ORIGIN, "DEPENDS_ON", False),
    ("negative_unknown_predicate", "g2p_chunk_arch",
     "The Indexer depends on Origin Mapper to resolve artifact origins "
     "during index generation.",
     E_INDEXER, E_ORIGIN, "SOMEHOW_RELATES", False),
]


def seed(store: EvidenceStore) -> None:
    g = store.connect()
    g.query("MERGE (d:Document {id: $doc}) SET d.path = $path",
            {"doc": DOC, "path": "fixtures/phase-g2-pilot"})
    for index, (chunk_id, text) in enumerate(CHUNKS.items()):
        g.query(
            "MATCH (d:Document {id: $doc}) "
            "MERGE (c:Chunk {id: $cid}) SET c.text = $text, c.index = $i "
            "MERGE (d)-[:PART_OF]->(c)",
            {"doc": DOC, "cid": chunk_id, "text": text, "i": index})
    for entity_id, (name, etype) in ENTITIES.items():
        g.query(
            "MERGE (e:__Entity__ {id: $id}) SET e.name = $name, e.type = $t",
            {"id": entity_id, "name": name, "t": etype})


def protected_snapshot() -> dict:
    from retrieval import GraphRetriever
    out = {}
    for name in ("CompanyBrainSmokeTest", "CompanyBrainBenchmark"):
        g = GraphRetriever(graph_name=name).connect()
        out[name] = {
            "nodes": g.query("MATCH (n) RETURN count(n)").result_set[0][0],
            "edges": g.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
            "relates": g.query(
                "MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
        }
    return out


CROSS_PROCESS_READER = """
import json, sys
sys.path.insert(0, r"{scripts}")
from relationship_evidence_store import EvidenceStore
store = EvidenceStore("{graph}")
rows = sorted(store.all_evidence(), key=lambda r: r.get("evidence_id", ""))
print(json.dumps([{{k: str(v) for k, v in r.items()}} for r in rows],
                 sort_keys=True))
"""


def read_in_fresh_process() -> list:
    """Re-read every record from a separate OS process.

    A value returned by the same client that wrote it proves nothing
    about persistence; this does.
    """
    code = CROSS_PROCESS_READER.format(
        scripts=str(PROJECT_ROOT / "scripts"), graph=G2_GRAPH)
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"cross-process read failed: {result.stderr[:400]}")
    return json.loads(result.stdout)


def force_save(cfg) -> dict:
    """Force an RDB save and confirm the timestamp advanced."""
    import redis
    client = redis.Redis(host=cfg.falkordb_host, port=cfg.falkordb_port)
    before = client.lastsave()
    try:
        client.bgsave()
    except redis.ResponseError as exc:
        return {"attempted": True, "ok": False, "detail": str(exc)[:200]}
    for _ in range(40):
        time.sleep(0.25)
        if client.lastsave() > before:
            return {"attempted": True, "ok": True,
                    "lastsave_advanced": True}
    return {"attempted": True, "ok": False,
            "detail": "lastsave did not advance within 10s"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true",
                        help="do not reset the G2 graph first")
    args = parser.parse_args()

    cfg = load_config()
    before_protected = protected_snapshot()

    store = EvidenceStore(G2_GRAPH)
    if not args.keep:
        store.reset()
    seed(store)

    records, results = [], []
    for name, chunk_id, quote, subject, obj, predicate, expected in CASES:
        s_name, s_type = ENTITIES[subject]
        o_name, o_type = ENTITIES[obj]
        record = build_evidence(
            chunk_id=chunk_id, chunk_text=CHUNKS[chunk_id], document_id=DOC,
            quote=quote, subject_id=subject, subject_name=s_name,
            subject_type=s_type, object_id=obj, object_name=o_name,
            object_type=o_type, predicate=predicate,
            ambiguous_names=AMBIGUOUS, extraction_model="fixture")
        write = store.write(record)
        records.append(record)
        actual = record.strong_impact_eligible
        results.append({
            "case": name, "expected_strong_impact": expected,
            "actual_strong_impact": actual, "matches": actual == expected,
            "evidence_id": record.evidence_id,
            "quote_status": record.quote_status,
            "verification_status": record.verification_status,
            "endpoint_binding_status": record.endpoint_binding_status,
            "predicate_support_status": record.predicate_support_status,
            "direction_status": record.direction_status,
            "entity_identity_status": record.entity_identity_status,
            "fully_linked": write["fully_linked"],
        })

    # Idempotency: write everything a second time unchanged.
    count_once = store.count()
    for record in records:
        store.write(record)
    count_twice = store.count()

    save = force_save(cfg)
    in_graph = {r["evidence_id"]: r for r in store.all_evidence()}
    reloaded = {r["evidence_id"]: r for r in read_in_fresh_process()}

    # Split the honest failure from the intended one: a record marked
    # quote_status=invalid is *supposed* to have a quote absent from
    # its chunk. Only a record claiming a valid quote that is not in
    # the chunk is a defect.
    provenance = store.complete_provenance()
    quote_mismatches, correctly_rejected = [], []
    for row in provenance:
        if row["source_quote"] and row["source_quote"] in row["chunk_text"]:
            continue
        stored = store.read(row["evidence_id"]) or {}
        if str(stored.get("quote_status")) == "valid":
            quote_mismatches.append(row["evidence_id"])
        else:
            correctly_rejected.append(row["evidence_id"])

    after_protected = protected_snapshot()

    summary = {
        "phase": "G2",
        "evaluated_at": date.today().isoformat(),
        "graph": G2_GRAPH,
        "method": (
            "Deterministic fixtures, not live LLM extraction. Each case is "
            "built through build_evidence(), written through the evidence "
            "store, then re-read from a separate OS process."),
        "cases_total": len(results),
        "cases_matching_expectation": sum(1 for r in results if r["matches"]),
        "cases_mismatched": [r["case"] for r in results if not r["matches"]],
        "strong_impact_eligible": sum(
            1 for r in results if r["actual_strong_impact"]),
        "false_strong_rate": {
            "unsupported_cases": sum(
                1 for r in results if not r["expected_strong_impact"]),
            "admitted_to_strong_impact": sum(
                1 for r in results
                if not r["expected_strong_impact"] and r["actual_strong_impact"]),
        },
        "quote_exactness": {
            "records_with_complete_provenance": len(provenance),
            "claimed_valid_but_not_in_chunk": len(quote_mismatches),
            "correctly_marked_invalid_or_missing": len(correctly_rejected),
        },
        "multiplicity": {
            "evidence_for_indexer_origin_pair": len(
                store.evidence_for_pair(E_INDEXER, E_ORIGIN)),
        },
        "idempotency": {
            "after_first_write": count_once,
            "after_identical_rewrite": count_twice,
            "stable": count_once == count_twice,
        },
        "persistence": {
            "rdb_save": save,
            "records_in_graph": len(in_graph),
            "records_read_in_fresh_process": len(reloaded),
            "identical_across_processes": sorted(in_graph) == sorted(reloaded),
            "quotes_identical_across_processes": all(
                str(in_graph[k]["source_quote"]) == reloaded[k]["source_quote"]
                for k in in_graph if k in reloaded),
            "container_restart_performed": False,
            "container_restart_note": (
                "The FalkorDB container has no volume mounted "
                "(docker inspect Mounts: []), so recreating it would "
                "destroy the protected graphs. A restart was deliberately "
                "not performed."),
        },
        "protected_graphs": {
            "before": before_protected, "after": after_protected,
            "unchanged": before_protected == after_protected,
        },
        "statuses": {
            status.value: sum(
                1 for r in records if r.verification_status == status.value)
            for status in EvidenceStatus
        },
        "caveats": [
            "Fixtures are controlled text, not live LLM extraction, so "
            "these results measure the evidence model and store, not "
            "extraction quality.",
            "A tiny pilot cannot support an accuracy claim.",
            "No record is human-reviewed; every status is machine-produced.",
        ],
        "cases": results,
    }

    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record.to_dict()) + "\n")
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(json.dumps({k: v for k, v in summary.items() if k != "cases"},
                     indent=2))
    print("\nper-case:")
    for row in results:
        flag = "ok " if row["matches"] else "MISMATCH"
        print(f"  {flag} {row['case']:38s} "
              f"eligible={str(row['actual_strong_impact']):5s} "
              f"{row['verification_status']}")
    print(f"\nledger:  {LEDGER}\nsummary: {SUMMARY}")
    return 0 if not summary["cases_mismatched"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
