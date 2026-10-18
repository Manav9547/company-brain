"""A custom ExtractionStrategy that demands an exact source quote.

Phase G2.2. The default ``GraphExtraction`` builds each edge's ``fact``
from the model's own prose, which Phase G measured as never verbatim
(0 of 186). This strategy asks for the quote instead, checks it against
the chunk before anything is written, and keeps every occurrence.

It uses only the public hook verified in the G2 feasibility review:

    async def extract(chunks: TextChunks, ontology: Ontology,
                      ctx: Context) -> GraphData

No SDK internals are patched, forked, or subclassed. Occurrences are
handed to the caller on ``self.occurrences`` rather than smuggled into
``GraphData``, because the SDK's node writer would stamp ``__Entity__``
onto a ``RelationshipEvidence`` label and ontology pruning would drop
it. The quote is additionally attached to the edge through the
supported ``ExtractedRelation.attributes`` channel, but nothing depends
on that surviving: a later write to the same endpoint pair overwrites
it, which is exactly why occurrences live in their own store.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from graphrag_sdk.core.models import (
    ExtractedEntity,
    ExtractedRelation,
    EntityMention,
    GraphData,
    GraphNode,
    GraphRelationship,
)
from graphrag_sdk.ingestion.extraction_strategies.base import ExtractionStrategy

from relationship_evidence import PREDICATE_ALLOWLIST

PROMPT_VERSION = "g2.5-quote-first-5"

# Entity types the extractor may emit, and the ontology must declare.
#
# Measured the hard way: a GraphRAG instance built without an explicit
# ontology installs the SDK's DEFAULT_ENTITY_TYPES (Person,
# Organization, Technology, Product, Location, Date, Event, Concept,
# Law, Dataset, Method), and ``IngestionPipeline._prune`` then drops
# every node whose label is not in that set. The first live pilot let
# the model invent its own types -- service, system, pipeline,
# artifact, role -- and all of them were pruned, leaving 10 entity
# nodes and 2 edges from 55 exact-quote occurrences.
#
# A fixed list also stops the model minting junk entity types such as
# "procurement channel", "add-on" and "date".
# "Document" and "Chunk" are absent on purpose: GraphStore treats
# them as _STRUCTURAL_LABELS, so a node carrying one is NOT given
# __Entity__ and collides with the provenance nodes the lexical graph
# owns. The first corrected run minted seven of them -- aws_terms,
# iso_27001, release_index -- which then could not be linked as
# evidence endpoints. "Record" carries the same meaning safely.
ENTITY_TYPES: tuple[str, ...] = (
    "Person", "Team", "Service", "Component", "System", "Pipeline",
    "Customer", "Organization", "Product", "Platform", "Process",
    "Record", "Data", "Role", "Feature", "Incident", "Unknown",
)

# Model answers are normalised onto the allowlist; anything unmapped
# becomes Unknown, which ``_prune`` keeps by design.
_TYPE_SYNONYMS = {
    "api": "Service", "service": "Service", "microservice": "Service",
    "software": "Service", "application": "Service", "app": "Service",
    "tool": "Service", "tooling": "System", "technology": "System",
    "system": "System", "infrastructure": "System", "repository": "System",
    "module": "Component", "endpoint": "Component", "library": "Component",
    "pipeline": "Pipeline", "workflow": "Pipeline", "job": "Pipeline",
    "person": "Person", "individual": "Person", "employee": "Person",
    "team": "Team", "group": "Team", "department": "Team",
    "company": "Organization", "organisation": "Organization",
    "organization": "Organization", "vendor": "Organization",
    "customer": "Customer", "account": "Customer", "client": "Customer",
    "product": "Product", "sku": "Product", "offering": "Product",
    "marketplace": "Platform", "platform": "Platform",
    "process": "Process", "procedure": "Process", "protocol": "Process",
    "action": "Process", "task": "Process", "flow": "Process",
    "document": "Record", "documentation": "Record", "doc": "Record",
    "policy": "Record", "runbook": "Record", "record": "Record",
    "contract": "Record", "standard": "Record", "certification": "Record",
    "data": "Data", "dataset": "Data", "artifact": "Data",
    "schema": "Data", "index": "Data", "log": "Data", "secret": "Data",
    "role": "Role", "position": "Role",
    "feature": "Feature", "capability": "Feature", "add-on": "Feature",
    "incident": "Incident", "outage": "Incident", "escalation": "Incident",
}


def normalise_entity_type(raw: str) -> str:
    """Map a model-supplied type onto the declared allowlist."""
    value = (raw or "").strip()
    if not value:
        return "Unknown"
    for candidate in ENTITY_TYPES:
        if value.lower() == candidate.lower():
            return candidate
    return _TYPE_SYNONYMS.get(value.lower(), "Unknown")


def build_g2_ontology():
    """An ontology matching what this extractor emits.

    Relations carry no patterns, deliberately: a non-empty ``patterns``
    list acts as a whitelist and silently drops any (source, target)
    label pair not foreseen. The benchmark ingestion learned this in
    Phase D and the same reasoning applies here.
    """
    from graphrag_sdk import Entity, Ontology, Relation

    return Ontology(
        entities=[Entity(label=label, description=f"{label} entity")
                  for label in ENTITY_TYPES],
        relations=[Relation(label=predicate,
                            description=f"{predicate} as stated in the source")
                   for predicate in sorted(PREDICATE_ALLOWLIST)],
    )

# The prompt is a first-stage constraint, never the validator. Every
# rule here is re-checked deterministically afterwards, because a
# model that is told to copy exactly will still sometimes paraphrase.
PROMPT_TEMPLATE = """You extract relationships from one chunk of an \
internal company document, with an exact supporting quote for each.

