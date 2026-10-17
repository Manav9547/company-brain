"""Measure impact traversal under the current and a conservative policy.

Measurement only. Nothing is deleted, rewritten, or promoted; the
conservative policy is applied as a post-filter over the same traversal
results, so the graph is never touched.

Three policies:

``current``
    Every dependency-predicate edge is traversable. What the API does
    today.

``conservative``
    Only edges whose evidence passes the endpoint-binding check -- a
    sentence naming both endpoints. **This is a candidate subset, not a
    verified truth set.** The check establishes neither the predicate,
    the direction, nor that the mention refers to this entity rather
    than a same-named one.

``human_reviewed``
    Only edges with a recorded human review in the review ledger. This
    set is currently empty, and the script says so rather than
    pretending otherwise.

    python scripts/compare_impact_policies.py
    python scripts/compare_impact_policies.py --json reports/impact-policy-comparison.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from investigation import InvestigationService  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

LEDGER = Path(__file__).resolve().parent.parent / "reports" / "dependency_binding_review.jsonl"

QUESTIONS = [
    "What depends on Redwood API?",
    "What depends on Hosted?",
    "What is impacted by Support?",
    "What depends on Redwood Inference Service?",
    "What depends on AWS Marketplace?",
]

POLICIES = ("current", "conservative", "human_reviewed")


def flagged_edge_ids() -> set[str]:
    """Edge ids the Day 4 audit flagged as not endpoint-bound."""
    if not LEDGER.exists():
        return set()
    return {
        json.loads(line)["edge_id"]
        for line in LEDGER.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def human_reviewed_edge_ids() -> set[str]:
    """Edges with a recorded human decision.

    An outcome of ``plausible_needs_human_review`` is explicitly *not*
    a review; it records that one is still needed.
    """
    if not LEDGER.exists():
        return set()
    reviewed = set()
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("manual_review_outcome") == "confirmed_source_supported":
            reviewed.add(record["edge_id"])
    return reviewed


def edge_key(rel: dict) -> str:
    return f"{rel['source']['id']}|{rel['rel_type']}|{rel['target']['id']}"


def evaluate(body: dict, policy: str, flagged: set[str], reviewed: set[str]) -> dict:
    """Score one answer under one policy. No mutation."""
    kept, dropped = [], []
    for path in body["impact_paths"]:
        if not path["supports_impact_claim"]:
            continue
        keys = [edge_key(r) for r in path["relationships"]]
        if policy == "current":
            admit = True
        elif policy == "conservative":
            admit = all(
                r.get("evidence_shows_relationship") for r in path["relationships"]
            )
        else:
            admit = bool(keys) and all(k in reviewed for k in keys)
        (kept if admit else dropped).append((path, keys))

    return {
        "paths_returned": len(kept),
        "paths_dropped": len(dropped),
        "multi_hop_paths": sum(1 for p, _ in kept if p["hops"] >= 2),
        "chain_paths": sum(1 for p, _ in kept if p["path_shape"] == "chain"),
        "paths_using_flagged_edges": sum(
            1 for _, keys in kept if any(k in flagged for k in keys)
        ),
        "edges_used": len({k for _, keys in kept for k in keys}),
        "fully_evidenced_paths": sum(1 for p, _ in kept if p.get("fully_evidenced")),
        "endpoints": sorted({p["endpoint"]["name"] for p, _ in kept if p["endpoint"]}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--hops", type=int, default=2)
    args = parser.parse_args()

    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        print(f"FAIL - {exc}")
        return 1
    service = InvestigationService(api)

    flagged = flagged_edge_ids()
    reviewed = human_reviewed_edge_ids()

    print("=" * 74)
    print("Impact traversal: current vs conservative policy")
    print("=" * 74)
    print(f"\nflagged edges in ledger        {len(flagged)}")
    print(f"edges with a recorded review   {len(reviewed)}")
    if not reviewed:
        print("  -> the human_reviewed policy admits nothing. That is a fact")
        print("     about the review backlog, not a property of the graph.")
    print(
        "\nNote: passing the endpoint-binding check is NOT semantic\n"
        "verification. It does not establish predicate, direction, or\n"
        "entity identity."
    )

    results = []
    for question in QUESTIONS:
        body = service.investigate(question, mode="impact", hops=args.hops,
                                   max_results=25)
        row = {"question": question,
               "resolved": (body.get("resolved_entity") or {}).get("name"),
               "ambiguous": len(body.get("ambiguities", []))}
        for policy in POLICIES:
            row[policy] = evaluate(body, policy, flagged, reviewed)
        results.append(row)

    print("\n" + "-" * 74)
    header = f"{'question':44}{'current':>9}{'conserv.':>10}{'reviewed':>10}"
    print(header)
    print("-" * 74)
    for row in results:
        label = (row["question"][:42] + "..") if len(row["question"]) > 44 else row["question"]
        print(
            f"{label:44}"
            f"{row['current']['paths_returned']:>9}"
            f"{row['conservative']['paths_returned']:>10}"
            f"{row['human_reviewed']['paths_returned']:>10}"
        )

    totals = {
        policy: {
            key: sum(r[policy][key] for r in results)
            for key in ("paths_returned", "multi_hop_paths", "chain_paths",
                        "paths_using_flagged_edges", "edges_used",
                        "fully_evidenced_paths")
        }
        for policy in POLICIES
    }

    print("\n" + "=" * 74)
    print("Totals across all questions")
    print("=" * 74)
    print(f"{'metric':36}{'current':>12}{'conservative':>14}{'reviewed':>11}")
    print("-" * 74)
    for key in ("paths_returned", "multi_hop_paths", "chain_paths",
                "fully_evidenced_paths", "paths_using_flagged_edges",
                "edges_used"):
        print(
            f"{key:36}{totals['current'][key]:>12}"
            f"{totals['conservative'][key]:>14}{totals['human_reviewed'][key]:>11}"
        )

    current_total = totals["current"]["paths_returned"]
    conservative_total = totals["conservative"]["paths_returned"]
    lost = current_total - conservative_total
    print("\nCoverage change")
    print(f"  paths lost under the conservative policy: {lost}"
          f" of {current_total}"
          + (f"  ({100 * lost / current_total:.0f}%)" if current_total else ""))
    print(f"  multi-hop paths surviving               : "
          f"{totals['conservative']['multi_hop_paths']}")
    if conservative_total == 0:
        print("\n  The conservative policy leaves no paths at all. Reporting")
        print("  that result rather than loosening the policy to avoid it.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {"per_question": results, "totals": totals,
                 "flagged_edges": len(flagged),
                 "human_reviewed_edges": len(reviewed)},
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nWritten to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
