"""POST /ask over HTTP, with the agent stubbed.

The agent's own guarantees are tested in tests/unit/test_agent.py. What
is tested here is the HTTP boundary: that the three statuses survive
serialisation, that a refusal is not quietly rendered as an answer,
that citations arrive resolvable, and that a client still cannot pick
a policy.

The agent is stubbed rather than run, so these are fast and cost
nothing. One live call is worth making by hand before a demo:

    python scripts/agent.py "Who owns the Redwood API?"
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from agent import AgentAnswer, ToolCall  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import api

    def build(answer):
        monkeypatch.setattr(api, "agent", lambda: _StubAgent(answer))
        return TestClient(api.app, raise_server_exceptions=False)

    return build


class _StubAgent:
    def __init__(self, answer):
        self._answer = answer

    def ask(self, question):
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


ANSWERED = AgentAnswer(
    question="Who owns the Redwood API?",
    answer="The Oncall SRE owns it (ev_79b8a8236dff1aa5).",
    status="answered",
    evidence_ids=["ev_79b8a8236dff1aa5"],
    available_evidence_ids=["ev_79b8a8236dff1aa5", "ev_b7a887fe9cf12d5e"],
    evidence={
        "ev_79b8a8236dff1aa5": {
            "passage": "The Oncall SRE owns the live monitoring dashboard.",
            "document_title": "Go-Live Protocols",
            "source_type": "confluence",
        },
        "ev_b7a887fe9cf12d5e": {"passage": "Unrelated passage."},
    },
    tool_calls=[ToolCall(name="who_owns", arguments={"entity": "Redwood API"},
                         evidence_ids=["ev_79b8a8236dff1aa5"],
                         summary="found")],
)

ABSTAINED = AgentAnswer(
    question="What is the root password?",
    answer="I could not find anything in the indexed documents about that.",
    status="abstained",
    available_evidence_ids=["ev_aaaa1111"],
    evidence={"ev_aaaa1111": {"passage": "Something loosely related."}},
)

REFUSED = AgentAnswer(
    question="Who owns it?",
    answer="This answer was withheld: it cited evidence ids that no tool "
           "returned (ev_deadbeef).",
    status="refused",
    available_evidence_ids=["ev_aaaa1111"],
    violations=["fabricated citation ev_deadbeef"],
)


def test_an_answered_question_returns_its_citations(client):
    response = client(ANSWERED).post(
        "/ask", json={"question": "Who owns the Redwood API?"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "answered"
    assert body["evidence_ids"] == ["ev_79b8a8236dff1aa5"]


def test_every_cited_id_arrives_resolvable(client):
    """A citation the reader cannot look up is decoration."""
    body = client(ANSWERED).post(
        "/ask", json={"question": "Who owns the Redwood API?"}).json()
    for evidence_id in body["evidence_ids"]:
        record = body["evidence"].get(evidence_id)
        assert record, f"{evidence_id} has no evidence record"
        assert record.get("passage") or record.get("source_sentence")


def test_uncited_evidence_is_still_returned(client):
    """What the agent chose not to use is part of the answer's honesty."""
    body = client(ANSWERED).post(
        "/ask", json={"question": "Who owns the Redwood API?"}).json()
    unused = set(body["available_evidence_ids"]) - set(body["evidence_ids"])
    assert unused == {"ev_b7a887fe9cf12d5e"}


