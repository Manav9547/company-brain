"""The custom extractor, driven by a fake LLM. No network, no graph.

Required before the live pilot: prove the strategy returns the SDK's
expected object shape, keeps evidence separate from ordinary edge
properties, preserves chunk ids, and cannot let an invalid quote reach
strong impact.

    python -m pytest tests/unit/test_evidence_extraction_strategy.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from graphrag_sdk.core.models import GraphData, TextChunk, TextChunks  # noqa: E402

from evidence_extraction_strategy import (  # noqa: E402
    PROMPT_VERSION,
    EvidenceExtraction,
    compute_entity_id,
    normalise_for_diagnosis,
    parse_response,
)
from relationship_evidence import build_evidence  # noqa: E402

CHUNK_TEXT = (
    "Release notes. The Indexer depends on Origin Mapper for origin "
    "persistence. Files changed: private-installer/cmd/indexer: indexer "
    "changed to call origin-mapper. Checkout Service does not depend on "
    "Payments API."
)
CHUNK_ID = "chunk-aaaa-1111"


# Mirror the real LLMBatchItem exactly: index / response / error. An
# earlier fake exposed `.result`, which does not exist on the SDK
# class, so these tests passed while the live pilot silently read
# every reply as empty. FakeItem is now built from the real class.
def FakeItem(content=None, error=None):
    from graphrag_sdk.core.models import LLMResponse
    from graphrag_sdk.core.providers.base import LLMBatchItem

    return LLMBatchItem(
        index=0,
        response=LLMResponse(content=content) if content is not None else None,
        error=error)


class FakeLLM:
    """Returns a canned response per prompt, recording what it was asked."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.max_concurrency = 2

    async def abatch_invoke(self, prompts, **kwargs):
        self.prompts.extend(prompts)
        out = []
        for index in range(len(prompts)):
            out.append(self.responses[index] if index < len(self.responses)
                       else FakeItem(content='{"relationships": []}'))
        return out


def response(rows):
    return FakeItem(content=json.dumps({"relationships": rows}))


def run(strategy, chunks):
    return asyncio.run(strategy.extract(chunks, ontology=None, ctx=None))


def one_chunk(text=CHUNK_TEXT, uid=CHUNK_ID):
    return TextChunks(chunks=[TextChunk(text=text, index=0, uid=uid)])


GOOD = {
    "subject": "Indexer", "subject_type": "Service",
    "predicate": "DEPENDS_ON", "object": "Origin Mapper",
    "object_type": "Service",
    "quote": "The Indexer depends on Origin Mapper for origin persistence.",
}


# -- Object shape ------------------------------------------------------


def test_the_strategy_returns_graphdata():
    llm = FakeLLM([response([GOOD])])
    data = run(EvidenceExtraction(llm), one_chunk())
    assert isinstance(data, GraphData)
    for attr in ("nodes", "relationships", "mentions",
                 "extracted_entities", "extracted_relations"):
        assert hasattr(data, attr)


def test_edges_use_the_physical_relates_type():
    """Semantic type belongs in rel_type; the physical type is RELATES."""
    llm = FakeLLM([response([GOOD])])
    data = run(EvidenceExtraction(llm), one_chunk())
    assert [r.type for r in data.relationships] == ["RELATES"]
    assert data.relationships[0].properties["rel_type"] == "DEPENDS_ON"


def test_entity_ids_follow_the_sdk_convention():
    assert compute_entity_id("Origin Mapper", "Service") == (
        "origin_mapper__service")
    assert compute_entity_id("Indexer") == "indexer"


def test_no_evidence_node_is_emitted_into_graphdata():
    """The SDK writer would stamp __Entity__ on it and pruning would
    drop it, so occurrences are handed over out of band instead."""
    llm = FakeLLM([response([GOOD])])
    data = run(EvidenceExtraction(llm), one_chunk())
    assert all(n.label != "RelationshipEvidence" for n in data.nodes)


def test_occurrences_are_exposed_separately():
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    run(strategy, one_chunk())
    assert len(strategy.occurrences) == 1
    assert strategy.chunk_texts[CHUNK_ID] == CHUNK_TEXT


