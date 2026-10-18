"""Minimal FastAPI surface over the benchmark graph.

    python -m uvicorn scripts.api:app --reload --port 8000

Three endpoints:

    GET  /health                    reachability, no secrets
    GET  /entities/search?q=&type=  candidate entities
    POST /investigations/impact     bounded, evidence-graded impact

No caller text becomes Cypher. A question is resolved to an entity
through the constrained resolver in ``retrieval``; only named,
parameterized queries run against the database.

Nothing here claims a component will break. Results are candidates for
review, each carrying its supporting fact, source documents and the
evidence level that justifies it. See docs/evidence-policy.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from app_config import ConfigError, load_config  # noqa: E402
from traversal_policy import PolicyError, get_policy  # noqa: E402
from evidence import DEPENDENCY_PREDICATES  # noqa: E402
from investigation import InvestigationService  # noqa: E402
from content_retrieval import (  # noqa: E402
    DEFAULT_RETRIEVAL_MODE,
    ContentError,
    RetrievalMode,
)
from retrieval import (  # noqa: E402
    DEFAULT_HOPS,
    DEFAULT_RESULTS,
    ENTITY_TYPES,
    MAX_HOPS,
    MAX_QUERY_LENGTH,
    MAX_RESULTS,
    GraphRetriever,
    GraphUnavailable,
    RetrievalError,
)

app = FastAPI(
    title="Company Brain retrieval",
    version="0.3.0",
    description=(
        "Evidence-graded dependency and impact investigation over the "
        "EnterpriseRAG-Bench knowledge graph. A graph path is a lead to "
        "investigate, not proof that a change will break something."
    ),
)

NEWLINE = chr(10)

_retriever: GraphRetriever | None = None
_service: InvestigationService | None = None


def retriever() -> GraphRetriever:
    global _retriever
    if _retriever is None:
        _retriever = GraphRetriever()
    return _retriever


def service() -> InvestigationService:
    """The shared service behind both investigation endpoints."""
    global _service
    if _service is None or _service.api is not retriever():
        _service = InvestigationService(retriever())
    return _service


def traversal_policy() -> str:
    """The server-chosen traversal policy name for this process.

    Server controlled and server controlled only: resolved from
    configuration, never from a request. `AppConfig` has already
    checked the name against the closed policy registry and refused an
    evaluation policy that was not explicitly enabled, so by the time
    a value reaches here it is a registered policy this deployment is
    allowed to run.

    Defaults to "production". A configuration mistake surfaces as a
    clear 500 from `_misconfigured` rather than a silent downgrade.
    """
    return load_config(require=False).traversal_policy


STANDARD_LIMITATIONS = [
    "Relationships are LLM-extracted. A Day 2 audit found one of three "
    "sampled relationships bound to the wrong target entity, so an "
    "'extracted_not_verified' claim may be incorrect.",
    "The graph covers 30 of 511,962 benchmark documents, from four of "
    "nine source types. Jira, Linear and Slack are absent.",
    "The dataset publishes no timestamps, URLs, authors or permissions, "
    "so none are returned.",
    "A path is a candidate for review, never proof that a change breaks "
    "anything.",
]


# -- Schemas -----------------------------------------------------------


class EntityOut(BaseModel):
    id: str
    name: str
    type: str
    aliases: list[str] = []
    description: str = ""
    document_count: int = 0


class SearchResponse(BaseModel):
    query: str
    count: int
    entities: list[EntityOut]
    limitations: list[str] = []


class HealthResponse(BaseModel):
    """API health and graph health, reported separately.

    `status` is the API answering at all. `graph_reachable` is a real
    query against FalkorDB. A UI must not infer either from the other:
    this endpoint responding says nothing about the graph.
    """

    status: Literal["ok", "degraded"]
    graph_reachable: bool
    graph: str
    entities: int | None = None
    documents: int | None = None
    relationships: int | None = None
    detail: str | None = None
    #: The traversal policy this deployment is actually running, so a
    #: UI can label production and evaluation modes honestly instead of
    #: guessing. Null when configuration could not be read -- "unknown"
    #: is a legitimate state and must not render as "production".
    traversal_policy: str | None = None
    evaluation_mode: bool | None = None
    #: Predicates this deployment will traverse. Shown so a reader can
    #: see what the policy label actually means.
    traversable_predicates: list[str] = []


class ImpactRequest(BaseModel):
    entity_id: str | None = Field(
        None, description="Resolved entity id. Preferred over `question`."
    )
    question: str | None = Field(
        None,
        max_length=MAX_QUERY_LENGTH,
        description=(
            "A name or short question. Resolved through entity lookup only; "
            "never translated into Cypher."
        ),
    )
    entity_type: str | None = Field(
        None, description=f"Optional filter. One of: {', '.join(ENTITY_TYPES)}"
    )
    hops: int = Field(DEFAULT_HOPS, ge=1, le=MAX_HOPS)
    limit: int = Field(DEFAULT_RESULTS, ge=1, le=MAX_RESULTS)
    include_context: bool = Field(
        True,
        description=(
            "Include one-hop weak/contextual relationships alongside "
            "impact candidates."
        ),
    )


class ImpactResponse(BaseModel):
    query: str
    resolved_entity: EntityOut | None = None
    ambiguities: list[EntityOut] = []
    impact_candidates: list[dict] = []
    context_relationships: list[dict] = []
    supporting_documents: list[dict] = []
    summary: str = ""
    limitations: list[str] = []



class InvestigationRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUERY_LENGTH * 2)
    mode: Literal["content", "impact", "auto"] | None = Field(
        None, description="Omit to let the deterministic router choose."
    )
    entity: str | None = Field(
        None, max_length=MAX_QUERY_LENGTH,
        description="Optional entity name or id to anchor an impact query.",
    )
    max_results: int = Field(DEFAULT_RESULTS, ge=1, le=MAX_RESULTS)
    hops: int = Field(DEFAULT_HOPS, ge=1, le=MAX_HOPS)
    retrieval_mode: Literal["lexical", "vector", "hybrid"] | None = Field(
        None,
        description=(
            "Content candidate generation. Omit for the lexical baseline. "
            "Does not affect graph traversal or the evidence policy."
        ),
    )


class InvestigationResponse(BaseModel):
    question: str
    mode_used: str
    routing_reason: str
    answer_status: str
    summary: str
    content_evidence: list[dict] = []
    impact_paths: list[dict] = []
    edge_evidence: list[dict] = []
    context_relationships: list[dict] = []
    resolved_entity: dict | None = None
    ambiguities: list[dict] = []
    claims: list[dict] = []
    limitations: list[str] = []
    retrieval_metadata: dict = {}


# -- Error handling ----------------------------------------------------


def _unavailable(exc: GraphUnavailable) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"error": "graph_unavailable", "message": str(exc)},
    )


def _bad_request(exc: RetrievalError) -> HTTPException:
    return HTTPException(
        status_code=400, detail={"error": "invalid_request", "message": str(exc)}
    )


def _misconfigured(exc: ConfigError) -> HTTPException:
    """A server configuration fault, reported as one.

    Not 400: the client did nothing wrong, and nothing it can change
    will fix it. Not a silent fall back to production either -- an
    operator who asked for an evaluation policy must not be handed
    production results believing they are evaluation results.
    """
    return HTTPException(
        status_code=500,
        detail={"error": "invalid_configuration", "message": str(exc)},
    )


# -- Endpoints ---------------------------------------------------------


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Reachability, graph size and active policy. No credentials."""
    info = retriever().health()
    try:
        policy_name = traversal_policy()
        policy = get_policy(policy_name)
        policy_fields = {
            "traversal_policy": policy.name,
            "evaluation_mode": not policy.production,
            "traversable_predicates": sorted(policy.traversable),
        }
    except (ConfigError, PolicyError):
        # Misconfigured is its own state. Reporting "production" here
        # would be the one lie this badge exists to prevent.
        policy_fields = {
            "traversal_policy": None,
            "evaluation_mode": None,
            "traversable_predicates": [],
        }
    return HealthResponse(
        status="ok" if info["graph_reachable"] else "degraded",
        **info,
        **policy_fields,
    )


