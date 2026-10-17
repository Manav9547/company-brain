"""Content retrieval: query parsing, passage selection, routing.

Pure logic. No database.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from content_retrieval import (  # noqa: E402
    GENERIC_TOKENS,
    MAX_EXCERPT_CHARS,
    MAX_QUERY_CHARS,
    QUALIFIER_PATTERN,
    ContentError,
    EvidenceStatus,
    evidence_id,
    find_heading,
    parse_query,
    select_passage,
)
from investigation import Mode, route  # noqa: E402


# -- Query parsing -----------------------------------------------------


@pytest.mark.parametrize("bad", ["", "   ", None, 123])
def test_empty_or_non_string_query_rejected(bad):
    with pytest.raises(ContentError):
        parse_query(bad)


def test_overlong_query_rejected():
    with pytest.raises(ContentError, match="exceeds"):
        parse_query("x" * (MAX_QUERY_CHARS + 1))


def test_stopwords_and_short_tokens_dropped():
    terms = parse_query("What is the value of a token?")
    assert "the" not in terms.all_terms
    assert "is" not in terms.all_terms
    assert "value" in terms.specific


def test_generic_terms_are_separated_from_specific():
    terms = parse_query("the runtime precision settings for the service")
    assert "runtime" in terms.generic
    assert "service" in terms.generic
    assert "precision" in terms.specific
    assert not terms.is_generic_only


def test_a_query_of_only_generic_words_is_flagged():
    """The Day 3 false hit: 'runtime' alone matched an entity."""
    terms = parse_query("the service system runtime project team")
    assert terms.is_generic_only
    assert not terms.specific


def test_generic_token_list_covers_the_day3_false_hit():
    for token in ("runtime", "service", "system", "project", "team"):
        assert token in GENERIC_TOKENS


def test_duplicate_terms_are_deduplicated():
    terms = parse_query("precision precision PRECISION")
    assert terms.specific.count("precision") == 1


# -- Passage selection -------------------------------------------------


def test_selected_passage_is_a_literal_substring():
    text = "First sentence here. The fp32 precision mode is strict. Third one."
    passage, start, end, _ = select_passage(text, parse_query("fp32 precision"))
    assert passage in text
    assert text[start:end] == passage


def test_passage_prefers_the_sentence_with_most_specific_terms():
    text = (
        "Intro about the service. "
        "The three precision modes are strict, balanced and relaxed. "
        "Unrelated closing note."
    )
    passage, _, _, hits = select_passage(text, parse_query("three precision modes"))
    assert "strict, balanced and relaxed" in passage
    assert hits >= 2


def test_negation_is_preserved_in_the_passage():
    """Truncating to a keyword window turns 'is not enabled' into
    'is enabled'. Whole sentences prevent that."""
    text = (
        "Setup notes. "
        "Cross-region failover is not enabled by default for the hosted "
        "regional endpoint. "
        "Contact support to change this."
    )
    passage, _, _, _ = select_passage(text, parse_query("cross-region failover"))
    assert "not enabled" in passage


@pytest.mark.parametrize(
    "sentence",
    [
        "The feature is only available on Dedicated.",
        "This is proposed, not yet implemented.",
        "Rollback may take up to 30 minutes unless snapshots exist.",
        "Audit logs are never retained beyond 400 days.",
    ],
)
def test_qualifiers_are_detected(sentence):
    assert QUALIFIER_PATTERN.search(sentence) is not None


def test_passage_respects_the_excerpt_budget():
    text = ". ".join(f"Sentence number {i} about precision" for i in range(200))
    passage, _, _, _ = select_passage(text, parse_query("precision"))
    assert len(passage) <= MAX_EXCERPT_CHARS + 200


def test_select_passage_handles_text_without_sentences():
    passage, start, end, _ = select_passage("nopunctuationatall", parse_query("x"))
    assert passage == "nopunctuationatall"


# -- Source locator ----------------------------------------------------


@pytest.mark.parametrize(
    "text,offset,expected",
    [
        ("## Purpose\nThis runbook describes...", 20, "Purpose"),
        ("h2. Subject line options\nUpcoming update", 30, "Subject line options"),
        ("### Deep heading\nbody text here", 20, "Deep heading"),
    ],
)
def test_heading_is_extracted_as_a_locator(text, offset, expected):
    assert find_heading(text, offset) == expected


def test_no_heading_returns_none_rather_than_a_guess():
    assert find_heading("just a paragraph with no heading at all", 10) is None


def test_latest_heading_above_the_offset_wins():
    text = "# First\nbody\n\n## Second\nmore body here"
    assert find_heading(text, len(text)) == "Second"


# -- Evidence ids ------------------------------------------------------


def test_evidence_id_is_stable_and_scoped():
    assert evidence_id("chunk-1", 0, 10) == evidence_id("chunk-1", 0, 10)
    assert evidence_id("chunk-1", 0, 10) != evidence_id("chunk-2", 0, 10)
    assert evidence_id("chunk-1", 0, 10) != evidence_id("chunk-1", 5, 10)
    assert evidence_id("chunk-1", 0, 10).startswith("ev_")


def test_evidence_status_values_are_explicit():
    assert EvidenceStatus.EXACT_PASSAGE.value == "exact_passage"
    assert EvidenceStatus.INCOMPLETE.value == "incomplete"


# -- Routing -----------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "What depends on Redwood API?",
        "What is the blast radius of changing the gateway?",
        "Which services are affected by this?",
        "What breaks if we remove the cache?",
    ],
)
def test_impact_questions_route_to_impact(question):
    mode, reason = route(question, None)
    assert mode in (Mode.IMPACT, Mode.AUTO)
    assert reason


@pytest.mark.parametrize(
    "question",
    [
        "What are the three runtime precision settings?",
        "How does the compatibility layer handle invalid schemas?",
        "What is the minimum audit log retention?",
    ],
)
def test_content_questions_route_to_content(question):
    mode, reason = route(question, None)
    assert mode in (Mode.CONTENT, Mode.AUTO)
    assert reason


def test_an_explicit_entity_routes_to_impact():
    mode, reason = route("tell me about this", "Redwood API")
    assert mode is Mode.IMPACT
    assert "Redwood API" in reason


def test_routing_is_deterministic():
    for _ in range(5):
        assert route("What depends on Redwood API?", None)[0] is Mode.IMPACT


def test_routing_always_explains_itself():
    for question in ["anything at all", "what depends on x", "what is y"]:
        _, reason = route(question, None)
        assert reason and len(reason) > 10


# -- Literal backslash-n in ingested chunk text (Phase G) --------------


def test_sentences_split_on_literal_escaped_newlines():
    """Chunk text stores newlines as the two characters backslash and
    n. Treating them as ordinary text merges paragraphs, so a cue in
    one paragraph can appear to relate entities named in another."""
    from content_retrieval import _SENTENCE_SPLIT

    text = r"Alpha owns the index.\n\nBeta queries the registry."
    parts = [p.strip() for p in _SENTENCE_SPLIT.split(text) if p.strip()]
    assert len(parts) == 2
    assert parts[0] == "Alpha owns the index."
    assert parts[1] == "Beta queries the registry."


def test_real_newlines_still_split():
    from content_retrieval import _SENTENCE_SPLIT

    parts = [p.strip() for p in _SENTENCE_SPLIT.split("Alpha.\n\nBeta.")
             if p.strip()]
    assert parts == ["Alpha.", "Beta."]