# -- Chunk provenance --------------------------------------------------


def test_the_chunk_id_is_preserved_on_every_occurrence():
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    run(strategy, one_chunk())
    assert strategy.occurrences[0].chunk_id == CHUNK_ID


def test_each_chunk_keeps_its_own_id():
    chunks = TextChunks(chunks=[
        TextChunk(text=CHUNK_TEXT, index=0, uid="chunk-a"),
        TextChunk(text=CHUNK_TEXT, index=1, uid="chunk-b"),
    ])
    strategy = EvidenceExtraction(FakeLLM([response([GOOD]), response([GOOD])]))
    run(strategy, chunks)
    assert {o.chunk_id for o in strategy.occurrences} == {"chunk-a", "chunk-b"}


def test_the_quote_offsets_point_at_the_quote():
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    run(strategy, one_chunk())
    occ = strategy.occurrences[0]
    assert CHUNK_TEXT[occ.quote_start:occ.quote_end] == occ.raw_quote


# -- Quote checking ----------------------------------------------------


def test_an_exact_quote_is_marked_exact():
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    run(strategy, one_chunk())
    assert strategy.occurrences[0].quote_exact is True


def test_a_paraphrased_quote_is_not_exact_and_yields_no_edge():
    paraphrase = dict(GOOD, quote="Indexer relies upon Origin Mapper.")
    strategy = EvidenceExtraction(FakeLLM([response([paraphrase])]))
    data = run(strategy, one_chunk())
    assert strategy.occurrences[0].quote_exact is False
    assert data.relationships == []


def test_a_missing_quote_is_recorded_not_dropped():
    no_quote = dict(GOOD, quote="")
    strategy = EvidenceExtraction(FakeLLM([response([no_quote])]))
    data = run(strategy, one_chunk())
    assert len(strategy.occurrences) == 1
    assert "no quote" in strategy.occurrences[0].notes[0]
    assert data.relationships == []


def test_whitespace_only_differences_are_reported_separately():
    """Raw exactness stays false; the near-miss is recorded for
    diagnosis, never used to promote the quote."""
    spaced = dict(GOOD, quote="The Indexer depends  on Origin Mapper for "
                              "origin persistence.")
    strategy = EvidenceExtraction(FakeLLM([response([spaced])]))
    run(strategy, one_chunk())
    occ = strategy.occurrences[0]
    assert occ.quote_exact is False
    assert occ.quote_exact_after_normalisation is True


def test_normalisation_helper_does_not_change_the_decision():
    assert normalise_for_diagnosis("a  b\n c") == "a b c"


# -- Invalid quotes cannot become strong impact ------------------------


def test_an_invalid_quote_cannot_be_strong_impact_eligible():
    paraphrase = dict(GOOD, quote="Indexer relies upon Origin Mapper.")
    strategy = EvidenceExtraction(FakeLLM([response([paraphrase])]))
    run(strategy, one_chunk())
    occ = strategy.occurrences[0]
    record = build_evidence(
        chunk_id=occ.chunk_id, chunk_text=CHUNK_TEXT, document_id="doc",
        quote=occ.raw_quote, subject_id=occ.subject_entity_id,
        subject_name=occ.raw_subject, object_id=occ.object_entity_id,
        object_name=occ.raw_object, predicate=occ.raw_predicate)
    assert not record.strong_impact_eligible


def test_a_valid_quote_still_has_to_pass_semantic_checks():
    """Exactness is necessary, not sufficient: here the quote is
    verbatim but denies the relationship."""
    negated = dict(GOOD, subject="Checkout Service", object="Payments API",
                   quote="Checkout Service does not depend on Payments API.")
    strategy = EvidenceExtraction(FakeLLM([response([negated])]))
    run(strategy, one_chunk())
    occ = strategy.occurrences[0]
    assert occ.quote_exact is True
    record = build_evidence(
        chunk_id=occ.chunk_id, chunk_text=CHUNK_TEXT, document_id="doc",
        quote=occ.raw_quote, subject_id=occ.subject_entity_id,
        subject_name=occ.raw_subject, object_id=occ.object_entity_id,
        object_name=occ.raw_object, predicate=occ.raw_predicate)
    assert record.verification_status == "contradicted"
    assert not record.strong_impact_eligible


