"""Offline evaluation: should CALLS be traversable for impact? Read-only.

Nothing here changes production. The impact allowlist stays
{DEPENDS_ON, PART_OF_SYSTEM, AFFECTS}; the variants below are
evaluated in memory against a frozen set of real edges.

The question is narrow. Phase 3 recovered the chain edge
"new step in release pipeline to call origin-mapper", but CALLS is
not traversable, so the chain cannot form. Adding CALLS would fix
that — and would also admit every other CALLS edge in the corpus,
which is the cost this measures.

Cases are the actual edges found in the experiment graphs, each with
its persisted quote, labelled by reading the source. Labels are
recorded here, separately from any system output.

    python scripts/evaluate_calls_policy.py --write
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from impact_type_gate import evaluate_gate  # noqa: E402
from relationship_validator import validate_with_fallback  # noqa: E402

OUT = PROJECT_ROOT / "reports" / "calls-policy-evaluation.json"

CURRENT_ALLOWLIST = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
WITH_CALLS = CURRENT_ALLOWLIST | {"CALLS"}

# Frozen evaluation set. Every row is a real edge read back from an
# experiment graph, with the quote the extractor persisted. The
# `valid_runtime_dependency` label is a judgement about the SOURCE,
# made before running any variant.
CASES = [
    # -- genuine component calls ------------------------------------
    {
        "id": "c1", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": True,
        "subject": "release pipeline", "subject_type": "Pipeline",
        "predicate": "CALLS",
        "object": "origin-mapper", "object_type": "Service",
        "quote": "new step in release pipeline to call origin-mapper",
        "kind": "build_time_call",
        "valid_dependency": True,
        "notes": "Explicit verb, both endpoints are components, present "
                 "change description. A build-time call: a change to "
                 "origin-mapper can break the release pipeline.",
    },
    {
        "id": "c2", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": True,
        "subject": "indexer", "subject_type": "Service",
        "predicate": "CALLS",
        "object": "origin-mapper", "object_type": "Service",
        "quote": "indexer changed to call origin-mapper and persist "
                 "origins into index JSON",
        "kind": "runtime_call",
        "valid_dependency": True,
        "notes": "Service to service, explicit verb, correct direction.",
    },
    # -- administrative / role-based, must not be admitted ----------
    {
        "id": "a1", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": True,
        "subject": "auditors", "subject_type": "Role",
        "predicate": "CALLS",
        "object": "artifact origins", "object_type": "Data",
        "quote": "auditors to query artifact origins during upgrades/rollbacks",
        "kind": "administrative_human_action",
        "valid_dependency": False,
        "notes": "KEY NEGATIVE. The verb is real and the validator "
                 "accepts it, but auditors are people and artifact "
                 "origins are data. No software change propagates here.",
    },
    {
        "id": "a2", "provenance": "corpus_graph", "graph": "CompanyBrainG23PilotPart3",
        "direction_supported": False,
        "subject": "Support", "subject_type": "Team",
        "predicate": "CALLS",
        "object": "escalation matrix", "object_type": "Record",
        "quote": "Page per escalation matrix (SRE vs Platform vs Runtime)",
        "kind": "administrative_process",
        "valid_dependency": False,
        "notes": "An escalation instruction. No call is asserted.",
    },
    {
        "id": "a3", "provenance": "corpus_graph", "graph": "CompanyBrainG23PilotPart3",
        "direction_supported": True,
        "subject": "Support", "subject_type": "Team",
        "predicate": "CALLS",
        "object": "P-level", "object_type": "Record",
        "quote": "Support assigns **P-level** in Jira.",
        "kind": "administrative_process",
        "valid_dependency": False,
        "notes": "The verb is 'assigns'. CALLS is simply the wrong "
                 "predicate for this sentence.",
    },
    {
        "id": "a4", "provenance": "corpus_graph", "graph": "CompanyBrainG23PilotPart3",
        "direction_supported": True,
        "subject": "Engineering/SRE", "subject_type": "Team",
        "predicate": "CALLS",
        "object": "Sev-level", "object_type": "Record",
        "quote": "Engineering/SRE assigns **Sev-level** when an incident "
                 "is declared",
        "kind": "administrative_process",
        "valid_dependency": False,
        "notes": "Same shape as a3, and the subject is a slash-joined "
                 "pair of two teams.",
    },
    # -- the second hop, currently RELATED_TO -----------------------
    {
        "id": "r1", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": None,
        "subject": "origin-mapper", "subject_type": "Service",
        "predicate": "RELATED_TO",
        "object": "buildkite", "object_type": "Platform",
        "quote": "initial service with buildkite and jenkins adapters",
        "kind": "generic_related_to",
        "valid_dependency": False,
        "notes": "The source DOES assert this dependency elsewhere "
                 "('merges build metadata across internal "
                 "buildkite/jenkins/job-run APIs'), but THIS edge is "
                 "bound to a commit-message fragment that only says an "
                 "adapter exists. Labelled invalid as bound. Promoting "
                 "it would complete the chain on evidence that does not "
                 "support it.",
    },
    {
        "id": "r2", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": True,
        "subject": "origin-mapper", "subject_type": "Service",
        "predicate": "RELATED_TO",
        "object": "job metadata APIs", "object_type": "Service",
        "quote": "minimal privileges for origin-mapper to query job "
                 "metadata APIs",
        "kind": "operational_permission",
        "valid_dependency": False,
        "notes": "A security-review checklist item about privilege "
                 "scoping. It implies the dependency without asserting "
                 "it, so it stays unverified.",
    },
    # -- hypothetical, must stay out --------------------------------
    {
        "id": "h1", "provenance": "corpus_graph", "graph": "CompanyBrainChainDemoV3",
        "direction_supported": True,
        "subject": "release pipeline", "subject_type": "Pipeline",
        "predicate": "AFFECTS",
        "object": "staging bucket", "object_type": "Component",
        "quote": "release pipeline will emit v2 indexes to a staging bucket",
        "kind": "hypothetical_future",
        "valid_dependency": False,
        "notes": "Future tense, describing the rollout plan. Both "
                 "endpoints are technical, so only the validator's "
                 "modality check stands between this and admission.",
    },
    # -- misleading entity mention, from the SYNTHETIC fixture ------
    {
        "id": "m1", "provenance": "fixture_graph",
        "graph": "CompanyBrainChainFixture",
        "direction_supported": False,
        "subject": "Checkout API", "subject_type": "Service",
        "predicate": "CALLS",
        "object": "Vault Keystore", "object_type": "Service",
        "quote": "checkout-api/cmd/reconciler: the nightly reconciler job "
                 "queries Vault Keystore for key rotation metadata.",
        "kind": "misleading_entity_mention",
        "valid_dependency": False,
        "notes": "The querying component is the reconciler job. "
                 "'checkout-api' is a directory prefix. Both endpoints "
                 "are Services, so the type gate cannot save this one - "
                 "only subject identification can.",
    },
    # -- negated and optional calls: no real-corpus instance exists,
    #    so these are explicitly synthetic validator probes. They are
    #    counted separately from corpus-derived cases.
    {
        "id": "x1", "provenance": "synthetic_probe", "graph": None,
        "direction_supported": True,
        "subject": "Checkout API", "subject_type": "Service",
        "predicate": "CALLS",
        "object": "Ledger Service", "object_type": "Service",
        "quote": "Checkout API does not call Ledger Service directly; "
                 "settlement is queued.",
        "kind": "negated_call",
        "valid_dependency": False,
        "notes": "No negated CALLS exists in the real corpus or the "
                 "fixture, so this probes the validator directly. A "
                 "denial must never be admitted.",
    },
    {
        "id": "x2", "provenance": "synthetic_probe", "graph": None,
        "direction_supported": True,
        "subject": "Checkout API", "subject_type": "Service",
        "predicate": "CALLS",
        "object": "Ledger Service", "object_type": "Service",
        "quote": "Checkout API may call Ledger Service once the new "
                 "settlement path ships.",
        "kind": "optional_or_hypothetical_call",
        "valid_dependency": False,
        "notes": "Optional/future call. Both endpoints technical, so "
                 "again only modality stands in the way.",
    },
]

VARIANTS = {
    "A_current": {
        "allowlist": CURRENT_ALLOWLIST, "type_gate": False,
        "description": "Production today: DEPENDS_ON, PART_OF_SYSTEM, "
                       "AFFECTS. CALLS is not traversable.",
    },
    "B_add_calls": {
        "allowlist": WITH_CALLS, "type_gate": False,
        "description": "Add CALLS, keeping every existing edge "
                       "verification and eligibility requirement.",
    },
    "C_calls_plus_type_gate": {
        "allowlist": WITH_CALLS, "type_gate": True,
        "description": "Add CALLS, and additionally require both "
                       "endpoints to be technical component types "
                       "(the offline component_anchored gate). Narrow "
                       "rather than a blanket promotion.",
    },
}


def admit(case: dict, variant: dict):
    """Would this edge be admitted under a variant?

    Returns (admitted, reason, verdict) so the caller can score
    direction against the label without re-running the validator.
    """
    if case["predicate"] not in variant["allowlist"]:
        return False, f"{case['predicate']} not in allowlist", None

    verdict = validate_with_fallback(
        source_name=case["subject"], target_name=case["object"],
        predicate=case["predicate"], sentence=case["quote"],
        source_type=case["subject_type"], target_type=case["object_type"],
    )
    if not verdict.eligible_for_strong_impact:
        return False, f"validator: {verdict.predicate_support_status}", verdict

    if variant["type_gate"]:
        gate = evaluate_gate("component_anchored", case["subject_type"],
                             case["object_type"])
        if not gate.passes:
            return False, f"type gate: {gate.reason[:60]}", verdict
    return True, "admitted", verdict


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    results = {}
    for name, variant in VARIANTS.items():
        rows, tp, fp, fn, direction_errors = [], 0, 0, 0, 0
        for case in CASES:
            admitted, reason, verdict = admit(case, variant)
            valid = case["valid_dependency"]
            if admitted and valid:
                outcome = "true_positive"; tp += 1
            elif admitted and not valid:
                outcome = "FALSE_POSITIVE"; fp += 1
            elif not admitted and valid:
                outcome = "false_negative"; fn += 1
            else:
                outcome = "true_negative"
            # A direction error is an edge the policy ADMITS while
            # reading the direction the opposite way to the label.
            # Rejected edges cannot mislead anyone about direction.
            says_as_stated = bool(
                verdict and verdict.direction_support_status == "as_stated")
            direction_error = bool(
                admitted and case.get("direction_supported") is False
                and says_as_stated)
            if direction_error:
                direction_errors += 1
            rows.append({"id": case["id"], "kind": case["kind"],
                         "provenance": case["provenance"],
                         "direction_label": case.get("direction_supported"),
                         "direction_validator": (
                             verdict.direction_support_status if verdict else None),
                         "direction_error": direction_error,
                         "edge": f"{case['subject']} -{case['predicate']}-> "
                                 f"{case['object']}",
                         "valid_dependency": valid, "admitted": admitted,
                         "reason": reason, "outcome": outcome})
        results[name] = {
            "description": variant["description"],
            "allowlist": sorted(variant["allowlist"]),
            "type_gate": variant["type_gate"],
            "valid_admitted": tp, "false_admitted": fp,
            "valid_rejected": fn,
            "direction_errors": direction_errors,
            "corpus_derived_false_admitted": sum(
                1 for r in rows if r["outcome"] == "FALSE_POSITIVE"
                and r["provenance"] == "corpus_graph"),
            "negated_or_hypothetical_admitted": sum(
                1 for r, c in zip(rows, CASES)
                if r["admitted"] and c["kind"] == "hypothetical_future"),
            "rows": rows,
        }

    # Path-level: the candidate real-corpus chain needs BOTH hops.
    chain = {
        "question": "What could break if we change origin-mapper?",
        "hop_1": "release pipeline -CALLS-> origin-mapper  (case c1)",
        "hop_2": "origin-mapper -> buildkite/job metadata APIs  (cases r1, r2)",
        "by_variant": {},
    }
    for name, variant in VARIANTS.items():
        h1_admitted, h1_reason, _ = admit(CASES[0], variant)
        hop2 = [(c, admit(c, variant)) for c in CASES
                if c["id"] in ("r1", "r2")]
        h1, h2 = h1_admitted, any(a for _, (a, _, _) in hop2)
        chain["by_variant"][name] = {
            "hop_1_admitted": h1,
            "hop_1_reason": h1_reason,
            "hop_1_evidence": CASES[0]["quote"],
            "hop_2_admitted": h2,
            "hop_2_candidates": [
                {"edge": f"{c['subject']} -{c['predicate']}-> {c['object']}",
                 "evidence": c["quote"], "admitted": a, "reason": r}
                for c, (a, r, _) in hop2],
            "multi_hop_path_possible": h1 and h2,
        }

    summary = {
        "evaluated_at": date.today().isoformat(),
        "status": "OFFLINE. Production allowlist unchanged.",
        "production_allowlist": sorted(CURRENT_ALLOWLIST),
        "case_count": len(CASES),
        "valid_dependencies_in_set": sum(
            1 for c in CASES if c["valid_dependency"]),
        "variants": results,
        "real_corpus_chain": chain,
        "caveats": [
            "Nine cases is a small set; counts are reported, not rates.",
            "Labels are AI-adjudicated against source text, not human "
            "confirmed.",
            "Edge-level admission is necessary but not sufficient for a "
            "path: every hop must be admitted.",
        ],
    }

    for name, res in results.items():
        print(f"\n=== {name} ===")
        print(f"  {res['description']}")
        print(f"  direction errors {res['direction_errors']} | "
              f"corpus-derived false {res['corpus_derived_false_admitted']}")
        print(f"  valid admitted {res['valid_admitted']}/"
              f"{summary['valid_dependencies_in_set']} | "
              f"FALSE admitted {res['false_admitted']} | "
              f"valid rejected {res['valid_rejected']}")
        for r in res["rows"]:
            if r["outcome"] in ("FALSE_POSITIVE", "true_positive"):
                print(f"    [{r['outcome']:14s}] {r['edge'][:52]:52s} {r['reason'][:38]}")
    print("\n=== real-corpus chain ===")
    for name, v in chain["by_variant"].items():
        print(f"  {name:24s} hop1={v['hop_1_admitted']!s:5s} "
              f"hop2={v['hop_2_admitted']!s:5s} "
              f"-> multi-hop possible: {v['multi_hop_path_possible']}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