Return ONLY a JSON object of this shape, with no commentary:
{{"relationships": [
  {{"subject": "...", "subject_type": "...", "predicate": "...",
    "object": "...", "object_type": "...", "quote": "...",
    "negated": false, "hypothetical": false}}
]}}

Allowed predicates (use exactly one of these):
{predicates}

Allowed entity types (use exactly one of these for each entity):
{entity_types}

Rules:
1. Extract ONLY relationships explicitly stated in the chunk below.
1a. A relationship counts as stated even when it appears inside a
   bullet, a changelog line or a parenthetical, and even when the
   verb is an infinitive or a participle. All of these state a
   relationship and must be extracted:
     "new step in X to call Y"          -> X CALLS Y
     "Z, which merges data across W"    -> Z DEPENDS_ON W
     "modifies A to query B"            -> A CALLS B
   Extract one relationship per stated interaction, so a single
   bullet naming two interactions yields two relationships.
1b. When a component is INTRODUCED and the same sentence says what
   it reads from, that is a dependency and must be extracted. The
   subject is the component being introduced, not the sentence's
   opening verb:
     "Adds S (a lambda) that merges data across X APIs"
         -> S DEPENDS_ON X APIs
     "Introduces S, which reads from the Y store"
         -> S DEPENDS_ON Y store
   Do not skip these because the sentence is phrased as a change
   description rather than an architecture statement.
1c. A slash-joined name is ONE target, copied exactly as written.
   "merges data across internal a/b/c APIs" yields a single
   relationship whose object is "internal a/b/c APIs" -- NOT three
   relationships to a, b and c. Splitting a list into separate
   dependencies invents claims the sentence does not make.
2. For every relationship, copy a short CONTIGUOUS quote from the chunk,
   character for character. Do not paraphrase, reword, fix typos, or
   join separated fragments.
2a. The quote MUST contain both the subject and the object, spelled
   as you wrote them. A quote covering only the verb and the object
   cannot be checked, because nothing in it names the subject.
   Extend the quote leftwards to include the subject even if that
   makes it longer:
     BAD  subject "S", quote "merges data across X APIs"
     GOOD subject "S", quote "S ... merges data across X APIs"
3. If you cannot supply such a quote, do not return the relationship.
4. Keep the direction of the sentence: the grammatical subject is
   "subject", the thing acted upon is "object".
5. Choose the predicate the sentence actually states. Use DEPENDS_ON
   only for a stated runtime dependency; CALLS for a stated invocation;
   PROCURED_VIA for purchasing or marketplace relationships; OWNS,
   MEMBER_OF, PART_OF_SYSTEM, AFFECTS as stated. Use RELATED_TO when
   nothing more specific is stated.
6. Set "negated": true when the sentence denies the relationship, and
   "hypothetical": true when it is conditional, planned, proposed, or
   uncertain. Still return the quote.
7. Never infer a relationship from co-occurrence, section headings,
   file paths, code paths, imports, or a purchase.
8. A filename or path such as "service-a/cmd/tool" is NOT the subject
   of the sentence. Use the entity the sentence talks about.
9. Use only entities the chunk itself supports. Do not merge
   similarly-named entities of different types.
10. Do not include a confidence score; it would not be evidence.