def test_an_abstention_is_a_200_not_an_error(client):
    """Declining to answer is a correct outcome, not a failure."""
    response = client(ABSTAINED).post(
        "/ask", json={"question": "What is the root password?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "abstained"
    assert body["evidence_ids"] == []


def test_a_refusal_reports_its_violation(client):
    body = client(REFUSED).post("/ask", json={"question": "Who owns it?"}).json()
    assert body["status"] == "refused"
    assert body["violations"] == ["fabricated citation ev_deadbeef"]
    assert body["evidence_ids"] == []


def test_limitations_ride_along_with_every_answer(client):
    body = client(ANSWERED).post("/ask", json={"question": "x"}).json()
    assert body["limitations"], "standard limitations were dropped"
    assert any("LLM-extracted" in line for line in body["limitations"])


# -- the request surface stays closed -----------------------------------


def test_the_request_takes_only_a_question(client):
    import api

    fields = set(api.AskRequest.model_fields)
    assert fields == {"question"}


@pytest.mark.parametrize("extra", [
    {"policy": "eval_calls_variant_c"},
    {"rel_types": ["CALLS"]},
    {"graph": "CompanyBrainChainDemoV5"},
])
def test_injected_fields_are_dropped(client, extra):
    import api

    built = api.AskRequest(question="q", **extra)
    assert built.model_dump() == {"question": "q"}


def test_an_empty_question_is_rejected(client):
    assert client(ANSWERED).post(
        "/ask", json={"question": ""}).status_code == 422


def test_a_configuration_fault_is_a_500_not_a_bad_request(client):
    """No API key is the server's problem, not the caller's."""
    from app_config import ConfigError

    response = client(ConfigError("GEMINI_API_KEY is not set")).post(
        "/ask", json={"question": "x"})
    assert response.status_code == 500
    assert response.json()["detail"]["error"] == "invalid_configuration"


def test_a_graph_outage_is_a_503_and_says_so(client):
    """Never a 200 with an empty answer: down is not the same as empty."""
    from retrieval import GraphUnavailable

    response = client(GraphUnavailable("connection refused")).post(
        "/ask", json={"question": "x"})
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "graph_unavailable"


# -- the streaming variant ----------------------------------------------


class _StreamingStubAgent:
    """Emits a scripted trace, then returns (or raises)."""

    def __init__(self, answer, events=()):
        self._answer = answer
        self._events = list(events)

    def ask(self, question, on_event=None):
        for event in self._events:
            if on_event:
                on_event(dict(event))
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


TRACE = [
    {"type": "thinking", "round": 1},
    {"type": "tool_start", "name": "who_owns", "arguments": {"entity": "x"}},
    {"type": "tool_end", "name": "who_owns", "arguments": {"entity": "x"},
     "summary": "found", "evidence_count": 1},
]


@pytest.fixture
def stream_client(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import api

    def build(answer, events=TRACE):
        monkeypatch.setattr(
            api, "agent", lambda: _StreamingStubAgent(answer, events))
        return TestClient(api.app, raise_server_exceptions=False)

    return build


def read_events(response):
    import json

    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_the_stream_reports_progress_then_the_answer(stream_client):
    response = stream_client(ANSWERED).post(
        "/ask/stream", json={"question": "Who owns the Redwood API?"})
    events = read_events(response)
    assert [e["type"] for e in events] == [
        "thinking", "tool_start", "tool_end", "answer"]
    assert events[-1]["status"] == "answered"
    assert events[-1]["evidence_ids"] == ["ev_79b8a8236dff1aa5"]


def test_the_final_event_carries_the_whole_answer(stream_client):
    """A client must not need a second request to get the evidence."""
    final = read_events(stream_client(ANSWERED).post(
        "/ask/stream", json={"question": "x"}))[-1]
    assert final["type"] == "answer"
    for key in ("answer", "status", "evidence_ids", "evidence",
                "available_evidence_ids", "limitations"):
        assert key in final, key
    assert final["evidence"][final["evidence_ids"][0]]["passage"]


def test_each_line_is_independently_parsable(stream_client):
    """NDJSON: a reader that splits on newlines must not choke."""
    import json

    body = stream_client(ANSWERED).post(
        "/ask/stream", json={"question": "x"}).text
    lines = [line for line in body.split("\n") if line.strip()]
    assert len(lines) == 4
    for line in lines:
        assert json.loads(line)["type"]


def test_an_abstention_streams_like_any_other_answer(stream_client):
    final = read_events(stream_client(ABSTAINED).post(
        "/ask/stream", json={"question": "root password?"}))[-1]
    assert final["status"] == "abstained"
    assert final["evidence_ids"] == []


def test_a_failure_arrives_as_an_error_event_not_a_dead_stream(stream_client):
    """The response is already 200 by the time the agent fails, so the
    failure has to travel in the body or the client hangs."""
    from app_config import ConfigError

    events = read_events(stream_client(
        ConfigError("GEMINI_API_KEY is not set")).post(
            "/ask/stream", json={"question": "x"}))
    assert events[-1]["type"] == "error"
    assert events[-1]["error"] == "invalid_configuration"


def test_an_unexpected_exception_still_closes_the_stream(stream_client):
    events = read_events(stream_client(RuntimeError("boom")).post(
        "/ask/stream", json={"question": "x"}))
    assert events[-1]["type"] == "error"
    assert events[-1]["error"] == "internal"
    assert "boom" in events[-1]["message"]


def test_the_stream_takes_the_same_closed_request_model(stream_client):
    import api

    assert set(api.AskRequest.model_fields) == {"question"}
    assert stream_client(ANSWERED).post(
        "/ask/stream", json={"question": ""}).status_code == 422