@app.get("/entities/search", response_model=SearchResponse)
def search_entities(
    q: str = Query(..., min_length=1, max_length=MAX_QUERY_LENGTH),
    type: str | None = Query(None, description=f"One of: {', '.join(ENTITY_TYPES)}"),
    limit: int = Query(DEFAULT_RESULTS, ge=1, le=MAX_RESULTS),
) -> SearchResponse:
    try:
        found = retriever().search_entities(q, type, limit)
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except RetrievalError as exc:
        raise _bad_request(exc) from exc

    limitations = []
    if not found:
        limitations.append(
            f"No entity matched {q!r}. The graph holds 30 of 511,962 "
            "benchmark documents, so absence here is not absence in the corpus."
        )
    return SearchResponse(
        query=q,
        count=len(found),
        entities=[EntityOut(**c.to_dict()) for c in found],
        limitations=limitations,
    )


@app.get("/ambiguities")
def list_ambiguities() -> dict:
    """Names that exist under more than one entity type.

    Reported, never resolved automatically. Merging across types is
    forbidden by R3, and no source evidence selects one type, so a
    human decides.
    """
    try:
        found = retriever().ambiguities()
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    return {
        "count": len(found),
        "ambiguities": found,
        "limitations": [
            "Cross-type ambiguity is preserved, not resolved. Querying one "
            "of these names returns candidates rather than a single entity.",
        ],
    }


