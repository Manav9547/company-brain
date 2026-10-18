"""Apply R1-R5 entity merges to the benchmark graph. Scoped and idempotent.

What this does, per merge group: picks the canonical survivor, re-points
every edge from the duplicates onto it, unions their provenance (spans
and source_chunk_ids), records the duplicate names as aliases so the old
spelling still resolves, then deletes the duplicate nodes.

Safety properties, all tested:

* **Scoped.** Operates only on entity ids it has resolved from a merge
  group in one named graph. No ``delete_all``, no label-wide or
  database-wide statement, no re-ingestion.
* **Idempotent.** A second run finds the duplicates already gone and
  reports "already merged". Re-pointing uses MERGE semantics, so no
  duplicate edge is ever created.
* **Lossless for edges.** Every incoming and outgoing RELATES edge of a
  duplicate is re-pointed, with its ``fact`` and other properties
  carried over. MENTIONED_IN edges are re-pointed too, so provenance to
  every source chunk survives.
* **Rule-governed.** Only groups that :func:`propose_merges` returns are
  eligible, so R1 (groundedness), R3 (same type) and R5 (specificity)
  all apply. Nothing merges on name similarity, and nothing merges
  across types.

    python scripts/merge_entities.py              # dry run, shows the plan
    python scripts/merge_entities.py --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402
from entity_resolution import (  # noqa: E402
    EntityRecord,
    load_entities_from_graph,
    propose_merges,
)


class MergeError(RuntimeError):
    """The graph did not look the way a safe merge requires."""


def _load_spans(raw) -> dict:
    if not raw:
        return {}
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return {}
    return dict(raw) if isinstance(raw, dict) else {}


def pick_survivor(members: list[EntityRecord]) -> tuple[EntityRecord, list]:
    """Canonical survivor and the duplicates to fold into it.

    The shortest name wins (R2 says the redundant type suffix is not
    part of the name), ties broken lexicographically so the choice is
    deterministic across runs. An ASCII spelling therefore beats an
    accented one of equal length, which is what we want for an id.
    """
    ordered = sorted(members, key=lambda m: (len(m.name), m.name))
    return ordered[0], ordered[1:]


def merge_group(graph, survivor: EntityRecord, duplicates: list, *, apply: bool) -> dict:
    """Fold duplicates into survivor. Returns what happened."""
    outcome = {
        "survivor": survivor.name,
        "survivor_id": survivor.entity_id,
        "type": survivor.type,
        "duplicates": [d.name for d in duplicates],
        "already_merged": [],
        "edges_repointed": 0,
        "mentions_repointed": 0,
        "aliases_added": [],
        "deleted": [],
    }

    present = {
        row[0]
        for row in graph.query(
            "MATCH (e:__Entity__) WHERE e.id IN $ids RETURN e.id",
            {"ids": [d.entity_id for d in duplicates] + [survivor.entity_id]},
        ).result_set
    }
    if survivor.entity_id not in present:
        raise MergeError(f"survivor {survivor.entity_id!r} is not in the graph")

    for duplicate in duplicates:
        if duplicate.entity_id not in present:
            outcome["already_merged"].append(duplicate.name)
            continue

        params = {"keep": survivor.entity_id, "drop": duplicate.entity_id}

        if not apply:
            counts = graph.query(
                "MATCH (d:__Entity__ {id:$drop}) "
                "OPTIONAL MATCH (d)-[out:RELATES]->() "
                "OPTIONAL MATCH ()-[inc:RELATES]->(d) "
                "OPTIONAL MATCH (d)-[m:MENTIONED_IN]->() "
                "RETURN count(DISTINCT out), count(DISTINCT inc), count(DISTINCT m)",
                params,
            ).result_set[0]
            outcome["edges_repointed"] += counts[0] + counts[1]
            outcome["mentions_repointed"] += counts[2]
            outcome["aliases_added"].append(duplicate.name)
            continue

        # -- outgoing RELATES ----------------------------------------
        # MERGE on (keep, rel_type, target) so re-pointing twice cannot
        # create a second edge. Properties are copied only when the edge
        # is newly created, so an existing edge's fact is not clobbered.
        graph.query(
            "MATCH (d:__Entity__ {id:$drop})-[r:RELATES]->(t) "
            "MATCH (k:__Entity__ {id:$keep}) "
            "WHERE t.id <> $keep "
            "MERGE (k)-[n:RELATES {rel_type: r.rel_type, fact: r.fact}]->(t) "
            "ON CREATE SET n = properties(r)",
            params,
        )
        # -- incoming RELATES ----------------------------------------
        graph.query(
            "MATCH (s)-[r:RELATES]->(d:__Entity__ {id:$drop}) "
            "MATCH (k:__Entity__ {id:$keep}) "
            "WHERE s.id <> $keep "
            "MERGE (s)-[n:RELATES {rel_type: r.rel_type, fact: r.fact}]->(k) "
            "ON CREATE SET n = properties(r)",
            params,
        )
        # -- provenance ----------------------------------------------
        graph.query(
            "MATCH (d:__Entity__ {id:$drop})-[:MENTIONED_IN]->(c:Chunk) "
            "MATCH (k:__Entity__ {id:$keep}) "
            "MERGE (k)-[:MENTIONED_IN]->(c)",
            params,
        )

        # Count what now exists, for the report.
        outcome["edges_repointed"] += graph.query(
            "MATCH (d:__Entity__ {id:$drop})-[r:RELATES]-() RETURN count(r)",
            params,
        ).result_set[0][0]
        outcome["mentions_repointed"] += graph.query(
            "MATCH (d:__Entity__ {id:$drop})-[m:MENTIONED_IN]->() RETURN count(m)",
            params,
        ).result_set[0][0]

        # -- union spans + source_chunk_ids, record the alias ---------
        row = graph.query(
            "MATCH (k:__Entity__ {id:$keep}), (d:__Entity__ {id:$drop}) "
            "RETURN k.spans, d.spans, k.source_chunk_ids, d.source_chunk_ids, "
            "k.aliases, d.name, k.description, d.description",
            params,
        ).result_set[0]
        spans = {**_load_spans(row[0]), **_load_spans(row[1])}
        chunk_ids = sorted({*(row[2] or []), *(row[3] or [])})
        aliases = sorted({*(row[4] or []), row[5]} - {survivor.name})
        description = row[6] or row[7] or ""

        graph.query(
            "MATCH (k:__Entity__ {id:$keep}) "
            "SET k.spans = $spans, k.source_chunk_ids = $chunks, "
            "k.aliases = $aliases, k.description = $desc",
            {
                **params,
                "spans": json.dumps(spans),
                "chunks": chunk_ids,
                "aliases": aliases,
                "desc": description,
            },
        )
        outcome["aliases_added"] = aliases

        # -- remove the duplicate ------------------------------------
        graph.query("MATCH (d:__Entity__ {id:$drop}) DETACH DELETE d", params)
        outcome["deleted"].append(duplicate.name)

    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply R1-R5 entity merges.")
    parser.add_argument(
        "--apply", action="store_true", help="execute (default is a dry run)"
    )
    parser.add_argument(
        "--graph",
        choices=("benchmark", "smoke"),
        default="benchmark",
        help="which configured graph to operate on (default: benchmark)",
    )
    parser.add_argument(
        "--graph-name",
        default=None,
        help="operate on this graph by name instead, e.g. an isolated "
             "demo graph. Overrides --graph.",
    )
    args = parser.parse_args()

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    try:
        from falkordb import FalkorDB
    except ImportError as exc:
        print(f"FAIL - falkordb client not installed: {exc}")
        return 1

    graph_name = args.graph_name or (
        config.falkordb_benchmark_graph_name
        if args.graph == "benchmark"
        else config.falkordb_graph_name
    )

    try:
        client = FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1
    if graph_name not in graphs:
        print(f"FAIL - graph {graph_name!r} does not exist")
        return 1

    graph = client.select_graph(graph_name)

    print("=" * 68)
    print(f"Entity merge - {'APPLY' if args.apply else 'DRY RUN'}")
    print("=" * 68)
    print(f"\nGraph  {graph_name}")

    before = {
        "entities": graph.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
        "relates": graph.query("MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
        "mentions": graph.query(
            "MATCH ()-[m:MENTIONED_IN]->() RETURN count(m)"
        ).result_set[0][0],
    }
    print(f"Before entities={before['entities']} relates={before['relates']} "
          f"mentions={before['mentions']}")

    groups = propose_merges(load_entities_from_graph(graph))
    if not groups:
        print("\nNo merge groups proposed by R1-R5. Nothing to do.")
        print("\nPASS - graph is free of rule-detectable duplicates")
        return 0

    print(f"\n{len(groups)} merge group(s) proposed by R1-R5:")
    outcomes = []
    for group in groups:
        survivor, duplicates = pick_survivor(group.members)
        print(f"\n  {[m.name for m in group.members]}")
        print(f"    survivor   {survivor.name!r} ({survivor.type}) id={survivor.entity_id}")
        print(f"    duplicates {[d.name for d in duplicates]}")
        try:
            outcome = merge_group(graph, survivor, duplicates, apply=args.apply)
        except MergeError as exc:
            print(f"    FAIL - {exc}")
            return 1
        outcomes.append(outcome)
        if outcome["already_merged"]:
            print(f"    already merged: {outcome['already_merged']}")
        print(f"    edges re-pointed    {outcome['edges_repointed']}")
        print(f"    mentions re-pointed {outcome['mentions_repointed']}")
        print(f"    aliases             {outcome['aliases_added']}")
        if outcome["deleted"]:
            print(f"    deleted             {outcome['deleted']}")

    after = {
        "entities": graph.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
        "relates": graph.query("MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
        "mentions": graph.query(
            "MATCH ()-[m:MENTIONED_IN]->() RETURN count(m)"
        ).result_set[0][0],
    }
    print(f"\nAfter  entities={after['entities']} relates={after['relates']} "
          f"mentions={after['mentions']}")

    if not args.apply:
        print("\nDRY RUN - nothing was changed. Re-run with --apply.")
        return 0

    remaining = propose_merges(load_entities_from_graph(graph))
    print("\nResult")
    if remaining:
        print(f"  FAIL - {len(remaining)} group(s) still unmerged: "
              + "; ".join(str([m.name for m in g.members]) for g in remaining))
        return 1
    print(f"  PASS - {len(outcomes)} group(s) merged, no duplicates remain")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
