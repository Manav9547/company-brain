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
from relationship_validator import validate_with_fallback  # noqa: E402
from retrieval import (  # noqa: E402
    DEFAULT_HOPS,
    DEFAULT_RESULTS,
    MAX_HOPS,
    MAX_RESULTS,
    GraphRetriever,
    RetrievalError,
)


def mentions(text: str, name: str) -> bool:
    """Whether `text` names `name`, respecting word boundaries.

    Naive substring matching over-matches badly on short entity names:
    "Hosted" appears inside "hosted service", "SRE" inside "SREs",
    "Private" inside "Private Deployments". Each of those is a
    different entity in this graph, so a substring hit would invent
    co-occurrence that the source does not support.

    Boundaries are non-word characters, so punctuation and angle
    brackets still delimit a match ("<customer>" matches "customer").
    """
    if not name or not text:
        return False
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def find_mention(text: str, name: str) -> int:
    """Offset of the first word-boundary mention, or -1."""
    if not name or not text:
        return -1
    found = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
    return found.start() if found else -1


# A lexical hit is not relevance. The audit found qst_0025 returning a
# passage about autoscaling variance and qst_0033 one about P0/P1
# severity -- neither related to its question -- while the response
# still reported `partial`, implying the source answered.
#
# The gate below is deliberately weak rather than strict: it asks only
# that a passage carry at least one *distinctive* query term. That
# still admits paraphrases of the surrounding sentence, which a
# stricter "must contain the answer" rule would reject. Requiring a
# question's exact words would be brittle and would discard correct
# paraphrased evidence.
MIN_SPECIFIC_TERMS_FOR_RELEVANCE = 1

# Share of the question's distinctive terms a passage must carry.
#
# HONESTY NOTE: this threshold is *tuned*, not derived. Measured term
# coverage of the top passage across the eight benchmark questions:
#
#     answer-bearing   qst_0074 0.38  qst_0089 0.45
#                      qst_0125 0.38  qst_0189 0.35
#     not answer-bearing
#                      qst_0025 0.17  qst_0232 0.14
#                      qst_0041 0.29  qst_0033 0.36
#
# 0.30 keeps all four answer-bearing cases and rejects three of the
# four others; qst_0033 (0.36) still passes. Eight observations with
# one known misclassification is weak evidence for any cutoff, so this
# is a conservative heuristic to stop the worst overclaiming, not a
# calibrated relevance model. It should be revisited against a larger
# question set, and it is a prime candidate for replacement by
# semantic scoring over the existing chunk vector index.
MIN_TERM_COVERAGE_FOR_RELEVANCE = 0.30


def term_coverage(item, total_specific: int) -> float:
    """Fraction of the question's distinctive terms present in a passage."""
    if total_specific <= 0:
        return 0.0
    return len(item.specific_terms_matched) / total_specific


def relevant_evidence(items, total_specific: int) -> list:
    """Passages carrying enough of the question to address it.

    Deliberately permissive about wording: it counts distinctive query
    terms, not the answer, so a passage that paraphrases the answer
    still qualifies as long as it is about the right subject.
    """
    return [
        item
        for item in items
        if len(item.specific_terms_matched) >= MIN_SPECIFIC_TERMS_FOR_RELEVANCE
        and term_coverage(item, total_specific) >= MIN_TERM_COVERAGE_FOR_RELEVANCE
    ]



# -- Impact trust contract ---------------------------------------------
#
# Deliberately several fields rather than one boolean. A path can pass
# the mechanical endpoint-binding rule and still assert a semantically
# wrong predicate, so "has evidence" and "is verified" must never
# collapse into the same flag.
#
#   relationship_evidence  did a sentence name both endpoints?
#   verification_status    has a human reviewed predicate + direction?
#   path_evidence_status   does EVERY hop pass the endpoint rule?
#   contains_unverified_edges
#   claim_status           source_backed | inferred_hypothesis |
#                          insufficient_evidence

