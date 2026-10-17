"""Gold set v2: aligned to the five evaluated documents. Read-only.

Phase G2.3.1, steps B2/B3/B5. Two things happen here:

1. The 17 ``gold-v1`` rows are migrated to the v2 schema, preserving
   their original labels in ``audit_history``. Nothing is silently
   rewritten.
2. New rows are added over the candidate universe so precision and
   recall can be computed at all: the decision-relevant extractor
   output from both arms, plus source sentences neither arm captured.

Review status is explicit on every row. **No row is marked
human_confirmed, because no human has reviewed them.** They carry
``needs_human_review`` and the file states this everywhere it is
summarised. See docs/phase-g2-gold-set-guidelines.md section 0.

``relationship_validator`` is deliberately not imported: labels must
not be derived from the system they are used to measure.

    python scripts/build_gold_set_v2.py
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
GOLD_V1 = PROJECT_ROOT / "reports" / "phase-g2-gold-set.jsonl"
OUT = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"

GOLD_VERSION = "gold-v2"
REVIEWER = "AI-adjudicated — PENDING HUMAN CONFIRMATION"
REVIEW_STATUS = "needs_human_review"

# v2 adds two dimensions the guide requires to be kept apart:
#   technical_impact_eligible — could this support change propagation?
#   modality gains 'desired' and 'completed'
MODALITY_VOCAB = {"asserted", "negated", "hypothetical", "conditional",
                  "planned", "desired", "completed", "unclear"}

# New adjudications over the five evaluated documents.
# 'origin' records where the candidate came from, so precision and
# recall are computed over the right populations.
NEW_ROWS: list[dict] = [

    # === quote-first, dependency predicates: the whole stratum ======
    {
        "origin": "quote_first_occurrence",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "Restore time depends on backup type and data size.",
        "subject": "Restore time", "predicate": "DEPENDS_ON",
        "object": "data size",
        "subject_type": "Data", "object_type": "Data",
        "category": "stated_dependency_non_system_endpoints",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "Linguistically a perfect DEPENDS_ON. But 'Restore time' "
                 "is a measured duration and 'data size' a property; "
                 "neither is a component a change propagates through. "
                 "Second instance of the 'Credits decisions' class, and "
                 "this one the current policy would admit.",
    },
    {
        "origin": "quote_first_occurrence",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "Restore time depends on backup type and data size.",
        "subject": "Restore time", "predicate": "DEPENDS_ON",
        "object": "backup type",
        "subject_type": "Data", "object_type": "Data",
        "category": "stated_dependency_non_system_endpoints",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "Same span, second object. Correctly split into two "
                 "occurrences by the extractor. Same type objection.",
    },
    {
        "origin": "quote_first_occurrence",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "The installer will check K8s version as part of prechecks.",
        "subject": "installer", "predicate": "AFFECTS",
        "object": "K8s version",
        "subject_type": "Component", "object_type": "System",
        "category": "wrong_predicate_checking_is_not_affecting",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "no",
        "direction_correct": "yes",
        "modality": "planned",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "The installer READS the K8s version; it does not affect "
                 "it. Reading a value is not change propagation, and the "
                 "direction of impact would in fact be the reverse. "
                 "'will check' is also future tense.",
    },
    {
        "origin": "quote_first_occurrence",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "pre-upgrade jobs time out and then Helm rolls back",
        "subject": "pre-upgrade jobs", "predicate": "AFFECTS",
        "object": "Helm",
        "subject_type": "Process", "object_type": "Service",
        "category": "causal_sequence_supported",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "technical_impact_eligible": "yes",
        "strong_impact_eligible": "yes",
        "notes": "'X times out and then Y rolls back' is a stated causal "
                 "sequence, which is what AFFECTS means. Both endpoints "
                 "are real parts of the upgrade machinery, so a change "
                 "can propagate. The clearest true positive in the arm.",
    },

    # === sdk-default: the near-miss stratum, no quotes available =====
    {
        "origin": "sdk_default_edge",
        "doc_id": "dsid_9c8cb10d65324c03a8ededbd98c1b058",
        "span": "- Synthetic journey (happy path) passes end-to-end: "
                "<customer> -> Redwood API -> response < 1s.",
        "subject": "Customer", "predicate": "CALLS",
        "object": "Redwood API",
        "subject_type": "Customer", "object_type": "Service",
        "category": "arrow_notation_plausible_unverified",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "unclear",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "not_enough_context",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "The default extractor's fact claims 'the customer "
                 "routes requests to the Redwood API'. The nearest source "
                 "text is an arrow diagram in a telemetry check. An arrow "
                 "may denote a call or merely a sequence; the document "
                 "does not say. The extractor recorded no quote, so this "
                 "cannot be settled from its output at all.",
    },
    {
        "origin": "sdk_default_edge",
        "doc_id": "dsid_9c8cb10d65324c03a8ededbd98c1b058",
        "span": "- Live monitoring dashboard (owner: Oncall SRE):",
        "subject": "Oncall SRE", "predicate": "OWNS",
        "object": "Redwood API",
        "subject_type": "Role", "object_type": "Service",
        "category": "fabricated_predicate_fact_does_not_match_triple",
        "relationship_present": "no",
        "endpoint_identity_correct": "no",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "unclear",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "The source says '- Live monitoring dashboard (owner: "
                 "Oncall SRE):'. The SRE owns a DASHBOARD. The default "
                 "extractor's own generated fact says the same thing, yet "
                 "it wrote the edge against Redwood API. The triple and "
                 "its justification disagree, and no sentence anywhere "
                 "asserts SRE ownership of the API.",
    },

    # === source-derived: the recall set ==============================
    {
        "origin": "source_derived",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "Some steps are “non-reversible” and then rollback "
                "requires restore, not just “undo.”",
        "subject": "rollback", "predicate": "DEPENDS_ON",
        "object": "restore",
        "subject_type": "Process", "object_type": "Process",
        "category": "conditional_technical_requirement",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "conditional",
        "source_support": "ambiguous",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "A genuine requirement, but scoped by 'some steps are "
                 "non-reversible and then'. It holds in a subset of "
                 "cases, so it is conditional rather than asserted. "
                 "Missed by both extractors; a defensible miss.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "[07:30] Irene Choi: We don’t copy raw secret values if we "
                "can avoid it; we store references and rely on your "
                "KMS/HSM for actual material.",
        "subject": "Redwood Private", "predicate": "DEPENDS_ON",
        "object": "KMS/HSM",
        "subject_type": "System", "object_type": "System",
        "category": "real_dependency_missed_by_both",
        "relationship_present": "yes",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "ambiguous",
        "technical_impact_eligible": "yes",
        "strong_impact_eligible": "no",
        "notes": "'rely on your KMS/HSM for actual material' is a real "
                 "runtime dependency and the strongest technical miss in "
                 "the set. Not eligible as written because the subject is "
                 "'we', never resolved to a named entity in the span. A "
                 "true recall loss, caused by pronoun subjects rather "
                 "than by the quote requirement.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "[09:22] Sean Gallagher: It depends on where you are.",
        "subject": "It", "predicate": "DEPENDS_ON", "object": "where you are",
        "subject_type": "Unknown", "object_type": "Unknown",
        "category": "cue_without_entities",
        "relationship_present": "no",
        "endpoint_identity_correct": "no",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "unclear",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "Contains 'depends on' and nothing else of use. Both "
                 "endpoints are pronouns. Correctly skipped by both "
                 "extractors; counting it as a recall miss would be "
                 "wrong.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "Also, we’re biasing to backwards-compatible changes when "
                "possible so rollback doesn’t require “un-migrating” data.",
        "subject": "rollback", "predicate": "DEPENDS_ON",
        "object": "un-migrating data",
        "subject_type": "Process", "object_type": "Process",
        "category": "negation",
        "relationship_present": "no",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "negated",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "'doesn't require' explicitly denies the dependency. "
                 "Correctly skipped. A cue-only recall metric would "
                 "wrongly score this as a miss.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_9ed01291d81947f49500df5fb28ab724",
        "span": "If you’re multiple versions behind, we might require "
                "intermediate upgrades, and we’ll flag it.",
        "subject": "upgrade", "predicate": "DEPENDS_ON",
        "object": "intermediate upgrades",
        "subject_type": "Process", "object_type": "Process",
        "category": "conditional_and_hypothetical",
        "relationship_present": "unclear",
        "endpoint_identity_correct": "no",
        "predicate_supported": "unclear",
        "direction_correct": "unclear",
        "modality": "hypothetical",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "Both conditional ('if') and hedged ('might require'). "
                 "Correctly skipped.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_dd0fe40a2c71489793d566e46e95bb93",
        "span": "- Hosted: route to Eng Platform oncall / platform ops",
        "subject": "Hosted", "predicate": "DEPENDS_ON",
        "object": "Eng Platform",
        "subject_type": "Product", "object_type": "Team",
        "category": "operational_routing_not_runtime_dependency",
        "relationship_present": "yes",
        "endpoint_identity_correct": "ambiguous",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "asserted",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "Escalation routing: who to page for a Hosted issue. "
                 "That is an ownership/triage fact, not a runtime "
                 "dependency of Hosted on the team. 'Hosted' is also "
                 "cross-type ambiguous in this corpus.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_dd0fe40a2c71489793d566e46e95bb93",
        "span": "- A security questionnaire requires audit log delivery "
                "details and customer wants automated export.",
        "subject": "security questionnaire", "predicate": "DEPENDS_ON",
        "object": "audit log delivery details",
        "subject_type": "Record", "object_type": "Data",
        "category": "process_requirement_not_technical",
        "relationship_present": "yes",
        "endpoint_identity_correct": "yes",
        "predicate_supported": "yes",
        "direction_correct": "yes",
        "modality": "asserted",
        "source_support": "supported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "A real, asserted requirement between a document and the "
                 "information it needs. Not a technical dependency: no "
                 "code change propagates along this edge. Third instance "
                 "of the business/process class.",
    },
    {
        "origin": "source_derived",
        "doc_id": "dsid_707ad933d7fd447197439ed606abfb26",
        "span": "Please add a guard for non-resumable streams or require "
                "explicit caller opt-in.",
        "subject": "non-resumable streams", "predicate": "DEPENDS_ON",
        "object": "caller opt-in",
        "subject_type": "Component", "object_type": "Process",
        "category": "review_request_not_a_statement",
        "relationship_present": "no",
        "endpoint_identity_correct": "no",
        "predicate_supported": "no",
        "direction_correct": "unclear",
        "modality": "desired",
        "source_support": "unsupported",
        "technical_impact_eligible": "no",
        "strong_impact_eligible": "no",
        "notes": "A reviewer asking for a change to be made. Describes "
                 "something that does not exist yet, so modality is "
                 "'desired'. Correctly skipped.",
    },
]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_corpus() -> dict[str, dict]:
    out = {}
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        out[payload["doc_id"]] = payload
    return out


def migrate_v1(row: dict) -> dict:
    """Carry a v1 row forward, preserving its original labels.

    ``technical_impact_eligible`` did not exist in v1. Rather than
    invent one, it is seeded from the v1 ``strong_impact_eligible``
    judgement, which the v1 guidelines already defined in terms of
    change propagation (clause 6).
    """
    migrated = dict(row)
    migrated["gold_version"] = GOLD_VERSION
    migrated["origin"] = "gold_v1_migrated"
    migrated["subject_type"] = None
    migrated["object_type"] = None
    migrated["technical_impact_eligible"] = row["strong_impact_eligible"]
    migrated["review_status"] = REVIEW_STATUS
    migrated["audit_history"] = [{
        "gold_version": row["gold_version"],
        "labelled_at": row["labelled_at"],
        "reviewer": row["reviewer"],
        "labels": {k: row[k] for k in (
            "relationship_present", "endpoint_identity_correct",
            "predicate_supported", "direction_correct", "modality",
            "source_support", "strong_impact_eligible")},
        "notes": row["notes"],
    }]
    return migrated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    corpus = load_corpus()
    rows, failures = [], []

    if not GOLD_V1.exists():
        print(f"missing {GOLD_V1}", file=sys.stderr)
        return 2
    for line in GOLD_V1.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(migrate_v1(json.loads(line)))
    migrated_count = len(rows)

    for index, item in enumerate(NEW_ROWS, start=1):
        document = corpus.get(item["doc_id"])
        if document is None:
            failures.append(f"new row {index}: unknown doc {item['doc_id']}")
            continue
        text = document["content"]
        start = text.find(item["span"])
        if start < 0:
            failures.append(
                f"new row {index}: span not verbatim in "
                f"{item['doc_id'][:20]} -- {item['span'][:70]!r}")
            continue
        if item["modality"] not in MODALITY_VOCAB:
            failures.append(f"new row {index}: bad modality")
            continue

        end = start + len(item["span"])
        rows.append({
            "gold_id": "gold_" + sha256(
                f"{item['doc_id']}|{start}|{item['subject']}|"
                f"{item['predicate']}|{item['object']}")[:16],
            "gold_version": GOLD_VERSION,
            "labelled_at": date.today().isoformat(),
            "reviewer": REVIEWER,
            "human_reviewed": False,
            "review_status": REVIEW_STATUS,
            "second_reviewer_label": None,
            "disagreement": None,
            "origin": item["origin"],
            "document_id": item["doc_id"],
            "source_type": document["source_type"],
            "document_title": document["title"],
            "chunk_id": None,
            "char_start": start,
            "char_end": end,
            "source_span": item["span"],
            "span_verified_verbatim": text[start:end] == item["span"],
            "subject": item["subject"],
            "subject_type": item.get("subject_type"),
            "predicate": item["predicate"],
            "object": item["object"],
            "object_type": item.get("object_type"),
            "category": item["category"],
            "relationship_present": item["relationship_present"],
            "endpoint_identity_correct": item["endpoint_identity_correct"],
            "predicate_supported": item["predicate_supported"],
            "direction_correct": item["direction_correct"],
            "modality": item["modality"],
            "source_support": item["source_support"],
            "technical_impact_eligible": item["technical_impact_eligible"],
            "strong_impact_eligible": item["strong_impact_eligible"],
            "notes": item["notes"],
            "audit_history": [],
        })

    if failures:
        print("GOLD v2 NOT WRITTEN:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1

    print(f"{len(rows)} rows: {migrated_count} migrated from v1, "
          f"{len(rows) - migrated_count} new")
    print(f"review status: every row is {REVIEW_STATUS!r}")
    if args.check_only:
        return 0

    with OUT.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"written: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