@app.post("/investigations/impact", response_model=ImpactResponse)
def investigate_impact(request: ImpactRequest) -> ImpactResponse:
    """What might be affected by a change to this entity.

    Returns candidates for review. Impact candidates are restricted to
    direction-consistent paths whose every edge is a dependency-bearing
    predicate with a supporting fact and a reachable source document.
    Everything else is returned separately as context.
    """
    if not request.entity_id and not request.question:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_request",
                "message": "provide either 'entity_id' or 'question'",
            },
        )
    try:
        policy = traversal_policy()
    except ConfigError as exc:
        raise _misconfigured(exc) from exc

    api = retriever()
    query_text = request.question or request.entity_id or ""

    # -- resolve -------------------------------------------------------
    try:
        if request.entity_id:
            entity = api.get_entity(request.entity_id)
            if entity is None:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "error": "entity_not_found",
                        "message": f"no entity with id {request.entity_id!r}",
                    },
                )
            resolved = EntityOut(
                id=entity["id"],
                name=entity["name"],
                type=entity["type"],
                aliases=entity["aliases"],
                description=entity["description"],
                document_count=len(entity["document_ids"]),
            )
            ambiguous: list = []
        else:
            candidate, candidates = api.resolve(request.question, request.entity_type)
            if candidate is None and not candidates:
                return ImpactResponse(
                    query=query_text,
                    summary=(
                        f"No entity in the graph matches {query_text!r}. No "
                        "impact can be assessed."
                    ),
                    limitations=[
                        "The entity was not found. It may exist in the wider "
                        "corpus, which is not ingested."
                    ]
                    + STANDARD_LIMITATIONS,
                )
            if candidate is None:
                return ImpactResponse(
                    query=query_text,
                    ambiguities=[EntityOut(**c.to_dict()) for c in candidates],
                    summary=(
                        f"{query_text!r} matches {len(candidates)} entities. "
                        "Choose one by 'entity_id' and retry; no impact was "
                        "assessed, to avoid picking the wrong one."
                    ),
                    limitations=STANDARD_LIMITATIONS,
                )
            resolved = EntityOut(**candidate.to_dict())
            ambiguous = []
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except RetrievalError as exc:
        raise _bad_request(exc) from exc

    # -- retrieve ------------------------------------------------------
    try:
        paths = api.impact_paths(
            resolved.id, hops=request.hops, limit=request.limit,
            policy=policy,
        )
        context = (
            api.one_hop(resolved.id, limit=request.limit)
            if request.include_context
            else []
        )
        evidence = api.evidence_for(resolved.id, limit=10)
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except RetrievalError as exc:
        raise _bad_request(exc) from exc

    impact = [p for p in paths if p["supports_impact_claim"]]
    downgraded = [p for p in paths if not p["supports_impact_claim"]]

    from evidence import claim_to_dict

    weak = [
        claim_to_dict(c)
        for c in context
        if not claim_to_dict(c)["supports_impact_claim"]
    ]

    limitations = list(STANDARD_LIMITATIONS)
    if downgraded:
        limitations.append(
            f"{len(downgraded)} path(s) were found but excluded from impact: "
            "their edges do not form a consistent direction, so the endpoints "
            "share a neighbour rather than depending on one another."
        )
    if weak:
        limitations.append(
            f"{len(weak)} one-hop relationship(s) are weak or contextual "
            "(generic RELATED_TO, or organisational rather than dependency) "
            "and cannot support an impact claim on their own."
        )
    if not impact:
        limitations.append(
            "No dependency-bearing path was found. That is not evidence that "
            "nothing depends on this entity -- only that this graph records "
            f"none via {sorted(DEPENDENCY_PREDICATES)}."
        )

    if impact:
        endpoints = sorted({p["endpoint"]["name"] for p in impact if p["endpoint"]})
        summary = (
            f"{len(impact)} path(s) suggest {resolved.name} is connected to "
            f"{len(endpoints)} entit{'y' if len(endpoints) == 1 else 'ies'} "
            f"worth reviewing: {', '.join(endpoints[:8])}"
            f"{'...' if len(endpoints) > 8 else ''}. "
            "These are candidates for review, not confirmed breakages; each "
            "carries its supporting fact and source document."
        )
    else:
        summary = (
            f"No dependency-bearing path was found from {resolved.name} within "
            f"{request.hops} hop(s). Any relationships listed under context are "
            "too weak to support an impact claim."
        )

    return ImpactResponse(
        query=query_text,
        resolved_entity=resolved,
        ambiguities=ambiguous,
        impact_candidates=impact,
        context_relationships=weak,
        supporting_documents=evidence,
        summary=summary,
        limitations=limitations,
    )


