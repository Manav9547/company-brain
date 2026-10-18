"""Export FalkorDB graphs to JSON on disk. Read-only, no container changes.

Why this exists
---------------
`docker inspect company-brain-falkordb` reports ``Mounts: []``. Every
graph -- the 573-node benchmark, the demo chain, all of it -- lives only
in the container's writable layer. RDB snapshotting is on, but it writes
*inside* that layer: the data survives a stop/start and a reboot, and
dies with ``docker rm`` or a Docker Desktop reset.

Re-creating it means re-running ingestion against the LLM, which is slow,
costs money, and is not guaranteed to reproduce the same extraction. So
the graphs are exported to the repository instead, where git protects
them.

What it writes, per graph, to ``data/graph-exports/<name>.json``:

* every node: labels and all properties
* every relationship: type, endpoint ids, all properties
* counts, taken independently of the row dumps so a truncated export
  cannot silently look complete

Deliberately JSON rather than an RDB copy. An RDB is exact but opaque and
tied to a FalkorDB version; JSON can be read, diffed, reviewed and
re-loaded by anything. `--rdb` additionally snapshots the binary, for
when exactness matters more than portability.

    python scripts/export_graphs.py                 # all graphs
    python scripts/export_graphs.py --graph CompanyBrainChainDemoV5
    python scripts/export_graphs.py --verify        # re-read and check counts
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import ConfigError, load_config  # noqa: E402

DEFAULT_OUT = PROJECT_ROOT / "data" / "graph-exports"
FULL_OUT = DEFAULT_OUT / "full"

# Internal graphs the SDK keeps beside each real one. They hold the
# ontology, not company knowledge, and are rebuilt on ingestion.
ONTOLOGY_SUFFIX = "__ontology"

# Properties withheld from a committed export.
#
# `text` is EnterpriseRAG-Bench corpus content. `data/benchmark/cache/`
# is gitignored because the dataset terms ask that the corpus not be
# redistributed, and an export carrying chunk bodies would redistribute
# it by another route. Short evidential quotations on *edges*
# (`source_quote`) are kept, which is the same line .gitignore already
# draws for reports/.
#
# `embedding` is withheld for bulk, not licensing: 256 floats per chunk
# is ~90% of the file and is regenerable from the text.
REDACTED_NODE_PROPERTIES = ("text", "embedding")


def _client():
    config = load_config(require=False)
    from falkordb import FalkorDB

    return FalkorDB(
        host=config.falkordb_host,
        port=config.falkordb_port,
        username=config.falkordb_username,
        password=config.falkordb_password,
    )


def export_graph(graph, *, redact: bool = True) -> dict:
    """Read one graph into a plain dict. Never writes.

    With ``redact`` (the default) the properties in
    ``REDACTED_NODE_PROPERTIES`` are dropped and recorded, so the result
    is safe to commit. The graph's structure, entities, relationships
    and edge quotations all survive redaction.
    """
    nodes = []
    redacted_counts: dict[str, int] = {}
    for (node,) in graph.query("MATCH (n) RETURN n").result_set:
        props = dict(node.properties or {})
        if redact:
            for name in REDACTED_NODE_PROPERTIES:
                if name in props:
                    props.pop(name)
                    redacted_counts[name] = redacted_counts.get(name, 0) + 1
        nodes.append({
            "internal_id": node.id,
            "labels": list(node.labels or []),
            "properties": props,
        })

    edges = []
    rows = graph.query(
        "MATCH (a)-[r]->(b) RETURN a.id, type(r), b.id, r, id(a), id(b)"
    ).result_set
    for src_id, rel_label, tgt_id, rel, src_internal, tgt_internal in rows:
        edges.append({
            # a.id is the stable application id; id(a) is FalkorDB's
            # internal one, kept only so a node without `id` can still
            # be re-linked.
            "source": src_id,
            "target": tgt_id,
            "source_internal_id": src_internal,
            "target_internal_id": tgt_internal,
            "label": rel_label,
            "properties": dict(rel.properties or {}),
        })

    # Counted separately from the dumps above: if a row scan is
    # truncated, the mismatch shows up instead of passing silently.
    counts = {
        "nodes": graph.query("MATCH (n) RETURN count(n)").result_set[0][0],
        "edges": graph.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
    }
    by_label = {}
    for label, count in graph.query(
        "MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) ORDER BY l"
    ).result_set:
        by_label[label] = count
    by_rel_type = {}
    for rel_type, count in graph.query(
        "MATCH ()-[r:RELATES]->() RETURN r.rel_type, count(r) ORDER BY r.rel_type"
    ).result_set:
        by_rel_type[str(rel_type)] = count

    return {
        "counts": counts,
        "redacted": redacted_counts,
        "nodes_by_label": by_label,
        "relates_by_rel_type": by_rel_type,
        "nodes": nodes,
        "edges": edges,
    }


def write_export(name: str, payload: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.json"
    document = {
        "graph": name,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Export of a FalkorDB graph held in a container with no mounted "
            "volume. Restore with scripts/import_graphs.py."
        ),
        "redaction_note": (
            "Chunk 'text' and 'embedding' are withheld: the corpus is "
            "EnterpriseRAG-Bench, whose terms ask it not be redistributed "
            "(see .gitignore), and embeddings are regenerable bulk. Text "
            "can be re-attached by chunk id from data/benchmark/cache/. "
            "Run with --full for an unredacted local copy."
        ),
        **payload,
    }
    path.write_text(json.dumps(document, indent=2, default=str),
                    encoding="utf-8")
    return path


def verify(path: Path) -> tuple[bool, str]:
    """Re-read an export and check it is internally consistent."""
    data = json.loads(path.read_text(encoding="utf-8"))
    counts = data["counts"]
    problems = []
    if len(data["nodes"]) != counts["nodes"]:
        problems.append(
            f"node rows {len(data['nodes'])} != counted {counts['nodes']}")
    if len(data["edges"]) != counts["edges"]:
        problems.append(
            f"edge rows {len(data['edges'])} != counted {counts['edges']}")
    return (not problems), "; ".join(problems) or "consistent"


def main() -> int:
    parser = argparse.ArgumentParser(description="Export FalkorDB graphs.")
    parser.add_argument("--graph", action="append", default=None,
                        help="export only this graph (repeatable)")
    parser.add_argument("--out", default=str(DEFAULT_OUT),
                        help=f"output directory (default: {DEFAULT_OUT})")
    parser.add_argument("--include-ontology", action="store_true",
                        help="also export the __ontology companion graphs")
    parser.add_argument("--verify", action="store_true",
                        help="re-read each export and check its counts")
    parser.add_argument("--full", action="store_true",
                        help="include chunk text and embeddings; writes to "
                             "data/graph-exports/full/, which is gitignored")
    args = parser.parse_args()

    try:
        client = _client()
        available = client.list_graphs()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1

    wanted = args.graph or [
        g for g in available if not g.endswith(ONTOLOGY_SUFFIX)
    ]
    if args.include_ontology and not args.graph:
        wanted = list(available)

    missing = [g for g in wanted if g not in available]
    if missing:
        print(f"FAIL - graph(s) not present: {missing}")
        return 1

    out_dir = Path(args.out)
    if args.full and args.out == str(DEFAULT_OUT):
        out_dir = FULL_OUT
    print("=" * 68)
    print(f"Exporting {len(wanted)} graph(s) to {out_dir}")
    print("  mode:", "FULL (not for commit)" if args.full
          else "redacted (safe to commit)")
    print("=" * 68)

    total_nodes = total_edges = 0
    failures = []
    for name in sorted(wanted):
        payload = export_graph(client.select_graph(name),
                               redact=not args.full)
        path = write_export(name, payload, out_dir)
        counts = payload["counts"]
        total_nodes += counts["nodes"]
        total_edges += counts["edges"]
        redacted = payload.get("redacted") or {}
        note = (f"  [redacted {', '.join(f'{k}x{v}' for k, v in redacted.items())}]"
                if redacted else "")
        line = (f"  {name:30s} {counts['nodes']:>5}n {counts['edges']:>5}e"
                f"  -> {path.name}{note}")
        if args.verify:
            ok, detail = verify(path)
            line += "  [OK]" if ok else f"  [MISMATCH: {detail}]"
            if not ok:
                failures.append(name)
        print(line)

    print(f"\n  total {total_nodes} nodes / {total_edges} edges")
    if failures:
        print(f"\nFAIL - inconsistent export(s): {failures}")
        return 1
    print("\nPASS - all graphs exported")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
