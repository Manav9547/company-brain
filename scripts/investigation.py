"""Shared investigation service: content retrieval, graph impact, or both.

One service behind both the existing `/investigations/impact` endpoint
and the new `/investigations`. The two retrieval paths stay separate and
composable:

* **content** -- find source passages. Answers without any graph path.
* **impact**  -- resolve an entity, traverse allowlisted predicates,
                 attach the source passage for every edge.
* **auto**    -- a deterministic, explainable router picks one or both.

Every atomic claim carries the evidence ids it rests on. A claim with no
evidence is labelled `inferred_hypothesis` or omitted; it is never
presented as a finding.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from content_retrieval import ContentResult  # noqa: E402
from evidence import DEPENDENCY_PREDICATES, claim_to_dict  # noqa: E402
from retrieval import (  # noqa: E402
    DEFAULT_HOPS,
    DEFAULT_RESULTS,
    MAX_HOPS,
    MAX_RESULTS,
    GraphRetriever,
    RetrievalError,
)


class Mode(str, Enum):
    CONTENT = "content"
    IMPACT = "impact"
    AUTO = "auto"


class AnswerStatus(str, Enum):
    ANSWERED = "answered"
    PARTIAL = "partial"
    ABSTAINED = "abstained"


class ClaimStatus(str, Enum):
    SOURCE_SUPPORTED = "source_supported"
    EXTRACTED_NOT_VERIFIED = "extracted_not_verified"
    WEAK_CONTEXTUAL = "weak_contextual"
    INFERRED_HYPOTHESIS = "inferred_hypothesis"
    ABSTAINED = "abstained"


# Wording that signals the asker wants a dependency/impact answer rather
# than a passage. Deterministic and listed here so the routing decision
# can be explained, not inferred from a model.
IMPACT_CUES = (
    "depend", "depends", "dependency", "dependencies", "impact", "affect",
    "affects", "affected", "break", "breaks", "downstream", "upstream",
    "blast radius", "what uses", "who uses", "consumers of", "rely", "relies",
    "if i change", "if we change", "knock-on",
)

CONTENT_CUES = (
    "what is", "what are", "how does", "how do", "how is", "why", "when",
    "which", "describe", "explain", "value", "threshold", "setting",
    "settings", "formula", "status code", "retention", "default",
)

STANDARD_LIMITATIONS = [
    "Relationships are LLM-extracted. A Day 2 audit found one of three "
    "sampled relationships bound to the wrong target entity.",
    "Of 45 dependency-predicate edges, only 12 have sentence-level source "
    "support; 33 are in reports/dependency_binding_review.jsonl awaiting "
    "human review.",
    "The graph covers 30 of 511,962 benchmark documents, four of nine "
    "source types. Jira, Linear and Slack are absent.",
    "The dataset publishes no timestamps, URLs, authors or permissions, so "
    "none are returned.",
    "A graph path is a candidate for review, never proof that a change "
    "breaks anything.",
]


@dataclass
class Claim:
    """One atomic statement, with the evidence it rests on."""

    text: str
    status: ClaimStatus
    evidence_ids: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "claim": self.text,
            "status": self.status.value,
            "evidence_ids": self.evidence_ids,
            "detail": self.detail,
        }


def route(question: str, entity: str | None) -> tuple[Mode, str]:
    """Pick a mode, and say why. Deterministic, no model involved."""
    lowered = (question or "").casefold()
    impact_hit = next((c for c in IMPACT_CUES if c in lowered), None)
    content_hit = next((c for c in CONTENT_CUES if c in lowered), None)

    if entity and not content_hit:
        return Mode.IMPACT, f"an entity ({entity!r}) was given and the question reads as an impact query"
    if impact_hit and content_hit:
        return Mode.AUTO, (
            f"the question contains both an impact cue ({impact_hit!r}) and a "
            f"content cue ({content_hit!r}), so both paths run"
        )
    if impact_hit:
        return Mode.IMPACT, f"the question contains the impact cue {impact_hit!r}"
    if content_hit:
        return Mode.CONTENT, f"the question contains the content cue {content_hit!r}"
    return Mode.AUTO, (
        "no decisive cue; content retrieval runs first and the graph is "
        "consulted only if an entity resolves"
    )


class InvestigationService:
    """Composes content retrieval and graph traversal."""

    def __init__(self, retriever: GraphRetriever | None = None):
        self.api = retriever or GraphRetriever()

    # -- content ------------------------------------------------------

    def _content(self, question: str, max_results: int) -> ContentResult:
        return self.api.search_content(question, limit=max_results)

    def _content_claims(self, result: ContentResult) -> list[Claim]:
        claims: list[Claim] = []
        for item in result.evidence[:5]:
            if item.status.value == "incomplete":
                continue
            qualifier_note = (
                f" The passage contains qualifying language "
                f"({', '.join(item.qualifiers_present)}); read it in full."
                if item.qualifiers_present
                else ""
            )
            weak = not item.specific_terms_matched
            claims.append(
                Claim(
                    text=(
                        f"{item.document_title or item.document_id} contains a "
                        f"passage matching this question"
                        + (f" under {item.source_locator!r}" if item.source_locator else "")
                        + "."
                    ),
                    status=(
                        ClaimStatus.WEAK_CONTEXTUAL
                        if weak
                        else ClaimStatus.SOURCE_SUPPORTED
                    ),
                    evidence_ids=[item.evidence_id],
                    detail=(
                        "The passage is a verbatim excerpt of the stored chunk."
                        + qualifier_note
                        + (
                            " No specific query term appears in it, so the match "
                            "is lexically weak."
                            if weak
                            else ""
                        )
                    ),
                )
            )
        return claims

    # -- impact -------------------------------------------------------

    def _impact(self, question: str, entity: str | None, hops: int, max_results: int):
        """Resolve a target, then traverse.

        An explicit `entity` is resolved directly. A bare question is
        not: "What depends on Redwood API?" is not an entity name, so
        it is first reduced to the entities it mentions, using the
        closed-vocabulary linker. Only then is the graph queried.
        """
        if entity:
            resolved, candidates = self.api.resolve(entity)
        else:
            resolved, candidates = self.api.resolve(question)
            if resolved is None and not candidates:
                linked = self.api.link_entities(question, limit=5)
                if len(linked) == 1:
                    resolved = linked[0]
                elif linked:
                    # Prefer the most distinctive mention: the longest
                    # name, then the one seen in most documents.
                    best = max(
                        linked, key=lambda c: (len(c.name), c.document_count)
                    )
                    rivals = [
                        c
                        for c in linked
                        if len(c.name) == len(best.name) and c.id != best.id
                    ]
                    if rivals:
                        candidates = linked
                    else:
                        resolved = best
        if resolved is None:
            return None, candidates, [], []

        paths = self.api.impact_paths(resolved.id, hops=hops, limit=max_results)
        context = [
            claim_to_dict(c) for c in self.api.one_hop(resolved.id, limit=max_results)
        ]
        return resolved, candidates, paths, [c for c in context if not c["supports_impact_claim"]]

    def _impact_claims(self, paths, evidence_by_edge) -> list[Claim]:
        claims: list[Claim] = []
        for path in paths:
            if not path["supports_impact_claim"]:
                continue
            names = [n["name"] for n in path["entities"]]
            ids = [
                evidence_by_edge.get(
                    f"{rel['source']['id']}|{rel['rel_type']}|{rel['target']['id']}"
                )
                for rel in path["relationships"]
            ]
            ids = [i for i in ids if i]
            status = (
                ClaimStatus.EXTRACTED_NOT_VERIFIED
                if ids
                else ClaimStatus.INFERRED_HYPOTHESIS
            )
            claims.append(
                Claim(
                    text=(
                        f"{names[-1]} may be worth reviewing if {names[0]} "
                        f"changes, via {' -> '.join(names)}."
                    ),
                    status=status,
                    evidence_ids=ids,
                    detail=(
                        f"Path shape {path['path_shape']}; every edge uses a "
                        f"dependency predicate. "
                        + (
                            "Each edge cites a source passage."
                            if ids
                            else "No source passage was recoverable for this "
                            "path, so it is a hypothesis only."
                        )
                    ),
                )
            )
        return claims

    # -- the entry point ----------------------------------------------

    def investigate(
        self,
        question: str,
        mode: str | None = None,
        entity: str | None = None,
        max_results: int | None = None,
        hops: int | None = None,
    ) -> dict:
        if not question or not question.strip():
            raise RetrievalError("question must be a non-empty string")
        limit = min(max_results or DEFAULT_RESULTS, MAX_RESULTS)
        depth = min(hops or DEFAULT_HOPS, MAX_HOPS)

        if mode in (None, "", Mode.AUTO.value):
            chosen, reason = route(question, entity)
        else:
            try:
                chosen = Mode(mode)
            except ValueError as exc:
                raise RetrievalError(
                    f"unknown mode {mode!r}; use content, impact or auto"
                ) from exc
            reason = f"mode was requested explicitly as {chosen.value!r}"

        content_result: ContentResult | None = None
        resolved = None
        candidates: list = []
        paths: list = []
        context: list = []
        claims: list[Claim] = []

        run_content = chosen in (Mode.CONTENT, Mode.AUTO)
        run_impact = chosen in (Mode.IMPACT, Mode.AUTO)

        if run_content:
            content_result = self._content(question, limit)
            claims.extend(self._content_claims(content_result))

        if run_impact:
            resolved, candidates, paths, context = self._impact(
                question, entity, depth, limit
            )

        # Attach a source passage to every impact edge, so an impact
        # claim can cite evidence ids just as a content claim does.
        evidence_by_edge: dict[str, str] = {}
        edge_evidence: list[dict] = []
        for path in paths:
            for rel in path["relationships"]:
                key = f"{rel['source']['id']}|{rel['rel_type']}|{rel['target']['id']}"
                # The same edge can appear in several paths. Look the
                # passage up once, but stamp the id onto every copy --
                # an early `continue` here left later copies uncited.
                if key not in evidence_by_edge:
                    passage = self._edge_passage(rel)
                    if passage:
                        evidence_by_edge[key] = passage["evidence_id"]
                        edge_evidence.append(passage)
                rel["evidence_id"] = evidence_by_edge.get(key)
        claims.extend(self._impact_claims(paths, evidence_by_edge))

        impact_claims = [c for c in claims if c.status is not ClaimStatus.WEAK_CONTEXTUAL]
        has_content = bool(content_result and content_result.evidence)
        has_impact = any(p["supports_impact_claim"] for p in paths)

        if not has_content and not has_impact:
            status = AnswerStatus.ABSTAINED
        elif has_content and has_impact:
            status = AnswerStatus.ANSWERED
        else:
            status = AnswerStatus.PARTIAL

        limitations = list(STANDARD_LIMITATIONS)
        if content_result and content_result.abstained:
            limitations.append(
                f"Content retrieval abstained: {content_result.abstain_reason}"
            )
        if content_result:
            limitations.extend(content_result.limitations)
        if candidates:
            limitations.append(
                f"{question!r} matches {len(candidates)} entities across types; "
                "no impact was assessed to avoid choosing the wrong one."
            )
        downgraded = [p for p in paths if not p["supports_impact_claim"]]
        if downgraded:
            limitations.append(
                f"{len(downgraded)} graph path(s) were found but excluded from "
                "impact: either a non-dependency predicate or a non-chain shape."
            )

        return {
            "question": question,
            "mode_used": chosen.value,
            "routing_reason": reason,
            "answer_status": status.value,
            "summary": self._summary(status, chosen, content_result, paths, candidates),
            "content_evidence": (
                [e.to_dict() for e in content_result.evidence] if content_result else []
            ),
            "impact_paths": paths,
            "edge_evidence": edge_evidence,
            "context_relationships": context,
            "resolved_entity": resolved.to_dict() if resolved else None,
            "ambiguities": [c.to_dict() for c in candidates],
            "claims": [c.to_dict() for c in claims],
            "limitations": limitations,
            "retrieval_metadata": {
                "content_method": content_result.method if content_result else None,
                "content_abstained": bool(content_result and content_result.abstained),
                "graph_hops": depth,
                "max_results": limit,
                "traversable_predicates": sorted(DEPENDENCY_PREDICATES),
                "query_terms": (
                    {
                        "specific": list(content_result.terms.specific),
                        "generic": list(content_result.terms.generic),
                    }
                    if content_result
                    else None
                ),
            },
        }

    def _edge_passage(self, rel: dict) -> dict | None:
        """A verbatim passage supporting one graph edge, if recoverable."""
        from content_retrieval import evidence_id, find_heading

        names = (rel["source"]["name"], rel["target"]["name"])
        chunks = list(
            self.api._run(
                "chunk_texts_for_entity", {"id": rel["source"]["id"], "limit": 10}
            )
        )
        seen = {chunk_id for chunk_id, _ in chunks}
        chunks += [
            row
            for row in self.api._run(
                "chunk_texts_for_entity", {"id": rel["target"]["id"], "limit": 10}
            )
            if row[0] not in seen
        ]
        for chunk_id, text in chunks:
            if not text:
                continue
            lowered = text.casefold()
            positions = [lowered.find(n.casefold()) for n in names if n and n.casefold() in lowered]
            if not positions:
                continue
            start = max(0, min(positions) - 150)
            end = min(len(text), max(positions) + 350)
            passage = text[start:end]
            if passage not in text:
                continue
            return {
                "evidence_id": evidence_id(chunk_id, start, end),
                "chunk_id": chunk_id,
                "document_ids": rel["provenance"]["document_ids"],
                "document_titles": rel["provenance"]["document_titles"],
                "source_types": rel["provenance"]["source_types"],
                "passage": passage,
                "source_locator": find_heading(text, start),
                "supports": f"{names[0]} -[{rel['rel_type']}]-> {names[1]}",
                "status": "exact_passage",
                "caveat": (
                    "The passage is verbatim from the chunk. It shows the "
                    "entities in context; it is not proof that the predicate "
                    "is correct."
                ),
            }
        return None

    @staticmethod
    def _summary(status, mode, content_result, paths, candidates) -> str:
        if candidates:
            return (
                f"The name matches {len(candidates)} entities of different "
                "types. Choose one and retry; no impact was assessed."
            )
        if status is AnswerStatus.ABSTAINED:
            if content_result and content_result.abstain_reason:
                return (
                    "No supporting source passage was found and no dependency "
                    f"path resolved. {content_result.abstain_reason}."
                )
            return (
                "Nothing in the ingested corpus supports an answer to this "
                "question."
            )
        parts = []
        if content_result and content_result.evidence:
            top = content_result.evidence[0]
            parts.append(
                f"{len(content_result.evidence)} source passage(s) found; the "
                f"best match is in {top.document_title or top.document_id}"
                + (f" under {top.source_locator!r}" if top.source_locator else "")
                + "."
            )
        impact = [p for p in paths if p["supports_impact_claim"]]
        if impact:
            endpoints = sorted({p["endpoint"]["name"] for p in impact if p["endpoint"]})
            parts.append(
                f"{len(impact)} dependency path(s) suggest reviewing: "
                f"{', '.join(endpoints[:6])}. These are candidates, not "
                "confirmed breakages."
            )
        return " ".join(parts) or "No supported finding."
