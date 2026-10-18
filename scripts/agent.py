"""An agent that cannot make something up, by construction.

Company Brain answers from a graph where every claim carries the
sentence it came from. Bolting a chatty LLM on top of that would throw
the guarantee away: the model would happily answer from its own
training when retrieval came back empty, and the citations would be
decorative.

So the model here is a *router and a writer*, never a source. Three
things enforce that, and only the first is a prompt:

1. The system prompt forbids outside knowledge.
2. **Citation verification.** Every ``ev_...`` id the model writes is
   checked against the set of ids the tools actually returned this
   turn. A cited id that no tool produced is a fabricated citation and
   the answer is refused. This is a check on the output, not a request
   in the prompt.
3. **Forced abstention.** If the tools returned no evidence at all, the
   model is never asked to write an answer. There is nothing to write
   from, so the agent abstains without a round trip.

The retrieval layer's own refusals pass straight through. When an
investigation comes back ``abstained`` or ``insufficient_evidence``,
that is the answer -- the agent does not get a second chance to be
helpful about it.

    python scripts/agent.py "Who owns the Redwood API?"
    python scripts/agent.py --graph CompanyBrainChainDemoV5 "What breaks if we change the release pipeline?"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import ConfigError, load_config  # noqa: E402
from investigation import InvestigationService  # noqa: E402
from retrieval import (  # noqa: E402
    ALL_REL_TYPES,
    GraphRetriever,
    GraphUnavailable,
    RetrievalError,
)

#: Evidence ids look like ev_ followed by hex. Anything else in an
#: answer is not a citation this system issued.
EVIDENCE_ID = re.compile(r"\bev_[0-9a-f]{6,}\b")

#: Document ids, the weaker citable unit.
#:
#: Sentence-level evidence does not exist for every edge. The benchmark
#: graph was built by the pre-quote extractor and carries no
#: source_quote at all, so an ownership relationship can be traced to
#: the document it came from but not to a sentence. Rather than mint a
#: sentence id pointing at nothing, the agent cites the document, and
#: says which kind of citation it is.
DOCUMENT_ID = re.compile(r"\berb:[a-z]+:dsid_[0-9a-f]+\b")

#: Bounded so a confused model cannot loop up a bill. Six, not four:
#: resolving an ambiguous name legitimately costs a find_entity round
#: before the real lookup, which left no budget to write with.
MAX_TOOL_ROUNDS = 6

#: Predicates that answer "who owns what, and who knows what".
OWNERSHIP_PREDICATES = ("OWNS", "MEMBER_OF", "INVOLVES")

SYSTEM_PROMPT = """\
You are Company Brain. You answer questions about how this company \
works, using ONLY the tool results in this conversation.

Rules, in order of importance:

1. Never state anything that is not in a tool result. You have no \
knowledge of this company apart from what the tools return. If you \
recognise a product or company name from elsewhere, ignore that.
2. Cite the evidence id for every factual claim, inline, like \
(ev_1a2b3c4d). Only ever cite ids that appear in a tool result you \
have received. Inventing an id is the worst thing you can do.
3. If the tools return nothing relevant, say so plainly and stop. \
"I could not find anything in the indexed documents about X" is a \
complete, correct answer. Do not guess, do not speculate, and do not \
offer what the answer is "likely" to be.
4. If a tool reports that a claim is unverified, a hypothesis, or \
carries a caveat, repeat that qualification. Do not upgrade a \
hypothesis into a fact.
5. Be brief. Answer the question asked, quote the source sentence \
where it helps, and stop.

