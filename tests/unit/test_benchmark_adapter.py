"""Adapter: normalization, stable ids, collisions, provenance.

No network. Every test runs against constructed rows.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from benchmark_adapter import (  # noqa: E402
    ID_PREFIX,
    AdapterError,
    BenchmarkRecord,
    assert_unique_document_ids,
    normalize,
    sha256,
    to_ingest_text,
)

ROW = {
    "doc_id": "dsid_abc123",
    "source_type": "confluence",
    "title": "Runbook: Deploy perf-canary",
    "content": "## Purpose\nThis runbook describes deployment.",
}


# -- Normalization -----------------------------------------------------


def test_normalize_preserves_every_published_field():
    record = normalize(ROW, row_index=7)
    assert record.doc_id == "dsid_abc123"
    assert record.source_type == "confluence"
    assert record.title == "Runbook: Deploy perf-canary"
    assert record.content == ROW["content"]
    assert record.row_index == 7


def test_normalize_records_a_content_hash():
    record = normalize(ROW, 0)
    assert record.content_sha256 == sha256(ROW["content"])
    assert len(record.content_sha256) == 64


def test_absent_metadata_is_null_not_invented():
    """The dataset publishes none of these. They must stay None."""
    record = normalize(ROW, 0)
    assert record.timestamp is None
    assert record.url is None
    assert record.author is None
    assert record.permissions is None
    assert set(record.missing_metadata()) == {
        "timestamp",
        "url",
        "author",
        "permissions",
    }


def test_question_linkage_is_preserved():
    record = normalize(ROW, 0, question_ids=("qst_0001", "qst_0002"))
    assert record.question_ids == ("qst_0001", "qst_0002")
    assert record.to_manifest_entry()["question_ids"] == ["qst_0001", "qst_0002"]


# -- Malformed records fail visibly ------------------------------------


def test_missing_doc_id_raises():
    with pytest.raises(AdapterError, match="no doc_id"):
        normalize(dict(ROW, doc_id=""), 0)


def test_empty_content_raises():
    with pytest.raises(AdapterError, match="empty content"):
        normalize(dict(ROW, content=""), 0)


def test_whitespace_only_content_raises():
    with pytest.raises(AdapterError, match="empty content"):
        normalize(dict(ROW, content="   \n\t  "), 0)


def test_missing_title_is_tolerated_not_fatal():
    """A title is nice to have; its absence is not a corrupt record."""
    record = normalize(dict(ROW, title=""), 0)
    assert record.title == ""
    assert "(untitled)" in to_ingest_text(record)


# -- Stable, namespaced document ids -----------------------------------


def test_document_id_is_namespaced():
    record = normalize(ROW, 0)
    assert record.document_id == f"{ID_PREFIX}:confluence:dsid_abc123"


def test_document_id_is_stable_across_calls():
    assert normalize(ROW, 0).document_id == normalize(ROW, 99).document_id


def test_document_id_separates_benchmark_from_smoke_data():
    """The Day 1 smoke document uses the 'smoke:' prefix."""
    assert normalize(ROW, 0).document_id.startswith(f"{ID_PREFIX}:")
    assert not normalize(ROW, 0).document_id.startswith("smoke:")


def test_source_type_is_sanitised_into_the_id():
    record = normalize(dict(ROW, source_type="Google Drive"), 0)
    assert record.document_id == f"{ID_PREFIX}:google_drive:dsid_abc123"


def test_namespacing_separates_the_upstream_cross_source_collisions():
    """Three of the four reused doc_ids differ by source type.

    Upstream, dsid_8a0c... appears as both confluence and hubspot.
    Namespacing keeps them distinct instead of one overwriting the other.
    """
    shared = "dsid_8a0c5430bac64f8da21c2cee5a7f4df5"
    a = normalize(dict(ROW, doc_id=shared, source_type="confluence"), 110)
    b = normalize(dict(ROW, doc_id=shared, source_type="hubspot"), 183921)
    assert a.document_id != b.document_id
    assert_unique_document_ids([a, b])  # must not raise


def test_same_source_collision_is_rejected_loudly():
    """The jira/jira pair cannot be separated by source type.

    A silent collision would let one document overwrite the other and
    look exactly like successful idempotency, so it must raise.
    """
    shared = "dsid_6df52fdb96ae4edcb76464738bca3340"
    a = normalize(dict(ROW, doc_id=shared, source_type="jira"), 189417)
    b = normalize(dict(ROW, doc_id=shared, source_type="jira", content="other"), 191029)
    with pytest.raises(AdapterError, match="collide on document_id"):
        assert_unique_document_ids([a, b])


def test_unique_records_pass_the_collision_check():
    records = [
        normalize(dict(ROW, doc_id=f"dsid_{i}"), i) for i in range(5)
    ]
    assert_unique_document_ids(records)


# -- Ingest text -------------------------------------------------------


def test_ingest_text_carries_provenance_into_the_chunk():
    text = to_ingest_text(normalize(ROW, 0))
    assert "Source type: confluence" in text
    assert "Dataset document ID: dsid_abc123" in text
    assert ROW["content"] in text
    assert ROW["title"] in text


def test_ingest_text_omits_fields_the_dataset_lacks():
    """No empty 'Timestamp:' or 'URL:' lines inviting hallucination."""
    text = to_ingest_text(normalize(ROW, 0))
    assert "Timestamp:" not in text
    assert "URL:" not in text
    assert "Author:" not in text


def test_ingest_text_includes_metadata_when_a_source_provides_it():
    record = BenchmarkRecord(
        doc_id="d1",
        source_type="jira",
        title="T",
        content="body",
        timestamp="2026-01-02T03:04:05Z",
        url="https://example.invalid/d1",
        author="A. Person",
    )
    text = to_ingest_text(record)
    assert "Timestamp: 2026-01-02T03:04:05Z" in text
    assert "URL: https://example.invalid/d1" in text
    assert "Author: A. Person" in text


def test_manifest_entry_excludes_content_but_keeps_the_hash():
    """The manifest records provenance, not a copy of the corpus."""
    entry = normalize(ROW, 3).to_manifest_entry()
    assert "content" not in entry
    assert entry["content_sha256"] == sha256(ROW["content"])
    assert entry["content_chars"] == len(ROW["content"])
    assert entry["document_id"] == f"{ID_PREFIX}:confluence:dsid_abc123"
