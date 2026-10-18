"""The agent's guarantees, tested without a model or a graph.

The claim this file exists to defend is "the agent cannot make
something up, by construction". A prompt instruction is not a
construction, so the enforcement is in code and is tested here by
feeding the loop a model that misbehaves on purpose.

    python -m pytest tests/unit/test_agent.py
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import agent as agent_module  # noqa: E402
from agent import EVIDENCE_ID, MAX_TOOL_ROUNDS, GroundedAgent, _collect_evidence_ids  # noqa: E402


# -- a model we control --------------------------------------------------


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self):
        return {"role": "assistant", "content": self.content or ""}


class FakeToolCall:
    def __init__(self, name, arguments, call_id="call_1"):
        self.id = call_id
        self.function = types.SimpleNamespace(
            name=name, arguments=json.dumps(arguments))


def fake_llm(*responses):
    """A litellm.completion stand-in returning scripted turns."""
    queue = list(responses)

    def completion(**_kwargs):
        message = queue.pop(0) if queue else FakeMessage(content="(exhausted)")
        return types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=message)])

    return completion


@pytest.fixture
def ask(monkeypatch):
    """Build an agent whose tools and model are both controlled."""

    def build(responses, tool_result=None):
        monkeypatch.setattr(
            agent_module, "load_config",
            lambda require=False: types.SimpleNamespace(
                llm_model="fake/model", llm_api_key="k",
                traversal_policy="production"))
        monkeypatch.setattr(agent_module, "GraphRetriever",
                            lambda *a, **k: types.SimpleNamespace(
                                connect=lambda: None))
        monkeypatch.setattr(agent_module, "InvestigationService",
                            lambda api: types.SimpleNamespace())

        built = GroundedAgent(retriever=types.SimpleNamespace(
            connect=lambda: None))
        if tool_result is not None:
            monkeypatch.setattr(built, "_dispatch",
                                lambda name, args: tool_result)
        fake = types.ModuleType("litellm")
        fake.completion = fake_llm(*responses)
        monkeypatch.setitem(sys.modules, "litellm", fake)
        return built

    return build


REAL_TOOL_RESULT = {
    "status": "partial",
    "passages": [
        {"evidence_id": "ev_aaaa1111", "passage": "Support owns keys."},
        {"evidence_id": "ev_bbbb2222", "passage": "Platform owns auth."},
    ],
}


def search_then(content):
    return [
        FakeMessage(tool_calls=[FakeToolCall(
            "search_documents", {"query": "who owns"})]),
        FakeMessage(content=content),
    ]


# -- the fabrication guard ----------------------------------------------


def test_a_fabricated_citation_is_refused(ask):
    """The headline guarantee. The model cites an id no tool returned;
    the answer must not reach the user."""
    agent = ask(search_then(
        "Support owns the keys (ev_deadbeef)."), REAL_TOOL_RESULT)
    result = agent.ask("who owns the keys?")
    assert result.status == "refused"
    assert "ev_deadbeef" not in result.answer.split("(")[0]
    assert result.evidence_ids == []
    assert any("fabricated citation ev_deadbeef" in v
               for v in result.violations)


def test_a_partly_fabricated_answer_is_refused_whole(ask):
    """One real citation does not launder an invented one."""
    agent = ask(search_then(
        "Support owns keys (ev_aaaa1111) and Finance owns billing "
        "(ev_99999999)."), REAL_TOOL_RESULT)
    result = agent.ask("who owns what?")
    assert result.status == "refused"
    assert result.violations == ["fabricated citation ev_99999999"]


def test_a_real_citation_is_accepted(ask):
    agent = ask(search_then("Support owns the keys (ev_aaaa1111)."),
                REAL_TOOL_RESULT)
    result = agent.ask("who owns the keys?")
    assert result.status == "answered"
    assert result.evidence_ids == ["ev_aaaa1111"]
    assert result.violations == []


def test_every_retrieved_id_is_offered_for_audit(ask):
    agent = ask(search_then("Support owns the keys (ev_aaaa1111)."),
                REAL_TOOL_RESULT)
    result = agent.ask("who owns the keys?")
    assert set(result.available_evidence_ids) == {"ev_aaaa1111", "ev_bbbb2222"}


# -- abstention ----------------------------------------------------------


def test_an_answer_with_no_citation_is_an_abstention(ask):
    """Prose is not evidence. An uncited answer is recorded as an
    abstention however confident it sounds."""
    agent = ask(search_then("I could not find anything about that."),
                REAL_TOOL_RESULT)
    result = agent.ask("what is the root password?")
    assert result.status == "abstained"
    assert result.evidence_ids == []


def test_a_graph_failure_is_never_reported_as_nothing_found(ask):
    """A connection error must not read as an empty corpus."""
    agent = ask(search_then("There is nothing about that."),
                {"status": "graph_unavailable", "error": "connection refused"})
    result = agent.ask("who owns the keys?")
    assert result.status == "refused"
    assert "unavailable" in result.answer.lower()
    assert "not the same as finding nothing" in result.answer
    assert result.violations == ["graph_unavailable"]


def test_the_tool_round_budget_ends_in_abstention(ask):
    """A model that only ever calls tools must not loop forever, and
    must not be presented as having answered."""
    agent = ask([FakeMessage(tool_calls=[FakeToolCall(
        "search_documents", {"query": "x"})])] * (MAX_TOOL_ROUNDS + 2),
        REAL_TOOL_RESULT)
    result = agent.ask("something unanswerable")
    assert result.status == "abstained"
    assert "not going to guess" in result.answer
    assert len(result.tool_calls) == MAX_TOOL_ROUNDS


# -- evidence id collection ---------------------------------------------


@pytest.mark.parametrize("payload,expected", [
    ({"evidence_id": "ev_aaaa1111"}, ["ev_aaaa1111"]),
    ({"claims": [{"evidence_ids": ["ev_aaaa1111", "ev_bbbb2222"]}]},
     ["ev_aaaa1111", "ev_bbbb2222"]),
    ({"a": {"b": [{"evidence_id": "ev_cccc3333"}]}}, ["ev_cccc3333"]),
    ({"evidence_id": None}, []),
    ({"evidence_id": "not_an_id"}, []),
    # Document ids are the weaker citable unit, for edges that carry no
    # source sentence.
    ({"document_id": "erb:confluence:dsid_409618"},
     ["erb:confluence:dsid_409618"]),
    ({"relationships": [{"document_ids": ["erb:github:dsid_5d54f5"]}]},
     ["erb:github:dsid_5d54f5"]),
    # A title is not an id and is not citable.
    ({"document_title": "Support SLA Policy"}, []),
])
def test_collect_evidence_ids(payload, expected):
    assert _collect_evidence_ids(payload) == expected


# -- document-level citation --------------------------------------------


OWNERSHIP_TOOL_RESULT = {
    "status": "found",
    "entity": "Platform",
    "relationships": [
        {"source": "Platform", "relationship": "OWNS",
         "target": "Authentication",
         "document_ids": ["erb:confluence:dsid_409618"]},
    ],
}


def owns_then(content):
    return [
        FakeMessage(tool_calls=[FakeToolCall("who_owns", {"entity": "Platform"})]),
        FakeMessage(content=content),
    ]


def test_a_document_citation_is_accepted_where_no_sentence_exists(ask):
    """Benchmark ownership edges carry no source_quote, so the document
    is the strongest honest citation available."""
    agent = ask(owns_then(
        "Platform owns Authentication, per erb:confluence:dsid_409618 "
        "(document-level support, no quoted sentence)."),
        OWNERSHIP_TOOL_RESULT)
    result = agent.ask("who owns Authentication?")
    assert result.status == "answered"
    assert result.evidence_ids == ["erb:confluence:dsid_409618"]


def test_a_fabricated_document_id_is_refused_too(ask):
    agent = ask(owns_then("Platform owns it, per erb:confluence:dsid_000000."),
                OWNERSHIP_TOOL_RESULT)
    result = agent.ask("who owns Authentication?")
    assert result.status == "refused"
    assert any("dsid_000000" in v for v in result.violations)


def test_citing_a_document_title_does_not_count_as_a_citation(ask):
    """Naming a document in prose is not a resolvable citation."""
    agent = ask(owns_then('Platform owns it, see "Support SLA Policy".'),
                OWNERSHIP_TOOL_RESULT)
    result = agent.ask("who owns Authentication?")
    assert result.status == "abstained"
    assert result.evidence_ids == []


def test_collected_ids_are_deduplicated_in_order():
    payload = {"a": {"evidence_id": "ev_bbbb2222"},
               "b": {"evidence_id": "ev_aaaa1111"},
               "c": {"evidence_id": "ev_bbbb2222"}}
    assert _collect_evidence_ids(payload) == ["ev_bbbb2222", "ev_aaaa1111"]


def test_a_document_id_is_not_mistaken_for_an_evidence_id():
    """Document ids contain hex too; only ev_ ids are citable."""
    assert not EVIDENCE_ID.findall("erb:confluence:dsid_409618a3958944f9")
    assert EVIDENCE_ID.findall("see (ev_79b8a8236dff1aa5)") == [
        "ev_79b8a8236dff1aa5"]


# -- the prompt keeps its promises --------------------------------------


def test_the_system_prompt_forbids_outside_knowledge():
    prompt = agent_module.SYSTEM_PROMPT
    assert "ONLY the tool results" in prompt
    assert "Never state anything that is not in a tool result" in prompt
    assert "do not speculate" in prompt.lower()


def test_the_agent_defaults_to_the_production_policy(monkeypatch):
    """The agent must not be a looser door onto traversal than the API."""
    monkeypatch.setattr(
        agent_module, "load_config",
        lambda require=False: types.SimpleNamespace(
            llm_model="fake/model", llm_api_key="k",
            traversal_policy="production"))
    monkeypatch.setattr(agent_module, "InvestigationService",
                        lambda api: types.SimpleNamespace())
    built = GroundedAgent(retriever=types.SimpleNamespace(
        connect=lambda: None))
    assert built.policy == "production"


def test_the_impact_tool_separates_candidates_from_rejected_paths():
    """A direction-invalid path must never be offered as something
    that might break."""
    from agent import GroundedAgent as G

    service = types.SimpleNamespace(investigate=lambda **kw: {
        "answer_status": "partial",
        "impact_paths": [
            {"entities": [{"name": "A"}, {"name": "B"}],
             "hops": 1, "claim_status": "source_backed",
             "supports_impact_claim": True, "relationships": []},
            {"entities": [{"name": "A"}, {"name": "C"}],
             "hops": 2, "claim_status": "insufficient_evidence",
             "supports_impact_claim": False, "caveat": "converging",
             "relationships": []},
        ]})
    stub = object.__new__(G)
    stub.service = service
    stub.policy = "production"
    result = G._tool_what_might_break(stub, "A")
    assert [p["chain"] for p in result["impact_candidates"]] == ["A -> B"]
    assert [p["chain"] for p in result["not_impact_paths"]] == ["A -> C"]
    assert "do not list them as affected" in result["note"]