@app.post("/investigations", response_model=InvestigationResponse)
def investigate(request: InvestigationRequest) -> InvestigationResponse:
    """Content retrieval, graph impact, or both.

    Additive: the existing endpoints are unchanged and share the same
    underlying service. Every claim cites the evidence ids it rests on;
    a claim with no evidence is labelled `inferred_hypothesis`.
    """
    try:
        policy = traversal_policy()
    except ConfigError as exc:
        raise _misconfigured(exc) from exc
    try:
        result = service().investigate(
            question=request.question,
            mode=request.mode,
            entity=request.entity,
            max_results=request.max_results,
            hops=request.hops,
            retrieval_mode=request.retrieval_mode,
            policy=policy,
        )
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except RetrievalError as exc:
        raise _bad_request(exc) from exc
    return InvestigationResponse(**result)


class AskRequest(BaseModel):
    """A question for the agent.

    Deliberately one field. The policy, the graph and the tools are all
    server decisions -- a client that could choose them could choose a
    looser traversal, which is the thing the policy registry exists to
    prevent.
    """

    question: str = Field(..., min_length=1, max_length=MAX_QUERY_LENGTH * 2)


class AskResponse(BaseModel):
    question: str
    answer: str
    #: answered | abstained | refused
    status: str
    #: Ids the answer actually cites, in the order it cites them.
    evidence_ids: list[str] = []
    #: Everything retrieved, cited or not, so a reader can see what was
    #: available and judge what the agent left out.
    available_evidence_ids: list[str] = []
    #: id -> passage, document, verification state. Without this a
    #: citation is a string the reader cannot check.
    evidence: dict = {}
    tool_calls: list[dict] = []
    violations: list[str] = []
    limitations: list[str] = []


