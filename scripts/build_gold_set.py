"""Build the frozen Phase G2.3 gold set. Read-only against the corpus.

Holds the adjudications and emits ``reports/phase-g2-gold-set.jsonl``,
verifying every span is a verbatim substring of its source document
before writing. A row whose span cannot be located is a hard error,
not a warning: a gold set that cites text the document does not
contain is worse than no gold set.

The labels here were produced by AI adjudication and are NOT human
confirmed. See docs/phase-g2-gold-set-guidelines.md section 0.

``relationship_validator`` is deliberately not imported. Labels must
not be derived from the thing they are used to measure.

    python scripts/build_gold_set.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
OUT = PROJECT_ROOT / "reports" / "phase-g2-gold-set.jsonl"

GOLD_VERSION = "gold-v1"
REVIEWER = "AI-adjudicated — PENDING HUMAN CONFIRMATION"

# Each row: the verbatim sentence, the candidate triple, and the
# judgement with its reason. Fields follow the guidelines document.
#
# Order is by category so the set is readable as a checklist.
ADJUDICATIONS: list[dict] = [

    # --- stated dependencies -----------------------------------------
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "- Credits decisions depend on: contract terms, measured "
                "impact, prior credits, and Finance/CS approvals.",
        "subject": "Credits decisions", "predicate": "DEPENDS_ON",
        "object": "contract terms",
        "category": "stated_dependency_non_system_endpoints",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "strong_impact_eligible": "no",
        "notes": "A correct, asserted DEPENDS_ON, but neither endpoint is "
                 "a system component. A change cannot propagate through "
                 "'contract terms'. Guidelines clause 6: the predicate "
                 "policy alone would admit this, and it must not.",
    },
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "| Escalate if mitigation requires config change/rollback "
                "or installer/deploy actions beyond Support playbooks.",
        "subject": "mitigation", "predicate": "DEPENDS_ON",
        "object": "config change",
        "category": "conditional_requirement",
        "relationship_present": "yes",
        "endpoint_identity_correct": "no",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "conditional",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "'requires' is real but sits inside an 'if' clause "
                 "describing when to escalate. 'mitigation' is not a "
                 "named entity. Conditional, so not an asserted fact.",
    },
    {
        "doc_id": "dsid_8d97d64cfcb14cd3b13589b86b0a0c02",
        "span": "2) Broad impact across multiple customers/regions that "
                "may require **public comms** (status page or banner)",
        "subject": "Broad impact", "predicate": "DEPENDS_ON",
        "object": "public comms",
        "category": "hypothetical_requirement",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "no",
        "predicate_supported": "unclear",
        "direction_correct": "unclear",
        "modality": "hypothetical",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "'may require' is hypothetical. Neither 'Broad impact' "
                 "nor 'public comms' is an entity; this is a criterion "
                 "in a checklist, not a dependency.",
    },

    # --- calls / invocation ------------------------------------------
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "- If a widespread incident is detected after-hours via "
                "monitoring/on-call processes, incident response proceeds "
                "through Engineering/SRE.",
        "subject": "incident response", "predicate": "CALLS",
        "object": "Engineering",
        "category": "conditional_process_routing",
        "relationship_present": "yes",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "yes",
        "modality": "conditional",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "'proceeds through' is process routing, not invocation. "
                 "'Engineering/SRE' is a slash-joined pair of two teams, "
                 "so the object is ambiguous. Conditional clause.",
    },
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "| **Page immediately** to Private Deployments/Platform "
                "on-call + SRE as needed.",
        "subject": "Support", "predicate": "CALLS",
        "object": "Private Deployments",
        "category": "imperative_no_subject",
        "relationship_present": "no",
        "endpoint_identity_correct": "no",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "unclear",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "An imperative instruction with no grammatical subject. "
                 "'Support' does not appear in the span at all, so no "
                 "relationship between the two named entities is stated.",
    },

    # --- negation -----------------------------------------------------
    {
        "doc_id": "dsid_05faa1ab6427403888a06d7083c7f0a9",
        "span": "[15:54] Marcus Lin: We do not cryptographically sign "
                "every log event today.",
        "subject": "Redwood", "predicate": "DEPENDS_ON",
        "object": "log event signing",
        "category": "negation",
        "relationship_present": "no",
        "endpoint_identity_correct": "no",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "negated",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "Explicitly denies the capability exists. 'We' is not "
                 "resolved to an entity in the span. Must never become a "
                 "positive dependency.",
    },
    {
        "doc_id": "dsid_3c9fe2220c204f13b878bd7d3a168f91",
        "span": "By default we retain limited request metadata for "
                "operational purposes and abuse prevention, and we do not "
                "use customer data to train models.",
        "subject": "Redwood Inference", "predicate": "DEPENDS_ON",
        "object": "customer data",
        "category": "negation",
        "relationship_present": "no",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "negated",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "The clause about customer data is negated. A validator "
                 "that reads only 'retain ... metadata' could wrongly "
                 "assert a positive data dependency.",
    },

    # --- procurement ---------------------------------------------------
    {
        "doc_id": "dsid_3c9fe2220c204f13b878bd7d3a168f91",
        "span": "Northpeak Analytics wants to purchase Redwood Inference "
                "through AWS Marketplace (preferably via private offer) so "
                "spend can count toward their AWS commitments.",
        "subject": "Northpeak Analytics", "predicate": "PROCURED_VIA",
        "object": "AWS Marketplace",
        "category": "procurement_intent",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "planned",
        "source_support": "ambiguous",
        "strong_impact_eligible": "no",
        "notes": "KEY CASE. 'wants to purchase' is an intention, not a "
                 "completed procurement, so modality is planned rather "
                 "than asserted. The G2.2 pilot graded this exact triple "
                 "source_backed, which means the validator's modality "
                 "list misses 'wants to'.",
    },
    {
        "doc_id": "dsid_3c9fe2220c204f13b878bd7d3a168f91",
        "span": "Northpeak Analytics wants to purchase Redwood Inference "
                "through AWS Marketplace (preferably via private offer) so "
                "spend can count toward their AWS commitments.",
        "subject": "Redwood Inference", "predicate": "DEPENDS_ON",
        "object": "AWS Marketplace",
        "category": "procurement_mislabelled_as_dependency",
        "relationship_present": "no",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "planned",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "Same span, wrong predicate. Buying a product through a "
                 "marketplace is not a runtime dependency on it. Must not "
                 "enter an impact path.",
    },
    {
        "doc_id": "dsid_3c9fe2220c204f13b878bd7d3a168f91",
        "span": "Redwood outlined marketplace subscription → entitlement "
                "→ Redwood org provisioning flow and noted typical "
                "entitlement propagation delays.",
        "subject": "marketplace subscription", "predicate": "DEPENDS_ON",
        "object": "entitlement",
        "category": "arrow_notation_not_prose",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "unclear",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "not_enough_context",
        "strong_impact_eligible": "no",
        "notes": "An arrow diagram inside prose. It may describe ordering "
                 "rather than dependency, and the sentence does not say "
                 "which. Needs the surrounding transcript to settle.",
    },

    # --- ownership / membership ----------------------------------------
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "Support owns keeping the customer looped in.",
        "subject": "Support", "predicate": "OWNS",
        "object": "customer communication",
        "category": "ownership_of_an_activity",
        "relationship_present": "yes",
        "endpoint_identity_correct": "no",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "ambiguous",
        "strong_impact_eligible": "no",
        "notes": "'owns' is stated and directed correctly, but the object "
                 "as written ('customer communication') is a paraphrase "
                 "of 'keeping the customer looped in', not a span entity. "
                 "OWNS is not an impact predicate regardless.",
    },

    # --- passive voice --------------------------------------------------
    {
        "doc_id": "dsid_05faa1ab6427403888a06d7083c7f0a9",
        "span": "So the events are emitted by the Private control-plane "
                "components running in your cluster, and they can be "
                "forwarded out to your SIEM.",
        "subject": "Private control-plane components", "predicate": "AFFECTS",
        "object": "events",
        "category": "passive_voice_correct_direction",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "strong_impact_eligible": "yes",
        "notes": "Passive voice: the components are the actor even though "
                 "'events' appears first. Subject and object as given are "
                 "correct. A positional direction rule would read this "
                 "backwards.",
    },
    {
        "doc_id": "dsid_05faa1ab6427403888a06d7083c7f0a9",
        "span": "So the events are emitted by the Private control-plane "
                "components running in your cluster, and they can be "
                "forwarded out to your SIEM.",
        "subject": "events", "predicate": "AFFECTS",
        "object": "Private control-plane components",
        "category": "passive_voice_reversed",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "no",
        "modality": "asserted",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "The reversed reading of the row above. Events do not "
                 "emit components. This is the direction trap that "
                 "surface order creates.",
    },

    # --- slash-joined names (the path-fragment trap) --------------------
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "- Affected product surface (Hosted/Dedicated/Private), "
                "region(s), model(s)",
        "subject": "Dedicated", "predicate": "PART_OF_SYSTEM",
        "object": "product surface",
        "category": "slash_joined_not_a_path",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "not_enough_context",
        "strong_impact_eligible": "no",
        "notes": "KEY CASE for the path-fragment rule. 'Dedicated' is a "
                 "genuine product tier here, not a directory, even though "
                 "it is surrounded by slashes. A rule that rejects any "
                 "slash-adjacent name as a path fragment will wrongly "
                 "discard this mention. The predicate is still "
                 "unsupported: it is a form field, not a statement.",
    },
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "- Enterprise/Dedicated/Private: remind after **1 business "
                "day** (or sooner for P1)",
        "subject": "Dedicated", "predicate": "PART_OF_SYSTEM",
        "object": "Enterprise",
        "category": "slash_joined_not_a_path",
        "relationship_present": "no",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "A slash-joined enumeration of sibling tiers. Siblings "
                 "in a list are not components of one another.",
    },

    # --- cross-type ambiguity -------------------------------------------
    {
        "doc_id": "dsid_2dc6ac1e1db14588913165002c062961",
        "span": "This page defines Redwood Inference Support SLAs by "
                "customer tier (Self-serve Hosted API, Dedicated, Private, "
                "Enterprise).",
        "subject": "Redwood Inference", "predicate": "OWNS",
        "object": "Support SLAs",
        "category": "cross_type_ambiguity",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "ambiguous",
        "strong_impact_eligible": "no",
        "notes": "'Redwood Inference' is the company here, but the graph "
                 "holds Team, Service and Customer nodes of that name and "
                 "the sentence does not disambiguate. Must stay "
                 "ambiguous, never auto-merged.",
    },

    # --- generic co-occurrence -------------------------------------------
    {
        "doc_id": "dsid_6c4c1c875e704f09b4d791d64d7bc7e5",
        "span": "Redwood and the GCP Marketplace team reviewed how "
                "Redwood’s new marketplace SKUs map to GCP billing "
                "dimensions (usage-based token/embedding meters vs "
                "subscription/commit dimensions)",
        "subject": "Redwood", "predicate": "DEPENDS_ON",
        "object": "GCP Marketplace team",
        "category": "generic_cooccurrence",
        "relationship_present": "no",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "unsupported",
        "strong_impact_eligible": "no",
        "notes": "Both parties attended a review. Meeting together is not "
                 "a dependency. The canonical co-occurrence false "
                 "positive.",
    },
]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_corpus() -> dict[str, dict]:
    corpus = {}
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        corpus[payload["doc_id"]] = payload
    return corpus


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    corpus = load_corpus()
    rows, failures = [], []

    for index, item in enumerate(ADJUDICATIONS, start=1):
        document = corpus.get(item["doc_id"])
        if document is None:
            failures.append(f"row {index}: unknown doc_id {item['doc_id']}")
            continue
        text = document["content"]
        start = text.find(item["span"])
        if start < 0:
            failures.append(
                f"row {index}: span not found verbatim in "
                f"{item['doc_id'][:20]} -- {item['span'][:60]!r}")
            continue
        if text.find(item["span"], start + 1) >= 0:
            failures.append(
                f"row {index}: span occurs more than once; offsets would "
                f"be ambiguous -- {item['span'][:60]!r}")
            continue

        end = start + len(item["span"])
        gold_id = "gold_" + sha256(
            f"{item['doc_id']}|{start}|{item['subject']}|"
            f"{item['predicate']}|{item['object']}")[:16]

        rows.append({
            "gold_id": gold_id,
            "gold_version": GOLD_VERSION,
            "labelled_at": date.today().isoformat(),
            "reviewer": REVIEWER,
            "human_reviewed": False,
            "second_reviewer_label": None,
            "disagreement": None,
            "document_id": item["doc_id"],
            "source_type": document["source_type"],
            "document_title": document["title"],
            "chunk_id": None,
            "char_start": start,
            "char_end": end,
            "source_span": item["span"],
            "span_verified_verbatim": text[start:end] == item["span"],
            "subject": item["subject"],
            "predicate": item["predicate"],
            "object": item["object"],
            "category": item["category"],
            "relationship_present": item["relationship_present"],
            "endpoint_identity_correct": item["endpoint_identity_correct"],
            "predicate_supported": item["predicate_supported"],
            "direction_correct": item["direction_correct"],
            "modality": item["modality"],
            "source_support": item["source_support"],
            "strong_impact_eligible": item["strong_impact_eligible"],
            "notes": item["notes"],
        })

    if failures:
        print("GOLD SET NOT WRITTEN - span verification failed:",
              file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1

    print(f"{len(rows)} rows, all spans verified verbatim and unique")
    if args.check_only:
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"written: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
