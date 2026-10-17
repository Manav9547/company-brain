"""Day 1 check 3 of 4: ingest one document through the GraphRAG SDK.

Real ingestion only. If extraction, embedding, or the graph write fails,
this script fails -- it never falls back to hand-written graph writes.

API used (graphrag_sdk 1.4.0, read from the installed package):
    GraphRAG(connection=ConnectionConfig(...), llm=LiteLLM(...),
             embedder=LiteLLMEmbedder(...), ontology=Ontology(...),
             embedding_dimension=int)
    await graph.update(source=..., document_id=..., if_missing="ingest")
    await graph.finalize()

update() rather than ingest(): ingest() is additive, so a second run on
the same file appends another chunk and a duplicate set of edges.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import PROJECT_ROOT, ConfigError, load_config  # noqa: E402

SAMPLE_DOC = PROJECT_ROOT / "data" / "smoke" / "sample_decision.md"

# Stable id: the same document on every run, so a rerun updates in place
# instead of creating a second Document node.
DOCUMENT_ID = "smoke:DEC-SMOKE-001"

# Property names the SDK writes onto every extracted entity node itself.
# graphrag_sdk 1.4.0 builds an entity's properties as
#
#     props = {"name": ..., "type": ..., "description": ...,
#              "source_chunk_ids": ...}   # plus "spans" when present
#     props.update(ent.attributes)        # <- ontology attributes win
#
# (``_entities_to_nodes``, graphrag_sdk/ingestion/extraction_strategies/
# graph_extraction.py). The ontology layer does not validate against these
# names, so declaring an Attribute called "name" replaces the SDK's entity
# name with whatever the LLM returned for that attribute -- usually nothing.
# ``finalize()`` then runs
#
#     MATCH (e:__Entity__) WHERE e.name IS NULL DETACH DELETE e
#
# (api/main.py) and deletes every entity in the graph, while ingestion still
# reports a healthy nodes_created count. That is the Day 1 bug; this guard
# makes it a startup error instead of a silent empty graph.
RESERVED_ENTITY_PROPERTIES = frozenset(
    {"name", "type", "description", "source_chunk_ids", "spans", "id"}
)


class OntologyCollisionError(RuntimeError):
    """An ontology attribute would shadow an SDK-managed entity property."""


def assert_no_reserved_attributes(ontology) -> None:
    """Fail fast if any entity declares an SDK-reserved property name.

    Raising here costs one startup check. Not raising costs a full
    ingestion run that reports success and leaves an empty graph.
    """
    collisions: list[str] = []
    for entity in ontology.entities:
        for attribute in entity.properties or []:
            if attribute.name in RESERVED_ENTITY_PROPERTIES:
                collisions.append(f"{entity.label}.{attribute.name}")
    if collisions:
        raise OntologyCollisionError(
            "Ontology attributes collide with SDK-managed entity properties: "
            + ", ".join(sorted(collisions))
            + ". These are set by the SDK and a same-named ontology attribute "
            "overwrites them; a NULL name makes finalize() delete the entity. "
            f"Reserved: {', '.join(sorted(RESERVED_ENTITY_PROPERTIES))}."
        )


def build_ontology():
    """A minimal schema for the sample decision record.

    Small on purpose: project, service, person, team, decision. The SDK
    may still extract types outside this set; the inspection script
    reports what actually landed rather than what was asked for.

    Do not declare an attribute called ``name``. ``name``, ``type``,
    ``description``, ``source_chunk_ids``, ``spans`` and ``id`` are set by
    the SDK itself, and a same-named ontology attribute overwrites the
    system value (see ``_entities_to_nodes`` in
    graphrag_sdk/ingestion/extraction_strategies/graph_extraction.py).
    Declaring ``name`` leaves every entity with a NULL name, and
    ``finalize()`` then deletes them all as stubs.
    """
    from graphrag_sdk import Attribute, Entity, Ontology, Relation

    entities = [
        Entity(label="Project", description="A product or delivery project"),
        Entity(label="Service", description="A deployed software service"),
        Entity(label="Person", description="A named individual"),
        Entity(
            label="Team",
            description="A group that owns services or projects",
        ),
        Entity(
            label="Decision",
            description="An architecture decision record",
            properties=[
                Attribute(
                    name="decision_id",
                    type="STRING",
                    description="Identifier such as DEC-SMOKE-001",
                ),
                Attribute(
                    name="status",
                    type="STRING",
                    description="Accepted, Proposed, or Superseded",
                ),
            ],
        ),
    ]

    relations = [
        Relation(
            label="DEPENDS_ON",
            description="Source requires target",
            patterns=[("Project", "Service")],
        ),
        Relation(
            label="OWNS",
            description="Source is accountable for target",
            patterns=[("Person", "Project"), ("Team", "Service")],
        ),
        Relation(
            label="AFFECTS",
            description="Decision changes the target",
            patterns=[("Decision", "Project"), ("Decision", "Service")],
        ),
    ]

    ontology = Ontology(entities=entities, relations=relations)
    assert_no_reserved_attributes(ontology)
    return ontology


async def run(reset: bool) -> int:
    print("=" * 62)
    print("Company Brain - Day 1 check 3/4: GraphRAG SDK ingestion")
    print("=" * 62)

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"\n  FAIL - {exc}")
        return 1

    if not SAMPLE_DOC.exists():
        print(f"\n  FAIL - sample document not found: {SAMPLE_DOC}")
        return 1

    try:
        import graphrag_sdk
        from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder
    except ImportError as exc:
        print(f"\n  FAIL - graphrag_sdk not importable: {exc}")
        return 1

    print(f"\ngraphrag_sdk   {graphrag_sdk.__version__}")
    print(f"LLM            {config.llm_model}")
    print(f"Embedder       {config.embedding_model} (dim {config.embedding_dimension})")
    print(f"Graph          {config.falkordb_graph_name}")
    print(f"Document       {SAMPLE_DOC.name}  id={DOCUMENT_ID}")

    connection = ConnectionConfig(
        host=config.falkordb_host,
        port=config.falkordb_port,
        username=config.falkordb_username,
        password=config.falkordb_password,
        graph_name=config.falkordb_graph_name,
    )

    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model,
        api_key=config.llm_api_key,
        # Gemini returns 3072 values by default; the vector index is built
        # for config.embedding_dimension, so ask for exactly that many.
        dimensions=config.embedding_dimension,
    )

    # Prove the embedder agrees on the dimension before anything is written.
    # A mismatch here is a clear config error; discovered mid-ingest it is
    # an opaque FalkorDB vector rejection.
    print("\nProbing embedder...")
    try:
        vector = await asyncio.to_thread(embedder.embed_query, "dimension probe")
    except Exception as exc:  # noqa: BLE001
        print(f"  FAIL - embedding call failed: {type(exc).__name__}: {exc}")
        return 1
    if len(vector) != config.embedding_dimension:
        print(
            f"  FAIL - embedder returned {len(vector)} values but the vector "
            f"index expects {config.embedding_dimension}. Set "
            f"EMBEDDING_DIMENSION={len(vector)} in .env, or choose a model "
            f"that honours the requested dimension."
        )
        return 1
    print(f"  OK - {len(vector)} values, matches the index dimension")

    graph = GraphRAG(
        connection=connection,
        llm=llm,
        embedder=embedder,
        ontology=build_ontology(),
        embedding_dimension=config.embedding_dimension,
    )

    started = time.perf_counter()
    try:
        async with graph:
            if reset:
                print("\n--reset given: dropping the smoke graph first")
                await graph.delete_all()

            # ingest() is additive: a second call on the same document adds
            # another chunk plus a fresh set of RELATES / MENTIONED_IN edges.
            # update() re-syncs instead -- it replaces the document's chunks,
            # re-extracts, and deletes entities left orphaned by the change.
            # if_missing="ingest" makes the very first run a plain ingestion,
            # so one code path is correct on both the first and later runs.
            print("\nIngesting (update with if_missing=ingest)...")
            result = await graph.update(
                source=str(SAMPLE_DOC),
                document_id=DOCUMENT_ID,
                if_missing="ingest",
            )

            print("\nFinalizing (dedup, entity embeddings, indexes)...")
            final = await graph.finalize()

            stats = await graph.get_statistics()
    except Exception as exc:  # noqa: BLE001 - report the real blocker
        elapsed = time.perf_counter() - started
        print(f"\n  FAIL after {elapsed:.1f}s - {type(exc).__name__}: {exc}")
        return 1

    elapsed = time.perf_counter() - started

    print("\nIngestion result")
    print(f"  nodes_created          {result.nodes_created}")
    print(f"  relationships_created  {result.relationships_created}")
    print(f"  chunks_indexed         {result.chunks_indexed}")

    print("\nFinalize result")
    print(f"  entities_deduplicated  {final.entities_deduplicated}")
    print(f"  entities_embedded      {final.entities_embedded}")
    print(f"  relationships_embedded {final.relationships_embedded}")

    print("\nGraph statistics")
    for key, value in stats.items():
        print(f"  {key:<22} {value}")

    print(f"\nElapsed        {elapsed:.1f}s")

    print("\nResult")

    # Structural nodes alone are not a pass. The SDK happily writes a
    # Document and a Chunk even when every extraction call failed, so
    # require evidence that entities were extracted and linked back to
    # the chunk they came from.
    #
    # Judged on the state of the graph, not on this run's counters: a
    # re-run whose content is unchanged short-circuits on the stored
    # content hash and legitimately reports zero new nodes.
    problems: list[str] = []
    if not stats.get("mention_edge_count"):
        problems.append(
            "no MENTIONED_IN edges - the LLM extracted no entities "
            "(check the model id and the provider errors above)"
        )
    if not stats.get("relates_edge_count"):
        problems.append("no RELATES edges between extracted entities")
    if stats.get("node_count", 0) < 3:
        problems.append(f"only {stats.get('node_count', 0)} nodes in the graph")

    if problems:
        for problem in problems:
            print(f"  FAIL - {problem}")
        return 1

    print("  PASS - the SDK extracted entities and wrote them to FalkorDB")
    print("  Next: python scripts/inspect_smoke_graph.py")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest the Day 1 smoke document.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop the smoke-test graph before ingesting (test data only).",
    )
    args = parser.parse_args()
    return asyncio.run(run(reset=args.reset))


if __name__ == "__main__":
    raise SystemExit(main())
