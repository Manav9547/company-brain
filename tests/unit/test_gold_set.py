"""The frozen gold set must stay well-formed and honest.

A gold set is only useful if its spans really occur in the source and
its provenance claims are accurate. These tests guard both, and guard
against the worst failure mode: quietly marking AI labels as human
reviewed.

    python -m pytest tests/unit/test_gold_set.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

GOLD = PROJECT_ROOT / "reports" / "phase-g2-gold-set.jsonl"
CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"

REQUIRED_FIELDS = {
    "gold_id", "gold_version", "labelled_at", "reviewer", "human_reviewed",
    "second_reviewer_label", "disagreement", "document_id", "source_type",
    "document_title", "chunk_id", "char_start", "char_end", "source_span",
    "span_verified_verbatim", "subject", "predicate", "object", "category",
    "relationship_present", "endpoint_identity_correct",
    "predicate_supported", "direction_correct", "modality",
    "source_support", "strong_impact_eligible", "notes",
}

VOCABULARIES = {
    "relationship_present": {"yes", "no", "unclear"},
    "endpoint_identity_correct": {"yes", "no", "ambiguous", "unclear"},
    "predicate_supported": {"yes", "no", "unclear"},
    "direction_correct": {"yes", "no", "unclear"},
    "modality": {"asserted", "negated", "hypothetical", "conditional",
                 "planned", "unclear"},
    "source_support": {"supported", "unsupported", "ambiguous",
                       "not_enough_context"},
    "strong_impact_eligible": {"yes", "no"},
}


@pytest.fixture(scope="module")
def rows():
    if not GOLD.exists():
        pytest.skip(f"{GOLD} not built")
    return [json.loads(line)
            for line in GOLD.read_text(encoding="utf-8").splitlines()
            if line.strip()]


@pytest.fixture(scope="module")
def corpus():
    out = {}
    for path in sorted(CACHE.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        out[payload["doc_id"]] = payload
    return out


def test_the_gold_set_is_not_empty(rows):
    assert rows


def test_every_row_has_every_field(rows):
    for row in rows:
        assert set(row) == REQUIRED_FIELDS, (
            f"{row.get('gold_id')}: {set(row) ^ REQUIRED_FIELDS}")


@pytest.mark.parametrize("field,allowed", sorted(VOCABULARIES.items()))
def test_labels_use_the_declared_vocabulary(rows, field, allowed):
    for row in rows:
        assert row[field] in allowed, (
            f"{row['gold_id']}: {field}={row[field]!r}")


def test_gold_ids_are_unique(rows):
    ids = [r["gold_id"] for r in rows]
    assert len(ids) == len(set(ids))


def test_every_span_occurs_verbatim_in_its_document(rows, corpus):
    """The load-bearing check. A gold set citing text the document does
    not contain is worse than no gold set."""
    for row in rows:
        document = corpus.get(row["document_id"])
        assert document is not None, f"{row['gold_id']}: unknown document"
        text = document["content"]
        assert text[row["char_start"]:row["char_end"]] == row["source_span"], (
            f"{row['gold_id']}: offsets do not slice back to the span")
        assert row["span_verified_verbatim"] is True


def test_spans_are_unique_within_their_document(rows, corpus):
    for row in rows:
        text = corpus[row["document_id"]]["content"]
        first = text.find(row["source_span"])
        assert text.find(row["source_span"], first + 1) == -1, (
            f"{row['gold_id']}: span is ambiguous within the document")


# -- Provenance honesty ------------------------------------------------


def test_nothing_claims_human_review(rows):
    """The single most important property of this file."""
    for row in rows:
        assert row["human_reviewed"] is False
        assert "PENDING HUMAN CONFIRMATION" in row["reviewer"]
        assert row["second_reviewer_label"] is None
        assert row["disagreement"] is None


def test_every_row_explains_itself(rows):
    for row in rows:
        assert len(row["notes"]) > 20, f"{row['gold_id']}: thin note"


def test_the_version_is_frozen_and_consistent(rows):
    versions = {r["gold_version"] for r in rows}
    assert versions == {"gold-v1"}


# -- The set must be adversarial to be worth anything ------------------


def test_the_set_contains_hard_negatives(rows):
    unsupported = [r for r in rows if r["source_support"] == "unsupported"]
    assert len(unsupported) >= 5, "too few negatives to measure precision"


def test_the_set_records_uncertainty_rather_than_guessing(rows):
    uncertain = [r for r in rows
                 if r["source_support"] in ("ambiguous", "not_enough_context")
                 or "unclear" in (r["relationship_present"],
                                  r["direction_correct"])]
    assert uncertain, "a set with no recorded uncertainty is suspect"


def test_required_adversarial_categories_are_present(rows):
    categories = {r["category"] for r in rows}
    for required in ("negation", "procurement_mislabelled_as_dependency",
                     "cross_type_ambiguity", "generic_cooccurrence",
                     "passive_voice_reversed"):
        assert required in categories, f"missing category {required}"


def test_eligibility_implies_every_other_dimension_passed(rows):
    """Internal consistency of the labels themselves."""
    for row in rows:
        if row["strong_impact_eligible"] != "yes":
            continue
        assert row["source_support"] == "supported"
        assert row["direction_correct"] == "yes"
        assert row["endpoint_identity_correct"] == "yes"
        assert row["modality"] == "asserted"
        assert row["predicate"] in {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}


def test_the_gold_set_does_not_import_the_validator():
    """Labels must not be derived from the system under test."""
    source = (PROJECT_ROOT / "scripts" / "build_gold_set.py").read_text(
        encoding="utf-8")
    assert "import relationship_validator" not in source
    assert "from relationship_validator" not in source


# -- Gold v2: aligned set ----------------------------------------------

GOLD_V2 = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"

V2_MODALITY = {"asserted", "negated", "hypothetical", "conditional",
               "planned", "desired", "completed", "unclear"}
V2_REVIEW_STATUS = {"needs_human_review", "human_confirmed",
                    "human_corrected", "needs_second_review"}
V2_ORIGINS = {"gold_v1_migrated", "quote_first_occurrence",
              "sdk_default_edge", "source_derived"}


@pytest.fixture(scope="module")
def v2_rows():
    if not GOLD_V2.exists():
        pytest.skip(f"{GOLD_V2} not built")
    return [json.loads(line)
            for line in GOLD_V2.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def test_v2_spans_are_verbatim(v2_rows, corpus):
    for row in v2_rows:
        text = corpus[row["document_id"]]["content"]
        assert text[row["char_start"]:row["char_end"]] == row["source_span"], (
            f"{row['gold_id']}: offsets do not slice back to the span")


def test_v2_review_status_is_explicit_and_honest(v2_rows):
    """The guide forbids calling the set human-reviewed before a person
    has reviewed it."""
    for row in v2_rows:
        assert row["review_status"] in V2_REVIEW_STATUS
        if row["review_status"] == "needs_human_review":
            assert row["human_reviewed"] is False
        if row["human_reviewed"] is False:
            assert row["review_status"] != "human_confirmed"


def test_v2_modality_vocabulary(v2_rows):
    for row in v2_rows:
        assert row["modality"] in V2_MODALITY


def test_v2_origins_are_declared(v2_rows):
    for row in v2_rows:
        assert row["origin"] in V2_ORIGINS


def test_v2_separates_technical_eligibility_from_source_support(v2_rows):
    """The dimensions must not be collapsed: a linguistically valid
    relation can still be unfit for technical traversal."""
    for row in v2_rows:
        assert row["technical_impact_eligible"] in {"yes", "no"}
    divergent = [r for r in v2_rows
                 if r["source_support"] == "supported"
                 and r["technical_impact_eligible"] == "no"]
    assert divergent, (
        "no row distinguishes linguistic support from technical "
        "eligibility; the distinction would be untested")


def test_v2_eligibility_requires_technical_eligibility(v2_rows):
    for row in v2_rows:
        if row["strong_impact_eligible"] == "yes":
            assert row["technical_impact_eligible"] == "yes"


def test_migrated_rows_preserve_their_v1_labels(v2_rows):
    migrated = [r for r in v2_rows if r["origin"] == "gold_v1_migrated"]
    assert migrated
    for row in migrated:
        assert row["audit_history"], f"{row['gold_id']}: history dropped"
        prior = row["audit_history"][0]
        assert prior["gold_version"] == "gold-v1"
        assert set(prior["labels"]) >= {
            "relationship_present", "predicate_supported", "modality",
            "source_support", "strong_impact_eligible"}


def test_v2_covers_both_extractor_arms_and_source_misses(v2_rows):
    """Precision needs extractor output; recall needs source-derived
    candidates. A set with only one of those measures only one thing."""
    origins = {r["origin"] for r in v2_rows}
    assert "quote_first_occurrence" in origins
    assert "sdk_default_edge" in origins
    assert "source_derived" in origins


def test_v2_builder_does_not_import_the_validator():
    source = (PROJECT_ROOT / "scripts" / "build_gold_set_v2.py").read_text(
        encoding="utf-8")
    assert "import relationship_validator" not in source
    assert "from relationship_validator" not in source


# -- Human review provenance (Phase G2.3.1) ----------------------------


def test_human_reviewed_rows_record_the_review_in_audit_history(v2_rows):
    """A review that leaves no trace cannot be audited or undone."""
    for row in v2_rows:
        if not row.get("human_reviewed"):
            continue
        events = [e for e in row["audit_history"]
                  if e.get("event") == "human_review"]
        assert events, f"{row['gold_id']}: no human_review event recorded"
        event = events[-1]
        assert event["reviewer"]
        assert "labels_before" in event
        assert "fields_changed" in event


def test_changed_labels_have_a_recorded_before_value(v2_rows):
    for row in v2_rows:
        for event in row["audit_history"]:
            for field in event.get("fields_changed", {}):
                assert field in event["labels_before"], (
                    f"{row['gold_id']}: {field} changed with no prior value")


def test_withheld_corrections_are_resolved_not_silently_dropped(v2_rows):
    """A reviewer's correction that was not applied must be visibly
    accounted for.

    It may be left flagged for a second review, or explicitly ruled on
    by the owner — but it may never simply become a clean confirmation
    with no record of the disagreement.
    """
    for row in v2_rows:
        withheld = [e for e in row["audit_history"]
                    if e.get("fields_withheld")]
        if not withheld:
            continue
        if row["review_status"] == "human_confirmed":
            resolutions = [e for e in row["audit_history"]
                           if e.get("event") == "owner_resolution"]
            assert resolutions, (
                f"{row['gold_id']}: corrections were withheld and the row "
                "claims human_confirmed, but no owner_resolution event "
                "records the decision")
            assert resolutions[-1].get("resolution"), (
                f"{row['gold_id']}: resolution recorded without a reason")


def test_owner_resolutions_name_what_they_supersede(v2_rows):
    for row in v2_rows:
        for event in row["audit_history"]:
            if event.get("event") != "owner_resolution":
                continue
            assert event.get("supersedes_status")
            assert event.get("reviewer")
            assert "labels_before" in event


def test_review_status_and_human_reviewed_agree(v2_rows):
    for row in v2_rows:
        if row["review_status"] in ("human_confirmed", "human_corrected"):
            assert row["human_reviewed"] is True
