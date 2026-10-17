"""Regressions for the two evidence-integrity defects the audit found.

Defect 1 — a passage naming only ONE endpoint was returned labelled
``supports: A -[PRED]-> B``. Measured: 6 of 15 sampled edge passages.
Worst case, ``Redwood Inference -[DEPENDS_ON]-> AWS Marketplace`` cited
a paragraph that never mentions AWS Marketplace.

Defect 2 — the evidence id was ``sha256(chunk_id:start:end)``, so two
different edges resolving to the same window collided on one id.
Observed: ``ev_40b3a93af9ed9433`` served both
``Redwood API -[PART_OF_SYSTEM]-> Redwood Inference`` and
``customer -[DEPENDS_ON]-> Redwood API``.

These run against a stub retriever, so they need no database and the
chunk text is fixed — the behaviour under test is the selection rule,
not the corpus.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from content_retrieval import evidence_id  # noqa: E402
from investigation import InvestigationService  # noqa: E402

BOTH_IN_ONE_SENTENCE = (
    "Go-live notes.\n\n"
    "The Checkout project depends on the Authentication service for "
    "session validation.\n\n"
    "Unrelated closing paragraph about billing."
)
SOURCE_ONLY = (
    "Deployment runbook.\n\n"
    "The Checkout project ships every Thursday.\n\n"
    "Nothing further."
)
TARGET_ONLY = (
    "Platform notes.\n\n"
    "The Authentication service rotates keys nightly.\n\n"
    "End."
)
NEITHER = "A paragraph about something else entirely. No entities here."
SEPARATE_SENTENCES = (
    "The Checkout project launches in March. " + ("filler. " * 40) +
    "The Authentication service is owned by Platform."
)
# The alias is lexically unrelated to the canonical name, so only an
# alias lookup can match it. ("Hosted" / "hosted service" would be a
# poor test: the word "hosted" occurs in both, so a plain word-boundary
# match succeeds without consulting aliases at all.)
ALIAS_TEXT = (
    "Notes.\n\n"
    "The Checkout project depends on IdentityHub for tokens.\n\n"
    "End."
)


class StubRetriever:
    """Minimal stand-in for GraphRetriever: fixed chunks, fixed aliases."""

    def __init__(self, chunks, aliases=None):
        self._chunks = chunks
        self._aliases = aliases or {}

    def _run(self, name, params):
        assert name == "chunk_texts_for_entity"
        return list(self._chunks)

    def get_entity(self, entity_id):
        return {"id": entity_id, "aliases": self._aliases.get(entity_id, [])}


def make_rel(source_name="Checkout", target_name="Authentication",
             rel_type="DEPENDS_ON", source_id="checkout__project",
             target_id="auth__service"):
    return {
        "source": {"id": source_id, "name": source_name, "type": "Project"},
        "target": {"id": target_id, "name": target_name, "type": "Service"},
        "rel_type": rel_type,
        "provenance": {"document_ids": ["doc-1"], "document_titles": ["Doc"],
                       "source_types": ["confluence"]},
    }


def passage_for(text, rel=None, aliases=None, chunk_id="chunk-1"):
    service = InvestigationService(
        StubRetriever([(chunk_id, text)], aliases=aliases)
    )
    return service._edge_passage(rel or make_rel())


# -- Case 1: both endpoints in one sentence ----------------------------


def test_both_endpoints_in_one_sentence_shows_the_relationship():
    result = passage_for(BOTH_IN_ONE_SENTENCE)
    assert result is not None
    assert result["shows_relationship"] is True
    assert result["evidence_status"] == "endpoint_cooccurrence"
    assert "Checkout" in result["relationship_sentence"]
    assert "Authentication" in result["relationship_sentence"]
    assert set(result["endpoints_matched"]) == {"Checkout", "Authentication"}


def test_cooccurrence_is_still_labelled_unverified():
    """Co-occurrence is not semantic verification."""
    result = passage_for(BOTH_IN_ONE_SENTENCE)
    caveat = result["caveat"].lower()
    assert "does not establish the predicate" in caveat
    assert "direction" in caveat
    # It must not claim the relationship is proven or source-supported.
    assert "source_supported" not in str(result).lower()
    assert "proves" not in caveat


# -- Cases 2-4: the defect ---------------------------------------------


def test_source_endpoint_only_does_not_show_the_relationship():
    """The exact shape of the audit defect."""
    result = passage_for(SOURCE_ONLY)
    assert result is not None, "context should still be returned"
    assert result["shows_relationship"] is False
    assert result["evidence_status"] == "insufficient_for_relationship"
    assert result["relationship_sentence"] is None
    assert result["endpoints_matched"] == ["Checkout"]


def test_target_endpoint_only_does_not_show_the_relationship():
    result = passage_for(TARGET_ONLY)
    assert result is not None
    assert result["shows_relationship"] is False
    assert result["endpoints_matched"] == ["Authentication"]


def test_neither_endpoint_present_yields_no_evidence():
    assert passage_for(NEITHER) is None


def test_endpoints_in_separate_sentences_do_not_show_the_relationship():
    """Same chunk is not the same sentence — the Day 2 lesson, enforced."""
    result = passage_for(SEPARATE_SENTENCES)
    assert result is not None
    assert result["shows_relationship"] is False


# -- Case 9: a verbatim quote can still be insufficient ----------------


def test_a_verbatim_quote_can_still_be_insufficient_evidence():
    result = passage_for(SOURCE_ONLY)
    assert result["passage"] in SOURCE_ONLY, "must stay a literal substring"
    assert result["status"] == "exact_passage"
    assert result["shows_relationship"] is False
    assert "does not show the relationship" in result["caveat"]


def test_no_response_field_claims_support_when_the_rule_fails():
    """The old key was literally named 'supports'."""
    result = passage_for(SOURCE_ONLY)
    assert "supports" not in result, (
        "a field named 'supports' asserts what this passage does not show"
    )
    assert result["edge"] == "Checkout -[DEPENDS_ON]-> Authentication"


# -- Case 6: aliases ---------------------------------------------------


def test_an_alias_counts_as_an_endpoint_match():
    """A merge folds a name into `aliases`; evidence written with the
    old spelling must still count."""
    rel = make_rel(target_name="Auth Service", target_id="auth__service")
    result = passage_for(
        ALIAS_TEXT, rel=rel, aliases={"auth__service": ["IdentityHub"]}
    )
    assert result is not None
    assert result["shows_relationship"] is True
    assert "IdentityHub" in result["endpoints_matched"]


def test_without_the_alias_the_same_text_is_insufficient():
    """The same text, no alias configured -> no relationship shown."""
    rel = make_rel(target_name="Auth Service", target_id="auth__service")
    result = passage_for(ALIAS_TEXT, rel=rel, aliases={})
    assert result["shows_relationship"] is False
    assert result["endpoints_matched"] == ["Checkout"]


def test_word_boundaries_prevent_substring_false_matches():
    """'SRE' must not match inside 'SREs'; 'Private' not inside
    'Private Deployments' when that is a different entity."""
    from investigation import mentions

    assert mentions("Paging the SRE lead now.", "SRE") is True
    assert mentions("Several SREs were paged.", "SRE") is False
    assert mentions("Owned by Platform Deployments.", "Platform") is True
    assert mentions("Owned by PlatformOps.", "Platform") is False
    # Punctuation and brackets still delimit a mention.
    assert mentions("journey: <customer> -> Redwood API", "customer") is True


# -- Case 5: ambiguous names -------------------------------------------


def test_same_named_entities_of_different_types_are_not_distinguished():
    """A documented limitation, pinned so it is not mistaken for safety.

    The rule matches on name text. If two entities share a name across
    types, a sentence mentioning either satisfies the check. The caveat
    must say so.
    """
    rel = make_rel(source_name="Redwood", target_name="Checkout",
                   source_id="redwood__team")
    result = passage_for(
        "The Redwood team reviewed the Checkout project rollout.", rel=rel
    )
    assert result["shows_relationship"] is True
    assert "same-named" in result["caveat"]


# -- Cases 7-8: evidence id scoping ------------------------------------


def test_two_edges_sharing_a_passage_get_different_ids():
    """Defect 2, reproduced: same window, different edges."""
    first = evidence_id("chunk-1", 10, 200, scope="a|DEPENDS_ON|b")
    second = evidence_id("chunk-1", 10, 200, scope="c|OWNS|d")
    assert first != second


def test_the_same_edge_and_window_give_a_stable_id():
    scope = "a|DEPENDS_ON|b"
    assert evidence_id("chunk-1", 10, 200, scope=scope) == evidence_id(
        "chunk-1", 10, 200, scope=scope
    )


def test_unscoped_ids_still_work_for_content_retrieval():
    """Content passages are their own scope; the default must not change
    behaviour for them beyond being distinct from scoped ids."""
    plain = evidence_id("chunk-1", 0, 50)
    assert plain.startswith("ev_")
    assert plain == evidence_id("chunk-1", 0, 50)
    assert plain != evidence_id("chunk-1", 0, 50, scope="x|Y|z")


def test_distinct_edges_over_the_same_chunk_produce_distinct_ids_end_to_end():
    """The integration-shaped version of defect 2, without a database."""
    text = (
        "The Checkout project depends on the Authentication service. "
        "The Billing project depends on the Authentication service."
    )
    stub = StubRetriever([("chunk-1", text)])
    service = InvestigationService(stub)
    first = service._edge_passage(make_rel())
    second = service._edge_passage(
        make_rel(source_name="Billing", source_id="billing__project")
    )
    assert first["evidence_id"] != second["evidence_id"]
    assert first["shows_relationship"] and second["shows_relationship"]


def test_evidence_id_contains_no_secret_or_address():
    result = passage_for(BOTH_IN_ONE_SENTENCE)
    assert result["evidence_id"].startswith("ev_")
    assert len(result["evidence_id"]) == 19
    assert "0x" not in result["evidence_id"]


# -- Case 10: schema compatibility -------------------------------------


@pytest.mark.parametrize(
    "field",
    ["evidence_id", "chunk_id", "document_ids", "document_titles",
     "source_types", "passage", "source_locator", "status", "caveat"],
)
def test_pre_existing_response_fields_are_preserved(field):
    result = passage_for(BOTH_IN_ONE_SENTENCE)
    assert field in result, f"{field} disappeared from the response"


def test_passage_is_always_a_literal_substring_of_the_chunk():
    for text in (BOTH_IN_ONE_SENTENCE, SOURCE_ONLY, TARGET_ONLY,
                 SEPARATE_SENTENCES):
        result = passage_for(text)
        if result is None:
            continue
        assert result["passage"] in text
        assert result["context_passage"] in text