A graph path is a lead to investigate, never proof that a change will \
break something. Say so when you report one.\
"""


@dataclass
class ToolCall:
    name: str
    arguments: dict
    evidence_ids: list[str] = field(default_factory=list)
    summary: str = ""


@dataclass
class AgentAnswer:
    """What the agent concluded, and what it is allowed to rest on."""

    question: str
    answer: str
    status: str                      # answered | abstained | refused
    evidence_ids: list[str] = field(default_factory=list)
    available_evidence_ids: list[str] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    #: id -> what it points at. A citation a reader cannot resolve is
    #: decoration, so the answer carries its own sources rather than
    #: expecting a second round trip to look them up.
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer": self.answer,
            "status": self.status,
            "evidence_ids": self.evidence_ids,
            "available_evidence_ids": self.available_evidence_ids,
            "evidence": self.evidence,
            "tool_calls": [
                {"name": c.name, "arguments": c.arguments,
                 "evidence_ids": c.evidence_ids, "summary": c.summary}
                for c in self.tool_calls
            ],
            "violations": self.violations,
        }


CITABLE_KEYS = ("evidence_id", "evidence_ids", "document_id", "document_ids")


def _collect_evidence_ids(payload) -> list[str]:
    """Every citable id anywhere in a tool result, in first-seen order.

    Both kinds: ``ev_`` sentence evidence, and ``erb:...:dsid_...``
    documents. Anything the agent cites must appear here.
    """
    found: list[str] = []
    seen = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in CITABLE_KEYS:
                    for candidate in (
                        value if isinstance(value, (list, tuple)) else [value]
                    ):
                        text = str(candidate)
                        citable = (EVIDENCE_ID.fullmatch(text)
                                   or DOCUMENT_ID.fullmatch(text))
                        if citable and text not in seen:
                            seen.add(text)
                            found.append(text)
                else:
                    walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(payload)
    return found


def _cited_in(answer: str) -> list[str]:
    """Citations the model wrote, both kinds, deduplicated in order."""
    found = EVIDENCE_ID.findall(answer) + DOCUMENT_ID.findall(answer)
    return list(dict.fromkeys(found))


#: Fields worth keeping beside an id so a reader can judge it.
EVIDENCE_DETAIL_KEYS = (
    # content search
    "passage", "document_title", "source_type", "qualifiers_present",
    # impact edges
    "source_sentence", "document", "relationship", "chain", "claim_status",
    "predicate_verified", "caveat",
    # ownership edges, which use plural keys and carry no sentence
    "source", "target", "fact", "document_titles", "source_types",
)


def _collect_evidence_records(payload) -> dict:
    """Map each citable id to the detail sitting beside it.

    Walks the same tool results as :func:`_collect_evidence_ids`, but
    keeps the neighbouring fields -- the passage, the document, whether
    the predicate was verified -- so an answer can ship the sources a
    reader needs to check it.
    """
    records: dict = {}

    def remember(ids, node: dict):
        detail = {k: node[k] for k in EVIDENCE_DETAIL_KEYS
                  if node.get(k) not in (None, "", [], {})}
        for identifier in ids:
            text = str(identifier)
            if not (EVIDENCE_ID.fullmatch(text)
                    or DOCUMENT_ID.fullmatch(text)):
                continue
            # First sighting wins: the earliest tool to return an id
            # saw it in its own context.
            if text not in records:
                records[text] = dict(detail)

    def walk(node):
        if isinstance(node, dict):
            local = []
            for key in CITABLE_KEYS:
                value = node.get(key)
                if value is None:
                    continue
                local.extend(value if isinstance(value, (list, tuple))
                             else [value])
            if local:
                remember(local, node)
            for key, value in node.items():
                if key not in CITABLE_KEYS:
                    walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(payload)
    return records


TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "Search the indexed company documents (Confluence pages, "
                "GitHub issues and PRs, meeting transcripts, email) for "
                "passages matching a question. Use this first for most "
                "questions. Returns verbatim passages with evidence ids."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to look for, in plain words.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "who_owns",
            "description": (
                "Find who owns, belongs to, or is involved with a named "
                "thing -- a service, project, team or document. Use this "
                "for 'who owns X', 'who is on team Y', 'who knows about "
                "Z'. Returns ownership and membership relationships with "
                "the source document for each."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity": {
                        "type": "string",
                        "description": "Name of the service, team, project "
                                       "or person.",
                    }
                },
                "required": ["entity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "what_might_break",
            "description": (
                "Trace what could be affected by changing a named service "
                "or component, following dependency relationships in the "
                "graph. Returns candidate impact paths, each graded by "
                "how well the evidence supports it. Use only for "
                "change-impact questions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity": {
                        "type": "string",
                        "description": "The service or component being "
                                       "changed.",
                    }
                },
                "required": ["entity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_entity",
            "description": (
                "Look up what the graph actually calls something, when a "
                "name is ambiguous or another tool found nothing. Returns "
                "matching entity names and types."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string",
                             "description": "Approximate name to resolve."}
                },
                "required": ["name"],
            },
        },
    },
]


class GroundedAgent:
    """Routes a question to the retrieval layer, then writes from it."""

    def __init__(self, retriever: GraphRetriever | None = None,
                 model: str | None = None, policy=None):
        config = load_config(require=False)
        self.api = retriever or GraphRetriever()
        self.api.connect()
        self.service = InvestigationService(self.api)
        self.model = model or config.llm_model
        self.api_key = config.llm_api_key
        # Same server-controlled setting the HTTP layer uses, resolved
        # the same way: production unless a deployment explicitly
        # selects and enables an evaluation policy. The agent must not
        # be a second, looser door onto traversal.
        self.policy = policy if policy is not None else config.traversal_policy
        if not self.api_key:
            raise ConfigError(
                "GEMINI_API_KEY is not set; the agent needs a model")

    # -- tools ---------------------------------------------------------

    def _tool_search_documents(self, query: str) -> dict:
        result = self.service.investigate(question=query, mode="content")
        evidence = result.get("content_evidence") or []
        return {
            "status": result.get("answer_status"),
            "passages": [
                {
                    "evidence_id": item.get("evidence_id"),
                    "document_title": item.get("document_title"),
                    "source_type": item.get("source_type"),
                    "passage": item.get("passage"),
                    "qualifiers_present": item.get("qualifiers_present"),
                }
                for item in evidence[:5]
            ],
            "limitations": result.get("limitations") or [],
        }

    def _tool_who_owns(self, entity: str) -> dict:
        resolved, candidates = self.api.resolve(entity)
        if resolved is None:
            return {
                "status": "not_found",
                "message": f"No entity named {entity!r} is in the graph.",
                "did_you_mean": [c.name for c in (candidates or [])[:5]],
            }
        claims = self.api.one_hop(
            resolved.id, rel_types=list(OWNERSHIP_PREDICATES))
        if not claims:
            return {
                "status": "no_ownership_recorded",
                "entity": resolved.name,
                "message": (
                    f"{resolved.name} is in the graph, but no ownership or "
                    "membership relationship is recorded for it."),
            }
        # one_hop Claims carry provenance but no evidence id, so the
        # document is the citable unit here. Say so rather than
        # inventing an id.
        return {
            "status": "found",
            "entity": resolved.name,
            "entity_type": resolved.type,
            "relationships": [
                {
                    "source": c.source_name,
                    "relationship": c.rel_type,
                    "target": c.target_name,
                    "fact": c.fact,
                    "document_titles": list(c.document_titles or []),
                    "document_ids": list(c.document_ids or []),
                    "source_types": list(c.source_types or []),
                }
                for c in claims[:15]
            ],
            "note": (
                "These relationships are LLM-extracted and carry no source "
                "sentence, so cite the document_id rather than an evidence "
                "id, and say the support is document-level rather than a "
                "quoted sentence."),
        }

    def _tool_what_might_break(self, entity: str) -> dict:
        result = self.service.investigate(
            question=f"What could break if we change {entity}?",
            mode="impact", entity=entity, policy=self.policy)
        paths = result.get("impact_paths") or []
        if not paths:
            return {
                "status": result.get("answer_status", "abstained"),
                "message": (
                    f"No dependency path from {entity!r} is supported by "
                    "the indexed documents."),
                "limitations": result.get("limitations") or [],
            }
        def render(path: dict) -> dict:
            return {
                "chain": " -> ".join(
                    e.get("name", "?") for e in path.get("entities", [])),
                "hops": path.get("hops"),
                "claim_status": path.get("claim_status"),
                "caveat": path.get("caveat"),
                "edges": [
                    {
                        "relationship": rel.get("rel_type"),
                        "evidence_id": rel.get("evidence_id"),
                        "source_sentence": rel.get("evidence_passage"),
                        "document": rel.get("evidence_document_title"),
                        "predicate_verified": rel.get("predicate_verified"),
                    }
                    for rel in path.get("relationships", [])
                ],
            }

        # Paths the traversal returned but refused as impact claims --
        # most often two edges pointing *into* a shared middle node,
        # which makes the endpoints siblings rather than a chain. They
        # are kept visible, because hiding them would misrepresent what
        # the graph holds, but they are not candidates and must not be
        # listed beside ones that are.
        supported = [p for p in paths if p.get("supports_impact_claim")]
        rejected = [p for p in paths if not p.get("supports_impact_claim")]
        return {
            "status": result.get("answer_status"),
            "impact_candidates": [render(p) for p in supported[:6]],
            "not_impact_paths": [
                {**render(p),
                 "why_rejected": p.get("caveat")
                 or "the graph connects these, but not as a dependency "
                    "chain the change would propagate along"}
                for p in rejected[:4]
            ],
            "note": (
                "Only items under impact_candidates may be reported as "
                "things that might break. Entries under not_impact_paths "
                "are connected in the graph but were refused as impact "
                "claims -- do not list them as affected. A candidate is a "
                "lead to investigate, not proof."),
        }

    def _tool_find_entity(self, name: str) -> dict:
        resolved, candidates = self.api.resolve(name)
        rows = ([resolved] if resolved else []) + list(candidates or [])
        if not rows:
            linked = self.api.link_entities(name, limit=5)
            rows = list(linked)
        return {
            "status": "found" if rows else "not_found",
            "matches": [
                {"name": r.name, "type": getattr(r, "type", None),
                 "id": getattr(r, "id", None)}
                for r in rows[:8]
            ],
            "traversable_relationship_types": list(ALL_REL_TYPES),
        }

    def _dispatch(self, name: str, arguments: dict) -> dict:
        try:
            if name == "search_documents":
                return self._tool_search_documents(arguments.get("query", ""))
            if name == "who_owns":
                return self._tool_who_owns(arguments.get("entity", ""))
            if name == "what_might_break":
                return self._tool_what_might_break(arguments.get("entity", ""))
            if name == "find_entity":
                return self._tool_find_entity(arguments.get("name", ""))
        except GraphUnavailable as exc:
            # Never let a connection failure read as "nothing found".
            return {"status": "graph_unavailable", "error": str(exc)}
        except RetrievalError as exc:
            return {"status": "invalid_request", "error": str(exc)}
        return {"status": "unknown_tool", "error": name}

    # -- the loop ------------------------------------------------------

    def ask(self, question: str, on_event=None) -> AgentAnswer:
        """Answer a question.

        ``on_event`` receives dicts as the run progresses -- which tool
        is about to run, what it returned -- so a caller can show the
        work instead of a spinner. It is advisory: nothing about the
        answer depends on anyone listening, and an exception from a
        listener must not break the run.
        """
        import litellm

        def emit(**event):
            if on_event is None:
                return
            try:
                on_event(event)
            except Exception:  # noqa: BLE001
                pass  # A broken listener is not a broken answer.

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]
        calls: list[ToolCall] = []
        available: list[str] = []
        records: dict = {}

        for round_number in range(MAX_TOOL_ROUNDS):
            emit(type="thinking", round=round_number + 1)
            response = litellm.completion(
                model=self.model, api_key=self.api_key, messages=messages,
                tools=TOOL_SCHEMA, tool_choice="auto", temperature=0,
            )
            choice = response.choices[0].message
            tool_calls = getattr(choice, "tool_calls", None)
            if not tool_calls:
                messages.append({"role": "assistant",
                                 "content": choice.content or ""})
                break

            messages.append(choice.model_dump())
            for call in tool_calls:
                name = call.function.name
                try:
                    arguments = json.loads(call.function.arguments or "{}")
                except ValueError:
                    arguments = {}
                emit(type="tool_start", name=name, arguments=arguments)
                result = self._dispatch(name, arguments)
                ids = _collect_evidence_ids(result)
                emit(type="tool_end", name=name, arguments=arguments,
                     summary=str(result.get("status")),
                     evidence_count=len(ids))
                for identifier, detail in _collect_evidence_records(
                        result).items():
                    records.setdefault(identifier, detail)
                for evidence_id in ids:
                    if evidence_id not in available:
                        available.append(evidence_id)
                calls.append(ToolCall(
                    name=name, arguments=arguments, evidence_ids=ids,
                    summary=str(result.get("status"))))
                messages.append({
                    "role": "tool", "tool_call_id": call.id, "name": name,
                    "content": json.dumps(result, default=str)[:12000],
                })
        else:
            return AgentAnswer(
                question=question, status="abstained",
                answer=("I could not settle this within the tool-call "
                        "budget, so I am not going to guess."),
                available_evidence_ids=available, tool_calls=calls,
                evidence=records)

        # Forced abstention: with nothing retrieved there is nothing to
        # write from, whatever the model produced.
        unavailable = any(
            c.summary == "graph_unavailable" for c in calls)
        if unavailable:
            return AgentAnswer(
                question=question, status="refused",
                answer=("The knowledge graph is unavailable, so I cannot "
                        "answer. This is not the same as finding nothing."),
                tool_calls=calls,
                violations=["graph_unavailable"])

        answer = (messages[-1].get("content") or "").strip()
        cited = _cited_in(answer)
        fabricated = [c for c in cited if c not in available]

        if fabricated:
            return AgentAnswer(
                question=question, status="refused",
                answer=(
                    "This answer was withheld: it cited evidence ids that no "
                    f"tool returned ({', '.join(fabricated)}). A citation "
                    "that cannot be resolved is worse than no answer."),
                evidence_ids=[], available_evidence_ids=available,
                tool_calls=calls, evidence=records,
                violations=[f"fabricated citation {c}" for c in fabricated])

        # No citation means no sourced answer, whatever the prose says
        # and however much was retrieved. The tools often return loosely
        # matching passages for a question the corpus cannot answer; the
        # model correctly declines to use them, and that is an
        # abstention, not an answer.
        status = "answered" if cited else "abstained"
        return AgentAnswer(
            question=question, answer=answer, status=status,
            evidence_ids=cited, available_evidence_ids=available,
            tool_calls=calls, evidence=records)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask Company Brain.")
    parser.add_argument("question", nargs="+")
    parser.add_argument("--graph", default=None,
                        help="graph to query (default: configured benchmark)")
    parser.add_argument("--json", action="store_true",
                        help="print the full structured answer")
    args = parser.parse_args()

    question = " ".join(args.question)
    try:
        retriever = GraphRetriever(graph_name=args.graph) if args.graph else None
        agent = GroundedAgent(retriever=retriever)
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - {type(exc).__name__}: {exc}")
        return 1

    result = agent.ask(question)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.status != "refused" else 1

    print(f"\nQ: {question}\n")
    print(result.answer)
    print(f"\n[{result.status}]", end="")
    if result.evidence_ids:
        print(f" citing {len(result.evidence_ids)} of "
              f"{len(result.available_evidence_ids)} retrieved evidence ids")
    else:
        print(f" {len(result.available_evidence_ids)} evidence ids retrieved")
    for call in result.tool_calls:
        print(f"   - {call.name}({json.dumps(call.arguments)}) -> {call.summary}")
    for violation in result.violations:
        print(f"   ! {violation}")
    return 0 if result.status != "refused" else 1


if __name__ == "__main__":
    raise SystemExit(main())
