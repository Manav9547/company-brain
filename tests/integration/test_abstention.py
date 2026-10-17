"""Abstention: a lexical match is not an answer.

The audit found all eight benchmark questions reporting `partial`,
including qst_0025 (top passage: autoscaling variance) and qst_0033
(top passage: P0/P1 severity) — neither related to its question. The
response implied the source addressed the question.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from investigation import (  # noqa: E402
    AnswerStatus,
    InvestigationService,
    RetrievalOutcome,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

ANSWER_BEARING = (
    "What are the three runtime precision settings introduced for "
    "controlling fp32 vs lower precision execution?"
)
IRRELEVANT_LEXICAL_MATCH = (
    "In the enterprise tenant cutover go-live runbook, what latency "
    "threshold triggers escalation based on the 95th percentile being "
    "too high, and how long must it persist?"
)
UNANSWERABLE = "What is the airspeed velocity of an unladen swallow?"
GENERIC_ONLY = "the service system runtime project team"
AMBIGUOUS = "Redwood Inference"


@pytest.fixture(scope="session")
def service(request):
    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return InvestigationService(api)


# -- Positive: relevant evidence is still returned ---------------------


def test_an_answer_bearing_question_returns_relevant_evidence(service):
    body = service.investigate(ANSWER_BEARING, mode="content", max_results=5)
    assert body["retrieval_outcome"] == RetrievalOutcome.RELEVANT_PASSAGE.value
    assert body["answer_status"] != AnswerStatus.ABSTAINED.value
    assert body["content_evidence"], "relevant evidence must survive the gate"


def test_relevant_evidence_keeps_its_provenance(service):
    body = service.investigate(ANSWER_BEARING, mode="content", max_results=5)
    for item in body["content_evidence"]:
        assert item["document_id"]
        assert item["chunk_id"]
        assert item["passage"]
        assert item["specific_terms_matched"]


def test_the_gate_tolerates_paraphrase(service):
    """A question worded differently from the source must still match.

    The gate counts distinctive *query* terms present, not the answer's
    words, so rewording the question does not by itself cause a miss.
    """
    reworded = (
        "Which precision modes can the runtime use for fp32 versus "
        "lower-precision execution?"
    )
    body = service.investigate(reworded, mode="content", max_results=5)
    assert body["retrieval_outcome"] == RetrievalOutcome.RELEVANT_PASSAGE.value
    assert body["content_evidence"]


# -- Negative: the defect the audit found ------------------------------


def test_an_irrelevant_lexical_match_does_not_imply_an_answer(service):
    """qst_0025 — matched on common words, answered nothing."""
    body = service.investigate(
        IRRELEVANT_LEXICAL_MATCH, mode="content", max_results=5
    )
    assert body["answer_status"] == AnswerStatus.INSUFFICIENT_EVIDENCE.value
    assert body["retrieval_outcome"] == RetrievalOutcome.IRRELEVANT_MATCH.value
    assert body["content_evidence"] == []


def test_irrelevant_matches_are_still_visible_as_context(service):
    """Honest, not silent: the caller can see what was found and rejected."""
    body = service.investigate(
        IRRELEVANT_LEXICAL_MATCH, mode="content", max_results=5
    )
    assert body["retrieved_but_irrelevant"], (
        "rejected passages should remain inspectable"
    )
    for item in body["retrieved_but_irrelevant"]:
        assert item["passage"]


def test_insufficient_evidence_makes_no_source_supported_claim(service):
    body = service.investigate(
        IRRELEVANT_LEXICAL_MATCH, mode="content", max_results=5
    )
    for claim in body["claims"]:
        assert claim["status"] != "source_supported", (
            "a rejected passage must not back a source-supported claim"
        )


# -- Unanswerable, generic, ambiguous ----------------------------------


def test_unanswerable_question_abstains_with_no_match(service):
    body = service.investigate(UNANSWERABLE, max_results=5)
    assert body["answer_status"] == AnswerStatus.ABSTAINED.value
    assert body["retrieval_outcome"] == RetrievalOutcome.NO_MATCH.value
    assert body["content_evidence"] == []


def test_generic_only_question_abstains(service):
    body = service.investigate(GENERIC_ONLY, mode="content", max_results=5)
    assert body["answer_status"] == AnswerStatus.ABSTAINED.value
    assert body["retrieval_outcome"] == RetrievalOutcome.GENERIC_QUERY.value


def test_ambiguous_entity_abstains_and_preserves_candidates(service):
    body = service.investigate(AMBIGUOUS, mode="impact", max_results=5)
    assert body["retrieval_outcome"] == RetrievalOutcome.AMBIGUOUS_ENTITY.value
    assert body["resolved_entity"] is None
    assert len(body["ambiguities"]) >= 2
    assert not [p for p in body["impact_paths"] if p["supports_impact_claim"]]


# -- Determinism -------------------------------------------------------


@pytest.mark.parametrize(
    "question", [ANSWER_BEARING, IRRELEVANT_LEXICAL_MATCH, UNANSWERABLE]
)
def test_abstention_is_deterministic(service, question):
    first = service.investigate(question, mode="content", max_results=5)
    second = service.investigate(question, mode="content", max_results=5)
    assert first["answer_status"] == second["answer_status"]
    assert first["retrieval_outcome"] == second["retrieval_outcome"]
    assert [e["chunk_id"] for e in first["content_evidence"]] == [
        e["chunk_id"] for e in second["content_evidence"]
    ]


def test_all_four_outcomes_are_reachable(service):
    """The evaluation needs to tell these apart."""
    observed = {
        service.investigate(q, mode=m, max_results=5)["retrieval_outcome"]
        for q, m in [
            (ANSWER_BEARING, "content"),
            (IRRELEVANT_LEXICAL_MATCH, "content"),
            (UNANSWERABLE, "content"),
            (AMBIGUOUS, "impact"),
        ]
    }
    assert observed >= {
        RetrievalOutcome.RELEVANT_PASSAGE.value,
        RetrievalOutcome.IRRELEVANT_MATCH.value,
        RetrievalOutcome.NO_MATCH.value,
        RetrievalOutcome.AMBIGUOUS_ENTITY.value,
    }