# -- Robustness --------------------------------------------------------


def test_a_failed_chunk_is_recorded_not_treated_as_empty():
    strategy = EvidenceExtraction(FakeLLM([FakeItem(error=RuntimeError("429"))]))
    run(strategy, one_chunk())
    assert strategy.failed_chunks and strategy.failed_chunks[0][0] == CHUNK_ID
    assert strategy.occurrences == []


def test_the_real_batch_item_shape_is_read_correctly():
    """Pins the contract against the SDK's own class, not a stand-in.

    The first pilot run returned 0 relationships from 28 successful
    API calls because the unpacker looked for an attribute the real
    LLMBatchItem does not have.
    """
    from graphrag_sdk.core.providers.base import LLMBatchItem

    from evidence_extraction_strategy import _unpack

    assert set(LLMBatchItem.__dataclass_fields__) == {
        "index", "response", "error"}
    content, error = _unpack(FakeItem(content='{"relationships": []}'))
    assert error is None and content == '{"relationships": []}'


def test_a_response_of_none_is_an_error_not_an_empty_answer():
    from evidence_extraction_strategy import _unpack

    content, error = _unpack(FakeItem())
    assert content == ""
    assert error and "no response" in error


def test_a_live_shaped_response_produces_an_occurrence():
    """End-to-end over the real item type, so a shape change fails here."""
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    data = run(strategy, one_chunk())
    assert len(strategy.occurrences) == 1
    assert len(data.relationships) == 1


def test_malformed_json_yields_no_relationships():
    strategy = EvidenceExtraction(FakeLLM([FakeItem(content="not json")]))
    data = run(strategy, one_chunk())
    assert data.relationships == []
    assert strategy.occurrences == []


def test_a_fenced_response_is_parsed():
    payload = json.dumps({"relationships": [GOOD]})
    rows = parse_response(f"```json\n{payload}\n```")
    assert len(rows) == 1


def test_a_self_relationship_is_discarded():
    same = dict(GOOD, object="Indexer", object_type="Service")
    strategy = EvidenceExtraction(FakeLLM([response([same])]))
    run(strategy, one_chunk())
    assert strategy.occurrences == []


def test_no_chunks_yields_empty_graph_data():
    data = run(EvidenceExtraction(FakeLLM([])), TextChunks(chunks=[]))
    assert data.nodes == [] and data.relationships == []


# -- Prompt ------------------------------------------------------------


def test_the_prompt_carries_the_rules_that_matter():
    strategy = EvidenceExtraction(FakeLLM([response([])]))
    run(strategy, one_chunk())
    prompt = strategy.prompts_sent = strategy.llm.prompts[0]
    assert CHUNK_TEXT in prompt
    for rule in ("CONTIGUOUS", "direction", "file paths", "DEPENDS_ON"):
        assert rule in prompt


def test_the_prompt_version_is_recorded_on_occurrences():
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    run(strategy, one_chunk())
    assert strategy.occurrences[0].prompt_version == PROMPT_VERSION


def test_attributes_carry_the_quote_for_inspection():
    """Supported channel; convenience only. Multiplicity still lives
    in the evidence store because a later write overwrites this."""
    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    data = run(strategy, one_chunk())
    attributes = data.extracted_relations[0].attributes
    assert attributes["source_quote"] == GOOD["quote"]
    assert attributes["quote_chunk_id"] == CHUNK_ID
    assert attributes["evidence_is_occurrence_scoped"] is True


# -- Entity types must survive ontology pruning ------------------------


def test_emitted_labels_are_all_declared_by_the_g2_ontology():
    """The first live pilot lost 55 of 56 occurrences here.

    A GraphRAG built without an ontology installs the SDK's
    DEFAULT_ENTITY_TYPES, and _prune drops every node whose label is
    not declared. The extractor's labels and the ontology it ships
    with must therefore agree exactly.
    """
    from evidence_extraction_strategy import ENTITY_TYPES, build_g2_ontology

    declared = {e.label for e in build_g2_ontology().entities}
    assert set(ENTITY_TYPES) <= declared