class VerificationStatus(str, Enum):
    EXTRACTED_NOT_VERIFIED = "extracted_not_verified"
    """Default for every edge. No human has checked predicate,
    direction or entity identity."""

    HUMAN_REVIEWED = "human_reviewed"
    """A recorded review exists. Nothing in the graph reaches this
    state today; the review ledger holds proposals, not confirmations."""


class PathEvidenceStatus(str, Enum):
    ALL_HOPS_ENDPOINT_BOUND = "all_hops_endpoint_bound"
    PARTIAL_ENDPOINT_BINDING = "partial_endpoint_binding"
    NO_ENDPOINT_BINDING = "no_endpoint_binding"


ENDPOINT_BINDING_CAVEAT = (
    "Endpoint binding means a sentence in the cited source names both "
    "entities. It is NOT semantic verification: it does not establish "
    "the predicate, the direction, or that the mention refers to this "
    "entity rather than a same-named one."
)


class Mode(str, Enum):
    CONTENT = "content"
    IMPACT = "impact"
    AUTO = "auto"


class AnswerStatus(str, Enum):
    ANSWERED = "answered"
    PARTIAL = "partial"
    ABSTAINED = "abstained"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    """Passages were retrieved but none carries a distinctive query
    term, so nothing here can be said to address the question."""


