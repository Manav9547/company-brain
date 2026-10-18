"""Restore a graph from a JSON export written by `export_graphs.py`.

The other half of the durability story. An export nobody has restored is
a guess, not a backup, so `--self-test` round-trips a real graph into a
scratch name and compares counts and properties.

Safety
------
* Refuses to write to a graph that already has nodes, unless `--force`.
* Refuses outright to write to `CompanyBrainSmokeTest` or
  `CompanyBrainBenchmark`. Those are protected fixtures; restoring over
  one would destroy the baseline that every integration test asserts
  against. Restore them under a new name and compare first.
* Creates nothing else: no ontology, no indexes, no ingestion.

    python scripts/import_graphs.py --self-test
    python scripts/import_graphs.py --file data/graph-exports/X.json --into XRestored
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import ConfigError, load_config  # noqa: E402

# Never restore over these. They are the baselines the test suite pins.
PROTECTED = frozenset({"CompanyBrainSmokeTest", "CompanyBrainBenchmark"})


class ImportError_(RuntimeError):
    """The restore was refused, or the export did not look restorable."""


def _client():
    config = load_config(require=False)
    from falkordb import FalkorDB

    return FalkorDB(
        host=config.falkordb_host,
        port=config.falkordb_port,
        username=config.falkordb_username,
        password=config.falkordb_password,
    )


def _labels_clause(labels: list[str]) -> str:
    """Render labels for a CREATE. Labels cannot be parameterised."""
    safe = []
    for label in labels:
        if not label.replace("_", "").isalnum():
            raise ImportError_(f"refusing unsafe label {label!r}")
        safe.append(f"`{label}`")
    return ":".join(safe) if safe else ""


def restore(graph, payload: dict, *, force: bool = False) -> dict:
    existing = graph.query("MATCH (n) RETURN count(n)").result_set[0][0]
    if existing and not force:
        raise ImportError_(
            f"target already holds {existing} node(s); pass --force to "
            "overwrite, or restore under a new name")
    if existing and force:
        graph.query("MATCH (n) DETACH DELETE n")

    # Nodes first, keyed by the exporter's internal id so edges can find
    # their endpoints even when a node carries no application `id`.
    internal_to_key: dict[int, str] = {}
    for node in payload["nodes"]:
        labels = _labels_clause(node["labels"])
        props = dict(node["properties"])
        key = props.get("id") or f"__internal_{node['internal_id']}"
        props["__restore_key"] = key
        internal_to_key[node["internal_id"]] = key
        graph.query(f"CREATE (n:{labels}) SET n = $props", {"props": props})

    edges = 0
    for edge in payload["edges"]:
        src = edge.get("source") or internal_to_key.get(
            edge.get("source_internal_id"))
        tgt = edge.get("target") or internal_to_key.get(
            edge.get("target_internal_id"))
        if src is None or tgt is None:
            raise ImportError_(f"edge with unresolvable endpoints: {edge}")
        label = edge["label"]
        if not label.replace("_", "").isalnum():
            raise ImportError_(f"refusing unsafe relationship type {label!r}")
        graph.query(
            f"MATCH (a {{__restore_key: $src}}), (b {{__restore_key: $tgt}}) "
            f"CREATE (a)-[r:`{label}`]->(b) SET r = $props",
            {"src": src, "tgt": tgt, "props": dict(edge["properties"])},
        )
        edges += 1

    # The scaffolding key is not part of the data.
    graph.query("MATCH (n) REMOVE n.__restore_key")

    return {
        "nodes": graph.query("MATCH (n) RETURN count(n)").result_set[0][0],
        "edges": graph.query(
            "MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
    }


def compare(graph, payload: dict) -> list[str]:
    """Differences between a restored graph and the export it came from."""
    problems = []
    for what, query in (
        ("nodes", "MATCH (n) RETURN count(n)"),
        ("edges", "MATCH ()-[r]->() RETURN count(r)"),
    ):
        actual = graph.query(query).result_set[0][0]
        expected = payload["counts"][what]
        if actual != expected:
            problems.append(f"{what}: restored {actual} != exported {expected}")

    for rel_type, expected in (payload.get("relates_by_rel_type") or {}).items():
        actual = graph.query(
            "MATCH ()-[r:RELATES]->() WHERE r.rel_type = $t RETURN count(r)",
            {"t": rel_type},
        ).result_set[0][0]
        if actual != expected:
            problems.append(
                f"RELATES/{rel_type}: restored {actual} != exported {expected}")
    return problems


def self_test(client, source: str, scratch: str) -> int:
    """Round-trip a real export and prove the restore is faithful."""
    path = PROJECT_ROOT / "data" / "graph-exports" / f"{source}.json"
    if not path.exists():
        print(f"FAIL - no export at {path}")
        return 1
    payload = json.loads(path.read_text(encoding="utf-8"))

    print(f"Round-tripping {source} -> {scratch}")
    graph = client.select_graph(scratch)
    try:
        result = restore(graph, payload, force=True)
    except ImportError_ as exc:
        print(f"FAIL - {exc}")
        return 1
    print(f"  restored {result['nodes']} nodes / {result['edges']} edges")

    problems = compare(graph, payload)

    # Spot-check that evidence survived, not just the shape.
    quoted = graph.query(
        "MATCH ()-[r:RELATES]->() WHERE r.source_quote IS NOT NULL "
        "RETURN count(r)").result_set[0][0]
    expected_quoted = sum(
        1 for e in payload["edges"] if e["properties"].get("source_quote"))
    if quoted != expected_quoted:
        problems.append(
            f"quoted edges: restored {quoted} != exported {expected_quoted}")
    print(f"  edges carrying a source quote: {quoted}")

    graph.delete()
    print(f"  scratch graph {scratch} deleted")

    if problems:
        print("\nFAIL - round trip is not faithful:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nPASS - export restores faithfully")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore a graph export.")
    parser.add_argument("--file", help="path to an export JSON")
    parser.add_argument("--into", help="graph name to restore into")
    parser.add_argument("--force", action="store_true",
                        help="overwrite a non-empty target")
    parser.add_argument("--self-test", action="store_true",
                        help="round-trip a known export and verify it")
    parser.add_argument("--source", default="CompanyBrainChainDemoV5",
                        help="graph to round-trip in --self-test")
    args = parser.parse_args()

    try:
        client = _client()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1

    if args.self_test:
        return self_test(client, args.source, f"{args.source}__RestoreSelfTest")

    if not args.file or not args.into:
        print("FAIL - provide --file and --into, or --self-test")
        return 1
    if args.into in PROTECTED:
        print(f"FAIL - {args.into} is protected. Restore under another name "
              "and compare before replacing anything.")
        return 1

    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    try:
        result = restore(client.select_graph(args.into), payload,
                         force=args.force)
    except ImportError_ as exc:
        print(f"FAIL - {exc}")
        return 1
    print(f"Restored {result['nodes']} nodes / {result['edges']} edges "
          f"into {args.into}")
    problems = compare(client.select_graph(args.into), payload)
    if problems:
        print("WARN - differences from the export:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("PASS - matches the export")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