def test_the_g2_ontology_declares_every_allowed_predicate():
    from relationship_evidence import PREDICATE_ALLOWLIST
    from evidence_extraction_strategy import build_g2_ontology

    declared = {r.label for r in build_g2_ontology().relations}
    assert PREDICATE_ALLOWLIST <= declared


def test_relations_carry_no_patterns():
    """A non-empty patterns list is a whitelist that silently drops
    unforeseen (source, target) label pairs."""
    from evidence_extraction_strategy import build_g2_ontology

    for relation in build_g2_ontology().relations:
        assert not relation.patterns


@pytest.mark.parametrize("raw,expected", [
    ("service", "Service"), ("API", "Service"), ("pipeline", "Pipeline"),
    ("artifact", "Data"), ("role", "Role"), ("procurement channel", "Unknown"),
    ("add-on", "Feature"), ("", "Unknown"), ("Person", "Person"),
])
def test_model_types_are_normalised_onto_the_allowlist(raw, expected):
    from evidence_extraction_strategy import normalise_entity_type

    assert normalise_entity_type(raw) == expected


def test_an_unmapped_type_becomes_unknown_which_pruning_keeps():
    from evidence_extraction_strategy import normalise_entity_type

    assert normalise_entity_type("wibble") == "Unknown"


def test_extracted_nodes_only_use_declared_labels():
    from evidence_extraction_strategy import build_g2_ontology

    odd = dict(GOOD, subject_type="procurement channel",
               object_type="artifact")
    strategy = EvidenceExtraction(FakeLLM([response([odd])]))
    data = run(strategy, one_chunk())
    declared = {e.label for e in build_g2_ontology().entities}
    assert {n.label for n in data.nodes} <= declared


def test_a_pruning_ontology_would_not_drop_our_nodes():
    """Run the real prune step over real extractor output."""
    from graphrag_sdk.ingestion.pipeline import IngestionPipeline
    from evidence_extraction_strategy import build_g2_ontology

    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    data = run(strategy, one_chunk())
    pipeline = IngestionPipeline.__new__(IngestionPipeline)
    ontology = build_g2_ontology()
    pruned = pipeline._prune(data, ontology)
    assert len(pruned.nodes) == len(data.nodes)
    assert len(pruned.relationships) == len(data.relationships)


def test_the_sdk_default_ontology_would_have_dropped_them():
    """Documents the trap, so the reason the ontology exists is visible."""
    from graphrag_sdk import Entity, Ontology
    from graphrag_sdk.ingestion.extraction_strategies.entity_extractors import (
        DEFAULT_ENTITY_TYPES,
    )
    from graphrag_sdk.ingestion.pipeline import IngestionPipeline

    strategy = EvidenceExtraction(FakeLLM([response([GOOD])]))
    data = run(strategy, one_chunk())
    assert "Service" not in DEFAULT_ENTITY_TYPES
    default = Ontology(
        entities=[Entity(label=l, description=l) for l in DEFAULT_ENTITY_TYPES],
        relations=[])
    pipeline = IngestionPipeline.__new__(IngestionPipeline)
    assert pipeline._prune(data, default).nodes == []


def test_entity_types_never_collide_with_sdk_structural_labels():
    """Document and Chunk are reserved by GraphStore.

    A node carrying a structural label is denied __Entity__ and
    collides with the lexical graph's provenance nodes, so evidence
    cannot link to it. Measured: a run that allowed "Document" minted
    seven pseudo-documents such as aws_terms__document.
    """
    from graphrag_sdk.storage.graph_store import GraphStore

    from evidence_extraction_strategy import ENTITY_TYPES

    assert not (set(ENTITY_TYPES) & set(GraphStore._STRUCTURAL_LABELS))


def test_document_like_types_map_to_record():
    from evidence_extraction_strategy import normalise_entity_type

    for raw in ("document", "policy", "runbook", "contract"):
        assert normalise_entity_type(raw) == "Record"
