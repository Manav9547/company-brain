"""Day 1 check 2 of 4: is the local FalkorDB reachable and usable?

Connects with the installed ``falkordb`` client, writes and reads a node
in a throwaway graph, then deletes only that graph. Touches nothing else.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402

# Deliberately not the ingestion graph: this script deletes what it makes.
PROBE_GRAPH = "CompanyBrainSmokeTest__connectivity_probe"


def main() -> int:
    print("=" * 62)
    print("Company Brain - Day 1 check 2/4: FalkorDB connectivity")
    print("=" * 62)

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"\n  FAIL - {exc}")
        return 1

    try:
        from falkordb import FalkorDB
    except ImportError as exc:
        print(f"\n  FAIL - falkordb client not installed: {exc}")
        return 1

    endpoint = f"{config.falkordb_host}:{config.falkordb_port}"
    print(f"\nEndpoint       {endpoint}")
    print(f"Probe graph    {PROBE_GRAPH}")

    try:
        client = FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        pong = client.connection.ping()
        print(f"\nPING           {pong}")

        graph = client.select_graph(PROBE_GRAPH)
        graph.query(
            "CREATE (:SmokeProbe {name:$name, note:$note})",
            {
                "name": "day1",
                "note": "synthetic connectivity probe; deleted by this script",
            },
        )
        result = graph.query("MATCH (n:SmokeProbe) RETURN n.name, count(n)")
        print(f"Write + read   {result.result_set}")

        server_graphs = client.list_graphs()
        print(f"Graphs on host {len(server_graphs)}")
    except Exception as exc:  # noqa: BLE001 - the reason is the whole point
        print(f"\n  FAIL - {type(exc).__name__}: {exc}")
        print(f"  Is the container up?  docker compose ps")
        return 1

    # Clean up only what this script created.
    try:
        client.select_graph(PROBE_GRAPH).delete()
        print(f"Cleanup        dropped {PROBE_GRAPH}")
    except Exception as exc:  # noqa: BLE001
        print(f"Cleanup        WARNING - could not drop probe graph: {exc}")

    print("\nResult")
    print("  PASS - FalkorDB is reachable and accepts reads and writes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
