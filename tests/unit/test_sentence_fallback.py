"""The local sentence-matching fallback.

Covers offset fidelity, path-only rejection, ambiguity, and the rule
that selection nominates a candidate but never confers a status.

    python -m pytest tests/unit/test_sentence_fallback.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_evidence import build_evidence  # noqa: E402
from sentence_evidence_fallback import (  # noqa: E402
    find_sentence_evidence,
    split_with_offsets,
)

CHUNK = (
    "Release notes for the rollout. "
    "The Indexer depends on Origin Mapper for origin persistence. "
    "Files changed: private-installer/cmd/indexer: indexer changed to "
    "call origin-mapper. "
    "Checkout Service does not depend on Payments API."
)


def find(subject, obj, predicate="DEPENDS_ON", chunk=CHUNK, **kw):
    return find_sentence_evidence(chunk, subject, obj, predicate, **kw)


# -- Offsets -----------------------------------------------------------


def test_offsets_slice_back_to_the_sentence():
    for text, start, end in split_with_offsets(CHUNK):
        assert CHUNK[start:end] == text


def test_offsets_survive_literal_escaped_newlines():
    chunk = r"Alpha owns the index.\n\nBeta queries the registry."
    spans = split_with_offsets(chunk)
    assert len(spans) == 2
    for text, start, end in spans:
        assert chunk[start:end] == text


def test_sentences_are_whitespace_trimmed_without_lying_about_offsets():
    spans = split_with_offsets("  Alpha depends on Beta.   Gamma runs.  ")
    for text, start, end in spans:
        assert text == text.strip()
        assert "  Alpha depends on Beta.   Gamma runs.  "[start:end] == text


# -- Selection ---------------------------------------------------------


def test_the_stating_sentence_is_selected():
    result = find("Indexer", "Origin Mapper")
    assert result.found
    assert result.selected.text == (
        "The Indexer depends on Origin Mapper for origin persistence.")
    assert CHUNK[result.selected.start:result.selected.end] == result.selected.text


def test_a_selected_sentence_carries_its_features():
    result = find("Indexer", "Origin Mapper")
    features = result.selected.features
    assert features["endpoint_coverage"] == 2
    assert features["cue_between_endpoints"] == 1


def test_no_candidate_when_endpoints_never_share_a_sentence():
    result = find("Indexer", "Payments API")
    assert not result.found
    assert "names both endpoints" in result.reason


# -- Path-only endpoints are rejected ----------------------------------


def test_a_path_only_endpoint_does_not_produce_a_candidate():
    chunk = ("Files changed: private-installer/cmd/indexer: indexer "
             "changed to call origin-mapper.")
    result = find("private-installer", "origin-mapper", "CALLS", chunk=chunk)
    assert not result.found
    assert "path" in result.reason


def test_a_prose_mention_alongside_a_path_is_still_usable():
    chunk = ("See origin-mapper/README for details. The indexer depends "
             "on origin-mapper for persistence.")
    result = find("indexer", "origin-mapper")
    result = find_sentence_evidence(chunk, "indexer", "origin-mapper",
                                    "DEPENDS_ON")
    assert result.found
    assert "README" not in result.selected.text


# -- Ambiguity ---------------------------------------------------------


def test_equally_plausible_sentences_are_marked_ambiguous():
    chunk = ("The Indexer depends on Origin Mapper. "
             "The Indexer depends on Origin Mapper.")
    result = find_sentence_evidence(chunk, "Indexer", "Origin Mapper",
                                    "DEPENDS_ON")
    assert result.ambiguous
    assert "undetermined" in result.reason


# -- Selection confers no status ---------------------------------------


def test_a_selected_sentence_that_negates_is_still_contradicted():
    """The central guarantee: selection nominates, validation decides."""
    result = find("Checkout Service", "Payments API")
    assert result.found
    record = build_evidence(
        chunk_id="c1", chunk_text=CHUNK, document_id="d1",
        quote=result.selected.text, subject_id="checkout__service",
        subject_name="Checkout Service", object_id="payments__service",
        object_name="Payments API", predicate="DEPENDS_ON")
    assert record.verification_status == "contradicted"
    assert not record.strong_impact_eligible


def test_a_cooccurrence_sentence_is_not_promoted():
    chunk = "Both Alpha and Beta were reviewed in the Q3 audit."
    result = find_sentence_evidence(chunk, "Alpha", "Beta", "DEPENDS_ON")
    assert result.found
    record = build_evidence(
        chunk_id="c1", chunk_text=chunk, document_id="d1",
        quote=result.selected.text, subject_id="alpha__service",
        subject_name="Alpha", object_id="beta__service",
        object_name="Beta", predicate="DEPENDS_ON")
    assert not record.strong_impact_eligible


def test_a_recovered_sentence_validates_as_an_exact_quote():
    """A sentence taken from the chunk must pass the exactness check,
    otherwise the fallback could never produce usable evidence."""
    result = find("Indexer", "Origin Mapper")
    record = build_evidence(
        chunk_id="c1", chunk_text=CHUNK, document_id="d1",
        quote=result.selected.text, subject_id="indexer__service",
        subject_name="Indexer", object_id="origin_mapper__service",
        object_name="Origin Mapper", predicate="DEPENDS_ON")
    assert record.quote_status == "valid"
    assert record.strong_impact_eligible


# -- Aliases -----------------------------------------------------------


def test_an_alias_can_bind_an_endpoint():
    chunk = "The indexing service depends on Origin Mapper for origins."
    result = find_sentence_evidence(
        chunk, "Indexer", "Origin Mapper", "DEPENDS_ON",
        subject_aliases=("indexing service",))
    assert result.found