_agent = None


def agent():
    """The shared agent. Built on first use, because it needs a key."""
    global _agent
    if _agent is None or _agent.api is not retriever():
        from agent import GroundedAgent

        _agent = GroundedAgent(retriever=retriever())
    return _agent


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest) -> AskResponse:
    """Ask in plain language; get an answer that cites its sources.

    Slower than the other endpoints -- it makes several model calls --
    and that is the trade. The model routes and writes; it is never a
    source. Every id in the answer is verified against what the tools
    returned, so a `refused` status means the agent tried to cite
    something that does not exist and the answer was withheld.

    `abstained` is a success, not a failure: it means the documents do
    not answer the question and the agent declined to improvise.
    """
    try:
        result = agent().ask(request.question)
    except ConfigError as exc:
        raise _misconfigured(exc) from exc
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except RetrievalError as exc:
        raise _bad_request(exc) from exc

    payload = result.to_dict()
    payload["limitations"] = STANDARD_LIMITATIONS
    return AskResponse(**payload)


@app.post("/ask/stream")
def ask_stream(request: AskRequest):
    """The same answer as POST /ask, reported as it happens.

    Newline-delimited JSON, one event per line::

        {"type": "thinking", "round": 1}
        {"type": "tool_start", "name": "who_owns", ...}
        {"type": "tool_end", "name": "who_owns", "summary": "found", ...}
        {"type": "answer", ...}          the full AskResponse payload
        {"type": "error", "error": ..., "message": ...}

    Checking citations takes seconds, and a spinner hides what those
    seconds buy. Streaming the tool calls shows a reader that the
    answer came from somewhere.

    The agent is synchronous, so it runs on a worker thread and pushes
    events through a queue. A client that disconnects simply stops
    reading; the run finishes on its thread and is discarded.
    """
    import queue
    import threading

    from fastapi.responses import StreamingResponse

    events: queue.Queue = queue.Queue()
    done = object()

    def run():
        try:
            result = agent().ask(
                request.question, on_event=events.put)
            payload = result.to_dict()
            payload["limitations"] = STANDARD_LIMITATIONS
            events.put({"type": "answer", **payload})
        except ConfigError as exc:
            events.put({"type": "error", "error": "invalid_configuration",
                        "message": str(exc)})
        except GraphUnavailable as exc:
            events.put({"type": "error", "error": "graph_unavailable",
                        "message": str(exc)})
        except RetrievalError as exc:
            events.put({"type": "error", "error": "invalid_request",
                        "message": str(exc)})
        except Exception as exc:  # noqa: BLE001
            # Never strand a client on an open stream.
            events.put({"type": "error", "error": "internal",
                        "message": f"{type(exc).__name__}: {exc}"})
        finally:
            events.put(done)

    threading.Thread(target=run, daemon=True).start()

    def body():
        while True:
            event = events.get()
            if event is done:
                return
            yield json.dumps(event, default=str) + NEWLINE

    return StreamingResponse(body(), media_type="application/x-ndjson")


@app.get("/content/search")
def search_content_endpoint(
    q: str = Query(..., min_length=1, max_length=MAX_QUERY_LENGTH * 2),
    limit: int = Query(10, ge=1, le=MAX_RESULTS),
    mode: Literal["lexical", "vector", "hybrid"] | None = Query(
        None,
        description=(
            "Candidate generation. Omit for the lexical baseline, which "
            "remains the default."
        ),
    ),
) -> dict:
    """Chunk-level passage retrieval with exact provenance.

    `mode` is additive: omitting it preserves the previous behaviour
    exactly.
    """
    try:
        result = retriever().search_content(q, limit=limit, mode=mode)
    except GraphUnavailable as exc:
        raise _unavailable(exc) from exc
    except (RetrievalError, ContentError) as exc:
        raise _bad_request(exc) from exc
    return result.to_dict()