class RetrievalOutcome(str, Enum):
    """Why an answer status was reached. Reported for evaluation."""

    NO_MATCH = "no_match"
    IRRELEVANT_MATCH = "irrelevant_match"
    RELEVANT_PASSAGE = "relevant_passage"
    AMBIGUOUS_ENTITY = "ambiguous_entity"
    GENERIC_QUERY = "generic_query"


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

    def _content(
        self, question: str, max_results: int, mode=None
    ) -> ContentResult:
        return self.api.search_content(question, limit=max_results, mode=mode)

    def _content_claims_from(self, items) -> list[Claim]:
        """Claims for passages that passed the relevance gate."""
        claims: list[Claim] = []
        for item in items[:5]:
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

    def _impact(self, question: str, entity: str | None, hops: int,
                max_results: int, policy=None):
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

        paths = self.api.impact_paths(
            resolved.id, hops=hops, limit=max_results, policy=policy)
        context = [
            claim_to_dict(c) for c in self.api.one_hop(resolved.id, limit=max_results)
        ]
        return resolved, candidates, paths, [c for c in context if not c["supports_impact_claim"]]

    def _impact_claims(
        self, paths, evidence_by_edge, shows_relationship
    ) -> list[Claim]:
        """One claim per impact path, graded by its weakest hop.

        A claim is only as good as the worst-evidenced edge in its
        chain. A path where some hop has context but no sentence naming
        both endpoints is reported as a hypothesis, not as an
        extraction-backed finding -- citing it otherwise is exactly the
        overclaim the audit found.
        """
        claims: list[Claim] = []
        for path in paths:
            if not path["supports_impact_claim"]:
                continue
            names = [n["name"] for n in path["entities"]]
            keys = [
                f"{rel['source']['id']}|{rel['rel_type']}|{rel['target']['id']}"
                for rel in path["relationships"]
            ]
            ids = [evidence_by_edge[k] for k in keys if k in evidence_by_edge]
            shown = sum(1 for k in keys if shows_relationship.get(k))
            total = len(keys)

            if total and shown == total:
                status = ClaimStatus.EXTRACTED_NOT_VERIFIED
                evidence_note = (
                    f"All {total} edge(s) cite a sentence naming both "
                    "endpoints. That locates each pair in the source; it "
                    "does not establish the predicate or direction."
                )
            elif ids:
                status = ClaimStatus.INFERRED_HYPOTHESIS
                evidence_note = (
                    f"Only {shown} of {total} edge(s) cite a sentence naming "
                    "both endpoints. The remaining hop(s) have verbatim "
                    "context but nothing showing the relationship, so this "
                    "chain is a hypothesis."
                )
            else:
                status = ClaimStatus.INFERRED_HYPOTHESIS
                evidence_note = (
                    "No source passage was recoverable for this path, so it "
                    "is a hypothesis only."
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
                        f"dependency predicate. {evidence_note}"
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
        retrieval_mode=None,
        policy=None,
    ) -> dict:
        """``policy`` defaults to the production traversal policy.

        It is not reachable from the HTTP layer: no request model has a
        field for it, which `test_the_api_cannot_select_a_policy` pins.
        Offline evaluation code passes a registered policy by name.
        """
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
            content_result = self._content(question, limit, retrieval_mode)

        if run_impact:
            resolved, candidates, paths, context = self._impact(
                question, entity, depth, limit, policy=policy
            )

        # Attach a source passage to every impact edge, so an impact
        # claim can cite evidence ids just as a content claim does.
        evidence_by_edge: dict[str, str] = {}
        evidence_detail: dict[str, dict] = {}
        shows_relationship: dict[str, bool] = {}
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
                        evidence_detail[key] = passage
                        shows_relationship[key] = passage["shows_relationship"]
                        edge_evidence.append(passage)
                rel["evidence_id"] = evidence_by_edge.get(key)
                rel["evidence_shows_relationship"] = shows_relationship.get(key, False)
                self._attach_edge_diagnostics(rel, evidence_detail.get(key))
        claims.extend(
            self._impact_claims(paths, evidence_by_edge, shows_relationship)
        )

        for path in paths:
            rels = path["relationships"]
            shown = sum(1 for r in rels if r.get("evidence_shows_relationship"))
            path["edges_with_relationship_evidence"] = shown
            path["edge_count"] = len(rels)
            path["fully_evidenced"] = bool(rels) and shown == len(rels)

            # -- trust contract, per path --
            if not rels or shown == 0:
                evidence_status = PathEvidenceStatus.NO_ENDPOINT_BINDING
            elif shown == len(rels):
                evidence_status = PathEvidenceStatus.ALL_HOPS_ENDPOINT_BOUND
            else:
                evidence_status = PathEvidenceStatus.PARTIAL_ENDPOINT_BINDING
            path["path_evidence_status"] = evidence_status.value

            for rel in rels:
                rel["relationship_evidence"] = bool(
                    rel.get("evidence_shows_relationship")
                )
                rel["verification_status"] = (
                    VerificationStatus.EXTRACTED_NOT_VERIFIED.value
                )
            path["contains_unverified_edges"] = any(
                rel["verification_status"]
                != VerificationStatus.HUMAN_REVIEWED.value
                for rel in rels
            )
            # source_backed is the strongest thing this system says
            # about a path, so it now requires more than endpoint
            # binding: every hop's predicate must also be verified
            # against its own sentence.
            #
            # Before this, a path could read source_backed while an
            # edge inside it read predicate_verified: false -- both
            # accurate under their own definitions, and badly
            # misleading together. Measured on the benchmark, 2 of 4
            # source_backed paths contained such an edge.
            #
            # A path that loses source_backed here becomes
            # inferred_hypothesis, not a denial: the relationship may
            # well hold, it simply is not established by the cited
            # sentence.
            all_predicates_verified = bool(rels) and all(
                r.get("predicate_verified") for r in rels)
            path["all_predicates_verified"] = all_predicates_verified
            path["claim_status"] = (
                "source_backed"
                if (evidence_status is PathEvidenceStatus.ALL_HOPS_ENDPOINT_BOUND
                    and all_predicates_verified)
                else "inferred_hypothesis"
            )
            path["caveat"] = ENDPOINT_BINDING_CAVEAT

            # -- a hop the source argues against cannot carry impact --
            #
            # supports_impact_claim is decided during traversal, from
            # the predicate, the evidence level and endpoint
            # grounding. None of those reads the sentence, so
            # "Checkout API does not depend on Reporting Warehouse"
            # produced a DEPENDS_ON edge the traversal happily marked
            # supportive while the edge diagnostic said
            # predicate_verified: false.
            #
            # Only two verdicts are treated as disqualifying, and the
            # distinction is deliberate:
            #
            #   negated   - the sentence denies the relationship
            #   uncertain - it is hypothetical, planned or requested
            #
            # Both are evidence *against* a present-tense dependency.
            # A merely unestablished edge (no cue found, one endpoint
            # missing) is absence of evidence and is left alone: it
            # already shows as inferred_hypothesis, and downgrading it
            # here would assert the relationship is false, which the
            # evidence does not support.
            contradicted = [
                r for r in rels
                if r.get("predicate_polarity") in ("negated", "uncertain")
            ]
            if contradicted and path.get("supports_impact_claim"):
                path["supports_impact_claim"] = False
                path["claim_status"] = "insufficient_evidence"
                path["impact_blocked_by"] = [
                    {
                        "edge": f"{r['source']['name']} -{r['rel_type']}-> "
                                f"{r['target']['name']}",
                        "polarity": r.get("predicate_polarity"),
                        "reason": r.get("predicate_reason"),
                    }
                    for r in contradicted
                ]

        impact_claims = [c for c in claims if c.status is not ClaimStatus.WEAK_CONTEXTUAL]

        retrieved = list(content_result.evidence) if content_result else []
        total_specific = (
            len(content_result.terms.specific) if content_result else 0
        )
        relevant = relevant_evidence(retrieved, total_specific)
        has_content = bool(relevant)
        has_impact = any(p["supports_impact_claim"] for p in paths)

        if content_result:
            claims = self._content_claims_from(relevant) + claims

        if candidates:
            outcome = RetrievalOutcome.AMBIGUOUS_ENTITY
        elif content_result and content_result.terms.is_generic_only:
            outcome = RetrievalOutcome.GENERIC_QUERY
        elif relevant:
            outcome = RetrievalOutcome.RELEVANT_PASSAGE
        elif retrieved:
            outcome = RetrievalOutcome.IRRELEVANT_MATCH
        else:
            outcome = RetrievalOutcome.NO_MATCH

        if has_content and has_impact:
            status = AnswerStatus.ANSWERED
        elif has_content or has_impact:
            status = AnswerStatus.PARTIAL
        elif outcome is RetrievalOutcome.IRRELEVANT_MATCH:
            # Something matched lexically, nothing addressed the question.
            status = AnswerStatus.INSUFFICIENT_EVIDENCE
        else:
            status = AnswerStatus.ABSTAINED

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
            "content_evidence": [e.to_dict() for e in relevant],
            "retrieved_but_irrelevant": [
                e.to_dict() for e in retrieved if e not in relevant
            ],
            "retrieval_outcome": outcome.value,
            "impact_paths": paths,
            "edge_evidence": edge_evidence,
            "context_relationships": context,
            "resolved_entity": resolved.to_dict() if resolved else None,
            "ambiguities": [c.to_dict() for c in candidates],
            "claims": [c.to_dict() for c in claims],
            "limitations": limitations,
            "retrieval_metadata": {
                "content_method": content_result.method if content_result else None,
                "content_diagnostics": (
                    content_result.diagnostics if content_result else {}
                ),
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

    def _endpoint_names(self, rel: dict, which: str) -> list[str]:
        """An endpoint's name plus any aliases recorded on the entity.

        A merge keeps the folded-away spelling in ``aliases``
        (``Hosted`` carries ``hosted service``), so evidence written
        with the old wording still counts.
        """
        names = [rel[which]["name"]]
        entity = self.api.get_entity(rel[which]["id"])
        if entity:
            names.extend(entity.get("aliases") or [])
        return [n for n in names if n]

    def _edge_passage(self, rel: dict) -> dict | None:
        """Evidence about one graph edge, labelled for what it shows.

        Two outcomes, never conflated:

        * **endpoint_cooccurrence** -- a single sentence names both
          endpoints. ``shows_relationship`` is true. This still does not
          establish the predicate, the direction, or that the mention
          refers to this entity rather than a same-named one.
        * **insufficient_for_relationship** -- only one endpoint could be
          located, or they never share a sentence. A verbatim
          ``context_passage`` is still returned because it is useful, but
          ``shows_relationship`` is false.

        The previous implementation accepted a window around *either*
        endpoint and labelled it ``supports: A -[PRED]-> B``. The audit
        measured 6 of 15 such passages naming only one endpoint --
        including ``Redwood Inference -[DEPENDS_ON]-> AWS Marketplace``,
        whose cited paragraph never mentions AWS Marketplace.

        Absence here is not proof the edge is false: the supporting text
        may live in a chunk neither entity is linked to.
        """
        from content_retrieval import evidence_id, find_heading
        from evidence import _sentences

        source_names = self._endpoint_names(rel, "source")
        target_names = self._endpoint_names(rel, "target")
        edge_key = (
            f"{rel['source']['id']}|{rel['rel_type']}|{rel['target']['id']}"
        )
        return self._build_edge_passage(rel, edge_key, source_names,
                                        target_names)

    @staticmethod
    def _attach_edge_diagnostics(rel: dict, detail: dict | None) -> None:
        """Attach the source passage and a predicate check to one edge.

        Purely additive and purely diagnostic. It does not touch
        ``supports_impact_claim``, ``claim_status``, eligibility, the
        predicate allowlist or traversal — a reader can see more, the
        system decides nothing differently.

        It exists because the only text on a relationship was ``fact``,
        which is the model's own prose: Phase G measured 0 of 186 facts
        as verbatim source. A UI rendering ``fact`` as a quotation would
        be showing generated text as evidence. These fields give it the
        real passage instead, joined by the edge's own ``evidence_id``.

        ``predicate_verified`` answers a narrower question than the
        path-level ``claim_status``: does the cited sentence actually
        state this predicate, in this direction? A path can read
        ``source_backed`` -- meaning every hop had both endpoints in one
        sentence -- while an individual edge's predicate is unverified.
        Separating the two is the point.
        """
        rel["evidence_passage"] = None
        rel["evidence_document_title"] = None
        rel["evidence_chunk_id"] = None

        if not detail and not rel.get("source_quote"):
            # Fail closed for the diagnostic. False here means "not
            # verified from a cited passage", never "known to be false".
            rel["evidence_source"] = None
            rel["predicate_polarity"] = None
            rel["predicate_verified"] = False
            rel["predicate_reason"] = (
                "no source passage is attached to this edge, so the "
                "predicate could not be checked. This does not mean the "
                "relationship is false."
            )
            return

        # Past the early return an edge may still have no passage, if
        # it carries a stored quote but no recomputed detail.
        detail = detail or {}
        titles = detail.get("document_titles") or []
        rel["evidence_document_title"] = titles[0] if titles else None

        # An edge written by the quote-first extractor already carries
        # the exact sentence the model quoted. Prefer it: the passage
        # recomputed here searches for a window containing both
        # endpoints, and on the fixture it landed on the wrong
        # sentence twice out of two while the stored quote was right
        # both times. Fall back to the recomputed passage for edges
        # from the default extractor, which store no quote.
        stored = rel.get("source_quote")
        if stored:
            rel["evidence_passage"] = stored
            rel["evidence_chunk_id"] = (
                rel.get("quote_chunk_id") or detail.get("chunk_id"))
            rel["evidence_source"] = "extractor_quote"
        else:
            rel["evidence_passage"] = detail.get("passage")
            rel["evidence_chunk_id"] = detail.get("chunk_id")
            rel["evidence_source"] = "recomputed_passage"

        # Prefer the single sentence naming both endpoints. Grading a
        # whole chunk lets a name occurring anywhere in it bind, which
        # is how a compound modifier can masquerade as a subject.
        sentence = (stored or detail.get("relationship_sentence")
                    or detail.get("passage"))
        if not sentence:
            rel["predicate_verified"] = False
            rel["predicate_polarity"] = None
            rel["predicate_reason"] = (
                "the attached evidence has no usable sentence, so the "
                "predicate could not be checked."
            )
            return

        verdict = validate_with_fallback(
            source_name=rel["source"]["name"],
            target_name=rel["target"]["name"],
            predicate=rel["rel_type"] or "",
            sentence=sentence,
            source_id=rel["source"]["id"],
            target_id=rel["target"]["id"],
        )
        rel["predicate_verified"] = bool(verdict.eligible_for_strong_impact)
        rel["predicate_status"] = verdict.verification_status
        # negated | uncertain | supported | not_supported.
        # The path rule needs this finer value: verification_status
        # reports "predicate_not_supported" for both a denial and a
        # missing cue, which are not the same thing.
        rel["predicate_polarity"] = verdict.predicate_support_status
        rel["predicate_reason"] = verdict.review_reason

    def _build_edge_passage(self, rel: dict, edge_key: str,
                            source_names, target_names) -> dict | None:
        """The passage search itself. Split out of _edge_passage only so
        the diagnostics helper can sit beside it without interrupting
        this method's body."""
        from content_retrieval import evidence_id, find_heading
        from evidence import _sentences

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

        def build(chunk_id, text, start, end, *, shows, sentence, matched):
            passage = text[start:end]
            if passage not in text:  # defensive: never emit a non-quote
                return None
            return {
                "evidence_id": evidence_id(chunk_id, start, end, scope=edge_key),
                "edge": f"{rel['source']['name']} -[{rel['rel_type']}]-> "
                        f"{rel['target']['name']}",
                "chunk_id": chunk_id,
                "document_ids": rel["provenance"]["document_ids"],
                "document_titles": rel["provenance"]["document_titles"],
                "source_types": rel["provenance"]["source_types"],
                "passage": passage,
                "context_passage": passage,
                "source_locator": find_heading(text, start),
                "shows_relationship": shows,
                "evidence_status": (
                    "endpoint_cooccurrence" if shows
                    else "insufficient_for_relationship"
                ),
                "relationship_sentence": sentence,
                "endpoints_matched": matched,
                "status": "exact_passage",
                "caveat": (
                    "Both endpoints appear in one sentence of this verbatim "
                    "passage. That locates the pair in the source; it does "
                    "NOT establish the predicate, the direction, or that "
                    "these mentions refer to these entities rather than "
                    "same-named ones."
                    if shows else
                    "This passage is verbatim context only. It does not name "
                    "both endpoints in one sentence, so it does not show the "
                    "relationship. That is not evidence the edge is false -- "
                    "supporting text may exist elsewhere."
                ),
            }

        # Pass 1 -- a sentence naming both endpoints.
        for chunk_id, text in chunks:
            if not text:
                continue
            for sentence in _sentences(text):
                hit_source = next(
                    (n for n in source_names if mentions(sentence, n)), None
                )
                hit_target = next(
                    (n for n in target_names if mentions(sentence, n)), None
                )
                if not (hit_source and hit_target):
                    continue
                offset = text.find(sentence)
                if offset < 0:
                    continue
                start = max(0, offset - 150)
                end = min(len(text), offset + len(sentence) + 150)
                built = build(
                    chunk_id, text, start, end,
                    shows=True,
                    sentence=sentence[:400],
                    matched=[hit_source, hit_target],
                )
                if built:
                    return built

        # Pass 2 -- context only, clearly labelled as insufficient.
        for chunk_id, text in chunks:
            if not text:
                continue
            found = [
                (find_mention(text, n), n)
                for n in source_names + target_names
                if mentions(text, n)
            ]
            if not found:
                continue
            position, name = min(found)
            start = max(0, position - 150)
            end = min(len(text), position + 350)
            built = build(
                chunk_id, text, start, end,
                shows=False, sentence=None, matched=[name],
            )
            if built:
                return built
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
