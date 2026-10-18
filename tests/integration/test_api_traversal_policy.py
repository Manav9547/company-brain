"""The traversal policy over HTTP: server-chosen, never client-chosen.

Graph-backed against the isolated demo graph `CompanyBrainChainDemoV5`,
which these tests only read.

The property under test is an asymmetry. A deployment can be configured
to run the offline variant-C policy, and then `POST /investigations`
returns the connected two-hop path with both quotations. A *client*
can do nothing whatsoever to bring that about: there is no request
field for it, and inventing one changes nothing.

    python -m pytest tests/integration/test_api_traversal_policy.py --require-graph
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from retrieval import GraphRetriever  # noqa: E402

DEMO_GRAPH = "CompanyBrainChainDemoV5"

SOURCE_ID = "release_pipeline__pipeline"
MIDDLE_ID = "origin-mapper__service"
TARGET_ID = "internal_buildkite/jenkins/job-run_apis__data"
TARGET_PATH_IDS = [SOURCE_ID, MIDDLE_ID, TARGET_ID]

HOP1_QUOTE = "new step in release pipeline to call origin-mapper"
HOP2_QUOTE = (
    "origin-mapper microservice (lightweight Go lambda) that merges build "
    "metadata across internal buildkite/jenkins/job-run APIs")

QUESTION = {
    "question": "What could break if we change the release pipeline?",
    "mode": "impact",
    "entity": "release pipeline",
    "hops": 3,
}


@pytest.fixture(scope="module")
def demo_available(request):
    falkordb = pytest.importorskip("falkordb")
    config = load_config(require=False)
    try:
        client = falkordb.FalkorDB(
            host=config.falkordb_host, port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password)
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        reason = f"FalkorDB unreachable ({type(exc).__name__})"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    if DEMO_GRAPH not in graphs:
        reason = f"{DEMO_GRAPH} not present; run scripts/run_chain_demo.py"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    return True


@pytest.fixture
def client_for(demo_available, monkeypatch):
    """A TestClient whose retriever is pinned to the demo graph.

    `GraphRetriever()` defaults to the *benchmark* graph, so the
    retriever is injected rather than steered through the environment.
    Everything else -- policy resolution included -- runs exactly as it
    does in the real app.
    """
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import api

    def build(env: dict[str, str] | None = None):
        for key in ("TRAVERSAL_POLICY", "ENABLE_EVAL_POLICIES"):
            monkeypatch.delenv(key, raising=False)
        # The retriever is built under a clean environment on purpose.
        # `GraphRetriever.__init__` loads configuration too, so a bad
        # policy setting would otherwise fail here, inside the fixture,
        # and the request path -- the thing under test -- would never
        # run. A real deployment fails at startup instead, which
        # `test_a_bad_policy_setting_fails_at_startup` covers.
        retriever = GraphRetriever(graph_name=DEMO_GRAPH)
        retriever.connect()
        monkeypatch.setattr(api, "_retriever", retriever)
        monkeypatch.setattr(api, "_service", None)
        for key, value in (env or {}).items():
            monkeypatch.setenv(key, value)
        return TestClient(api.app, raise_server_exceptions=False)

    return build


EVAL_ENV = {
    "TRAVERSAL_POLICY": "eval_calls_variant_c",
    "ENABLE_EVAL_POLICIES": "true",
}


def paths_of(response):
    assert response.status_code == 200, response.text
    return response.json().get("impact_paths", [])


def target_path(paths):
    for path in paths:
        if [e["id"] for e in path["entities"]] == TARGET_PATH_IDS:
            return path
    return None


# -- 1. the default configuration is production -------------------------


def test_default_configuration_runs_the_production_policy(client_for):
    import api

    client_for()
    assert api.traversal_policy() == "production"


def test_default_configuration_returns_one_hop_paths_only(client_for):
    client = client_for()
    paths = paths_of(client.post("/investigations", json=QUESTION))
    assert paths, "expected the one-hop AFFECTS path"
    assert {p["hops"] for p in paths} == {1}
    assert target_path(paths) is None


def test_default_configuration_never_returns_a_calls_edge(client_for):
    client = client_for()
    for path in paths_of(client.post("/investigations", json=QUESTION)):
        for rel in path["relationships"]:
            assert rel["rel_type"] != "CALLS"


def test_the_impact_endpoint_also_defaults_to_production(client_for):
    client = client_for()
    response = client.post("/investigations/impact",
                           json={"entity_id": SOURCE_ID, "hops": 3})
    assert response.status_code == 200, response.text
    for path in response.json().get("impact_paths", []):
        assert path["hops"] == 1
        for rel in path["relationships"]:
            assert rel["rel_type"] != "CALLS"


# -- 2 & 3. the evaluation configuration returns the two-hop path -------


def test_evaluation_configuration_returns_the_two_hop_path(client_for):
    client = client_for(EVAL_ENV)
    path = target_path(paths_of(client.post("/investigations", json=QUESTION)))
    assert path is not None, "variant C did not return the target path"
    assert path["hops"] == 2
    assert path["supports_impact_claim"] is True
    assert path["claim_status"] == "source_backed"
    assert [r["rel_type"] for r in path["relationships"]] == [
        "CALLS", "DEPENDS_ON"]


def test_the_two_hops_meet_at_the_canonical_middle_node(client_for):
    client = client_for(EVAL_ENV)
    path = target_path(paths_of(client.post("/investigations", json=QUESTION)))
    hop1, hop2 = path["relationships"]
    assert hop1["target"]["id"] == hop2["source"]["id"] == MIDDLE_ID
    assert hop1["source"]["id"] == SOURCE_ID
    assert hop2["target"]["id"] == TARGET_ID


def test_both_quotations_are_returned_over_http(client_for):
    client = client_for(EVAL_ENV)
    hop1, hop2 = target_path(
        paths_of(client.post("/investigations", json=QUESTION))
    )["relationships"]
    assert hop1["evidence_passage"] == HOP1_QUOTE
    assert hop2["evidence_passage"] == HOP2_QUOTE


def test_both_evidence_ids_are_present_and_bound(client_for):
    """An evidence id is only provenance if it resolves to a chunk and
    a document, and if the two hops do not share one."""
    client = client_for(EVAL_ENV)
    body = client.post("/investigations", json=QUESTION).json()
    path = target_path(body["impact_paths"])
    ids = [r["evidence_id"] for r in path["relationships"]]
    assert all(ids), ids
    assert len(set(ids)) == 2
    for rel in path["relationships"]:
        assert rel["evidence_chunk_id"]
        assert rel["evidence_document_title"]
    # Each id the paths cite must appear in the response's own
    # edge_evidence block, or a reader cannot resolve it.
    published = {e.get("evidence_id") for e in body.get("edge_evidence", [])}
    assert set(ids) <= published, (
        f"path cites evidence ids absent from edge_evidence: "
        f"{set(ids) - published}")


def test_the_quoted_text_is_verbatim_in_the_cited_chunk(client_for):
    client = client_for(EVAL_ENV)
    path = target_path(paths_of(client.post("/investigations", json=QUESTION)))
    graph = GraphRetriever(graph_name=DEMO_GRAPH).connect()
    for rel in path["relationships"]:
        rows = graph.query("MATCH (c:Chunk {id:$i}) RETURN c.text",
                           {"i": rel["evidence_chunk_id"]}).result_set
        assert rows, f"chunk {rel['evidence_chunk_id']} missing"
        assert rel["evidence_passage"] in rows[0][0]


# -- 4. a client cannot override the server -----------------------------


@pytest.mark.parametrize("injected", [
    {"policy": "eval_calls_variant_c"},
    {"traversal_policy": "eval_calls_variant_c"},
    {"rel_types": ["CALLS"]},
    {"rel_types": ["CALLS", "DEPENDS_ON"], "policy": "eval_calls_variant_c"},
])
def test_a_client_cannot_select_a_policy_or_relationship_types(
        client_for, injected):
    """The request carries the fields; the server ignores them."""
    client = client_for()
    response = client.post("/investigations", json={**QUESTION, **injected})
    assert response.status_code == 200, response.text
    paths = response.json()["impact_paths"]
    assert {p["hops"] for p in paths} == {1}
    assert target_path(paths) is None
    for path in paths:
        for rel in path["relationships"]:
            assert rel["rel_type"] != "CALLS"


def test_the_request_models_have_no_policy_or_rel_type_field(client_for):
    import api

    client_for()
    for model_name in ("InvestigationRequest", "ImpactRequest"):
        fields = set(getattr(api, model_name).model_fields)
        assert not {f for f in fields if "policy" in f.lower()}
        assert not {f for f in fields if "rel_type" in f.lower()}


def test_a_client_cannot_override_an_evaluation_deployment_either(
        client_for):
    """Symmetry: the client field is inert in both directions, so it
    cannot force production off either."""
    client = client_for(EVAL_ENV)
    response = client.post("/investigations",
                           json={**QUESTION, "policy": "production"})
    assert target_path(response.json()["impact_paths"]) is not None


# -- 5. bad configuration fails loudly ----------------------------------


def test_an_unknown_policy_name_is_a_configuration_error(client_for):
    client = client_for({"TRAVERSAL_POLICY": "calls_please",
                         "ENABLE_EVAL_POLICIES": "true"})
    response = client.post("/investigations", json=QUESTION)
    assert response.status_code == 500
    detail = response.json()["detail"]
    assert detail["error"] == "invalid_configuration"
    assert "calls_please" in detail["message"]


def test_an_evaluation_policy_without_its_opt_in_is_refused(client_for):
    """Not a silent downgrade to production: an operator who asked for
    variant C must not be handed production results."""
    client = client_for({"TRAVERSAL_POLICY": "eval_calls_variant_c"})
    response = client.post("/investigations", json=QUESTION)
    assert response.status_code == 500
    assert response.json()["detail"]["error"] == "invalid_configuration"
    assert "ENABLE_EVAL_POLICIES" in response.json()["detail"]["message"]


def test_an_unparsable_opt_in_is_refused(client_for):
    client = client_for({"TRAVERSAL_POLICY": "eval_calls_variant_c",
                         "ENABLE_EVAL_POLICIES": "maybe"})
    assert client.post("/investigations", json=QUESTION).status_code == 500


def test_a_bad_policy_setting_fails_at_startup(monkeypatch):
    """The spec allows failing startup *or* returning a clear error.
    This configuration does both: `load_config` raises, so anything
    that builds configuration at boot -- including the retriever --
    refuses to start rather than coming up on the wrong policy."""
    from app_config import ConfigError

    monkeypatch.setenv("TRAVERSAL_POLICY", "calls_please")
    monkeypatch.setenv("ENABLE_EVAL_POLICIES", "true")
    with pytest.raises(ConfigError):
        load_config(require=False)
    with pytest.raises(ConfigError):
        GraphRetriever(graph_name=DEMO_GRAPH)


def test_the_opt_in_alone_does_not_change_the_policy(client_for):
    """Enabling evaluation policies must not itself select one."""
    import api

    client = client_for({"ENABLE_EVAL_POLICIES": "true"})
    assert api.traversal_policy() == "production"
    assert {p["hops"] for p in paths_of(
        client.post("/investigations", json=QUESTION))} == {1}


def test_an_unknown_policy_cannot_smuggle_in_a_predicate(client_for):
    """A name that is not in the registry enables nothing at all --
    it is refused before any traversal happens."""
    for name in ("CALLS", "eval_calls_variant_d", "production;CALLS", ""):
        env = {"ENABLE_EVAL_POLICIES": "true"}
        if name:
            env["TRAVERSAL_POLICY"] = name
        client = client_for(env)
        response = client.post("/investigations", json=QUESTION)
        if not name:
            # Absent means production, which is the safe default.
            assert response.status_code == 200
            assert {p["hops"] for p in response.json()["impact_paths"]} == {1}
        else:
            assert response.status_code == 500, name


# -- 6. weak evidence stays blocked at the HTTP boundary ----------------


def test_only_a_fully_verified_path_is_labelled_source_backed(client_for):
    """The trust contract, checked at the HTTP boundary under both
    policies.

    `supports_impact_claim` means "a candidate worth reviewing", not
    "proven". The demo graph contains a good example of the
    difference: `release pipeline -AFFECTS-> v2 indexes`, quoted from
    "release pipeline will emit v2 indexes", is a traversable path
    whose predicate the validator does not accept -- "emit" is not an
    AFFECTS cue. It is returned, and it is labelled
    `inferred_hypothesis`.

    What must never happen is the reverse: a path called
    `source_backed` while an edge on it is unverified, negated or
    uncertain. That is the assertion here.
    """
    for env in ({}, EVAL_ENV):
        client = client_for(env)
        for path in paths_of(client.post("/investigations", json=QUESTION)):
            if path["claim_status"] != "source_backed":
                continue
            assert path["all_predicates_verified"] is True
            for rel in path["relationships"]:
                assert rel["predicate_verified"] is True
                assert rel["predicate_polarity"] == "supported"


def test_an_unverified_predicate_downgrades_the_claim(client_for):
    """The other half: an unverified edge must be *labelled*, not
    silently presented as evidence."""
    client = client_for()
    unverified = [
        p for p in paths_of(client.post("/investigations", json=QUESTION))
        if not p["all_predicates_verified"]]
    assert unverified, (
        "expected the AFFECTS/'emit' path, which the validator does "
        "not verify -- if this is gone, update the test")
    for path in unverified:
        assert path["claim_status"] != "source_backed"
        assert path["contains_unverified_edges"] is True
        assert path["caveat"]


def test_direction_invalid_paths_are_returned_but_never_as_claims(
        client_for):
    """Two CALLS edges pointing *into* origin-mapper make siblings, not
    a chain. Variant C admits the predicate; the direction check still
    refuses the claim."""
    client = client_for(EVAL_ENV)
    paths = paths_of(client.post("/investigations", json=QUESTION))
    converging = [p for p in paths
                  if len(p["relationships"]) == 2
                  and p["relationships"][1]["target"]["id"] == MIDDLE_ID]
    assert converging, "expected converging pairs in the demo graph"
    for path in converging:
        assert path["supports_impact_claim"] is False


def test_every_returned_quotation_is_real_text(client_for):
    """No path may cite a passage that is not in the chunk it names."""
    client = client_for(EVAL_ENV)
    graph = GraphRetriever(graph_name=DEMO_GRAPH).connect()
    seen = 0
    for path in paths_of(client.post("/investigations", json=QUESTION)):
        for rel in path["relationships"]:
            passage, chunk_id = (rel.get("evidence_passage"),
                                 rel.get("evidence_chunk_id"))
            if not passage or not chunk_id:
                continue
            rows = graph.query("MATCH (c:Chunk {id:$i}) RETURN c.text",
                               {"i": chunk_id}).result_set
            assert rows and passage in rows[0][0], passage
            seen += 1
    assert seen, "no quoted edges were checked"


# -- 7. the known gap, still explicit and no worse ----------------------


def test_the_permission_only_edge_is_unchanged_by_the_api_work(client_for):
    """A limitation this change neither fixes nor worsens.

    "minimal privileges for origin-mapper to query job metadata APIs"
    scopes a permission, and is an impact claim today. It is reachable
    under the production policy as a one-hop path, so exposing variant
    C over HTTP does not make it newly available -- the same edge, the
    same claim, one hop further along.

    Rejecting it needs the validator to tell a permission scope from a
    data flow. See docs/calls-policy-traversal-isolation.md.
    """
    permission_target = "job_metadata_apis__data"

    client = client_for()
    production = paths_of(client.post("/investigations", json={
        **QUESTION, "entity": "origin-mapper"}))
    reachable_in_production = any(
        rel["target"]["id"] == permission_target
        for path in production for rel in path["relationships"])
    assert reachable_in_production, (
        "the known gap changed: the permission edge is no longer a "
        "production one-hop claim -- update this test and the report")

    client = client_for(EVAL_ENV)
    evaluation = paths_of(client.post("/investigations", json=QUESTION))
    via_permission = [
        p for p in evaluation
        if any(r["target"]["id"] == permission_target
               for r in p["relationships"])]
    # It appears, and it is still only ever quoted from its real
    # sentence -- the gap is not widened into a fabricated claim.
    for path in via_permission:
        for rel in path["relationships"]:
            if rel["target"]["id"] == permission_target:
                assert "minimal privileges" in rel["evidence_passage"]


# -- protected state -----------------------------------------------------


@pytest.mark.parametrize("graph_name,nodes,edges", [
    ("CompanyBrainSmokeTest", 9, 12),
    ("CompanyBrainBenchmark", 573, 1752),
])
def test_protected_graph_counts_are_unchanged(
        demo_available, graph_name, nodes, edges):
    graph = GraphRetriever(graph_name=graph_name).connect()
    assert graph.query("MATCH (n) RETURN count(n)").result_set[0][0] == nodes
    assert graph.query(
        "MATCH ()-[r]->() RETURN count(r)").result_set[0][0] == edges


@pytest.mark.parametrize("relpath,digest", [
    ("reports/phase-g2-gold-set.jsonl", "2b8716d5"),
    ("reports/phase-g2-dependency-pilot.json", "2e4dbe7b"),
])
def test_frozen_artifact_hashes_are_unchanged(relpath, digest):
    path = PROJECT_ROOT / relpath
    if not path.exists():
        pytest.skip(f"{relpath} not present")
    assert hashlib.sha256(path.read_bytes()).hexdigest().startswith(digest)


def test_the_production_allowlist_is_unchanged():
    from evidence import DEPENDENCY_PREDICATES
    from retrieval import ALL_REL_TYPES, TRAVERSABLE_REL_TYPES
    from traversal_policy import PRODUCTION

    assert set(TRAVERSABLE_REL_TYPES) == {
        "AFFECTS", "DEPENDS_ON", "PART_OF_SYSTEM"}
    assert set(DEPENDENCY_PREDICATES) == set(TRAVERSABLE_REL_TYPES)
    assert "CALLS" not in ALL_REL_TYPES
    assert PRODUCTION.traversable == frozenset(DEPENDENCY_PREDICATES)


# -- /health reports the policy honestly ---------------------------------


def test_health_reports_the_production_policy(client_for):
    body = client_for().get("/health").json()
    assert body["traversal_policy"] == "production"
    assert body["evaluation_mode"] is False
    assert set(body["traversable_predicates"]) == {
        "AFFECTS", "DEPENDS_ON", "PART_OF_SYSTEM"}


def test_health_reports_an_evaluation_deployment_as_evaluation(client_for):
    """A deployment running variant C must say so. A UI badge reading
    "Production" here would be the one lie it exists to prevent."""
    body = client_for(EVAL_ENV).get("/health").json()
    assert body["traversal_policy"] == "eval_calls_variant_c"
    assert body["evaluation_mode"] is True
    assert "CALLS" in body["traversable_predicates"]


def test_an_unreadable_policy_is_null_not_production(client_for):
    """The honesty case. Misconfigured is its own state: reporting
    "production" would tell an operator the safe thing is running when
    nothing could be resolved at all."""
    body = client_for({"TRAVERSAL_POLICY": "calls_please",
                       "ENABLE_EVAL_POLICIES": "true"}).get("/health").json()
    assert body["traversal_policy"] is None
    assert body["evaluation_mode"] is None
    assert body["traversable_predicates"] == []


def test_health_keeps_api_and_graph_health_separate(client_for):
    """Two independent facts. A UI must not infer either from the
    other, so both are always present."""
    body = client_for().get("/health").json()
    assert "status" in body and "graph_reachable" in body
    assert isinstance(body["graph_reachable"], bool)