Chunk:
\"\"\"{chunk}\"\"\"
"""


@dataclass
class ExtractionOccurrence:
    """One relationship as the model returned it, plus what we checked.

    Deliberately raw: the quote is stored exactly as returned, even
    when invalid, so the pilot can measure how often the model copies
    correctly rather than silently repairing it.
    """

    chunk_id: str
    chunk_text: str
    raw_subject: str
    raw_object: str
    raw_predicate: str
    subject_type: str
    object_type: str
    raw_quote: str
    subject_entity_id: str
    object_entity_id: str
    model_negated: bool = False
    model_hypothetical: bool = False
    quote_exact: bool = False
    quote_start: int = -1
    quote_end: int = -1
    quote_exact_after_normalisation: bool = False
    extraction_model: str = ""
    prompt_version: str = PROMPT_VERSION
    notes: list[str] = field(default_factory=list)


def compute_entity_id(name: str, entity_type: str = "") -> str:
    """Mirror the SDK's id convention so our nodes match its writes.

    Reimplemented rather than imported: the SDK's copy lives in a
    module of extractor internals, and depending on it would couple
    this strategy to a private surface.
    """
    base = name.strip().lower().replace(" ", "_")
    return f"{base}__{entity_type.strip().lower()}" if entity_type else base


def normalise_for_diagnosis(text: str) -> str:
    """Whitespace-collapsed form, used ONLY to report near-misses.

    Never used to decide exactness: that decision stays raw, so a
    paraphrase cannot be laundered into a verbatim quote.
    """
    return re.sub(r"\s+", " ", text or "").strip()


def parse_response(content: str) -> list[dict]:
    """Pull the relationship list out of a model response.

    Tolerates code fences and leading prose, because rejecting a whole
    chunk over formatting would understate quote quality, which is the
    thing being measured.
    """
    if not content:
        return []
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("{"):
        brace = text.find("{")
        if brace < 0:
            return []
        text = text[brace:]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    rows = payload.get("relationships") if isinstance(payload, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


class EvidenceExtraction(ExtractionStrategy):
    """Quote-first extraction. Collects occurrences for the evidence store."""

    def __init__(self, llm: Any, *, max_concurrency: int = 2,
                 model_name: str = "", predicates=None):
        self.llm = llm
        self.max_concurrency = max_concurrency
        self.model_name = model_name
        self.predicates = sorted(predicates or PREDICATE_ALLOWLIST)
        self.occurrences: list[ExtractionOccurrence] = []
        self.chunk_texts: dict[str, str] = {}
        self.failed_chunks: list[tuple[str, str]] = []

    def build_prompt(self, chunk_text: str) -> str:
        return PROMPT_TEMPLATE.format(
            predicates=", ".join(self.predicates),
            entity_types=", ".join(ENTITY_TYPES), chunk=chunk_text)

    async def extract(self, chunks, ontology, ctx) -> GraphData:
        items = list(getattr(chunks, "chunks", []) or [])
        if not items:
            return GraphData()

        prompts = [self.build_prompt(c.text) for c in items]
        results = await self.llm.abatch_invoke(
            prompts, max_concurrency=self.max_concurrency)

        occurrences: list[ExtractionOccurrence] = []
        for chunk, item in zip(items, results):
            self.chunk_texts[chunk.uid] = chunk.text
            content, error = _unpack(item)
            if error is not None:
                # An API failure is recorded, never silently treated as
                # "this chunk had no relationships".
                self.failed_chunks.append((chunk.uid, error))
                continue
            for row in parse_response(content):
                occurrence = self._to_occurrence(chunk, row)
                if occurrence is not None:
                    occurrences.append(occurrence)

        self.occurrences.extend(occurrences)
        return self._to_graph_data(occurrences)

    def _to_occurrence(self, chunk, row: dict) -> ExtractionOccurrence | None:
        subject = str(row.get("subject") or "").strip()
        obj = str(row.get("object") or "").strip()
        predicate = str(row.get("predicate") or "").strip().upper()
        if not subject or not obj or subject.lower() == obj.lower():
            return None

        quote = row.get("quote")
        quote = quote if isinstance(quote, str) else ""
        subject_type = normalise_entity_type(row.get("subject_type"))
        object_type = normalise_entity_type(row.get("object_type"))

        index = chunk.text.find(quote) if quote else -1
        occurrence = ExtractionOccurrence(
            chunk_id=chunk.uid, chunk_text=chunk.text,
            raw_subject=subject, raw_object=obj, raw_predicate=predicate,
            subject_type=subject_type, object_type=object_type,
            raw_quote=quote,
            subject_entity_id=compute_entity_id(subject, subject_type),
            object_entity_id=compute_entity_id(obj, object_type),
            model_negated=bool(row.get("negated")),
            model_hypothetical=bool(row.get("hypothetical")),
            quote_exact=index >= 0,
            quote_start=index,
            quote_end=index + len(quote) if index >= 0 else -1,
            extraction_model=self.model_name,
        )
        if not quote:
            occurrence.notes.append("model returned no quote")
        elif index < 0:
            occurrence.quote_exact_after_normalisation = (
                normalise_for_diagnosis(quote)
                in normalise_for_diagnosis(chunk.text))
            occurrence.notes.append(
                "quote is not a contiguous substring of the chunk")
        return occurrence

    def _to_graph_data(self, occurrences) -> GraphData:
        """Build the GraphData shape the SDK pipeline expects.

        Only occurrences whose quote checked out contribute edges. An
        unverifiable claim still becomes an evidence record for audit,
        but it does not get a graph edge on the strength of prose.
        """
        entities: dict[str, ExtractedEntity] = {}
        nodes: dict[str, GraphNode] = {}
        mentions: set[tuple[str, str]] = set()
        relations: list[ExtractedRelation] = []
        relationships: list[GraphRelationship] = []

        def add_entity(name, etype, entity_id, chunk_id):
            if entity_id not in entities:
                entities[entity_id] = ExtractedEntity(
                    name=name, type=etype or "Unknown",
                    source_chunk_ids=[chunk_id])
                nodes[entity_id] = GraphNode(
                    id=entity_id, label=etype or "Unknown",
                    properties={"name": name, "type": etype or "Unknown",
                                "source_chunk_ids": [chunk_id]})
            elif chunk_id not in entities[entity_id].source_chunk_ids:
                entities[entity_id].source_chunk_ids.append(chunk_id)
            mentions.add((chunk_id, entity_id))

        for occ in occurrences:
            if not occ.quote_exact:
                continue
            add_entity(occ.raw_subject, occ.subject_type,
                       occ.subject_entity_id, occ.chunk_id)
            add_entity(occ.raw_object, occ.object_type,
                       occ.object_entity_id, occ.chunk_id)

            # The quote rides along on the edge through the supported
            # attributes channel. It is a convenience for inspection,
            # not the record of truth -- a second write to the same
            # pair replaces it.
            attributes = {
                "source_quote": occ.raw_quote,
                "quote_chunk_id": occ.chunk_id,
                "quote_start": occ.quote_start,
                "quote_end": occ.quote_end,
                "extraction_prompt_version": occ.prompt_version,
                "evidence_is_occurrence_scoped": True,
            }
            relations.append(ExtractedRelation(
                source=occ.raw_subject, target=occ.raw_object,
                type=occ.raw_predicate, description="",
                source_chunk_ids=[occ.chunk_id], attributes=attributes))
            relationships.append(GraphRelationship(
                start_node_id=occ.subject_entity_id,
                end_node_id=occ.object_entity_id,
                type="RELATES",
                properties={
                    "rel_type": occ.raw_predicate,
                    "src_name": occ.raw_subject, "tgt_name": occ.raw_object,
                    "description": "",
                    "fact": f"({occ.raw_subject}, {occ.raw_predicate}, "
                            f"{occ.raw_object})",
                    "source_chunk_ids": [occ.chunk_id],
                    **attributes}))

        return GraphData(
            nodes=list(nodes.values()),
            relationships=relationships,
            mentions=[EntityMention(chunk_id=c, entity_id=e)
                      for c, e in sorted(mentions)],
            extracted_entities=list(entities.values()),
            extracted_relations=relations,
        )


def _unpack(item) -> tuple[str, str | None]:
    """Read one ``LLMBatchItem``: ``index``, ``response``, ``error``.

    An absent response is reported as an error rather than an empty
    answer. Treating "we never got a reply" as "this chunk contained
    no relationships" would quietly understate extraction quality --
    which is exactly what happened on the first pilot run, when this
    function looked for a ``result`` attribute that does not exist and
    turned all 28 replies into empty strings.
    """
    error = getattr(item, "error", None)
    if error is not None:
        return "", f"{type(error).__name__}: {str(error)[:160]}"

    response = getattr(item, "response", _MISSING)
    if response is _MISSING:
        if isinstance(item, str):
            return item, None
        content = getattr(item, "content", None)
        if content is not None:
            return content, None
        return "", f"unrecognised batch item type {type(item).__name__}"
    if response is None:
        return "", "provider returned no response and no error"

    content = getattr(response, "content", None)
    if content is None and isinstance(response, str):
        content = response
    if content is None:
        return "", f"response carried no content ({type(response).__name__})"
    return content, None


class _Missing:
    pass


_MISSING = _Missing()
