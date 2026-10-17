"""Shared fixtures and the unit/integration split.

Two kinds of test live here:

* **unit** -- `tests/unit/`. No database, no network, no API key. Always
  runnable, always meaningful.
* **integration** -- `tests/integration/`. Needs a reachable FalkorDB
  holding an ingested graph. Marked `integration` automatically.

The failure mode this guards against: integration tests that skip when
the graph is missing, while `pytest -q` prints "all passed". A clean
checkout would report success with none of the schema or idempotency
coverage having run. So:

* a plain run prints a loud banner naming every integration test that
  was skipped, and why;
* `--require-graph` turns those skips into failures, for the command you
  run when you mean to verify the graph.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def pytest_addoption(parser):
    parser.addoption(
        "--require-graph",
        action="store_true",
        default=False,
        help=(
            "Fail integration tests instead of skipping them when the "
            "FalkorDB graph is unreachable or not yet ingested."
        ),
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: needs a reachable FalkorDB with an ingested graph",
    )


def pytest_collection_modifyitems(config, items):
    """Mark everything under tests/integration/ as integration."""
    for item in items:
        if "integration" in Path(str(item.fspath)).parts:
            item.add_marker(pytest.mark.integration)


def _graph_or_reason():
    """Return (graph, None) or (None, reason-it-is-unavailable)."""
    try:
        import falkordb
    except ImportError:
        return None, "falkordb client not installed"

    from app_config import load_config

    config = load_config(require=False)
    try:
        client = falkordb.FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        return None, (
            f"FalkorDB unreachable at {config.falkordb_host}:"
            f"{config.falkordb_port} ({type(exc).__name__}). "
            "Run: docker compose up -d"
        )
    if config.falkordb_graph_name not in graphs:
        return None, (
            f"graph {config.falkordb_graph_name!r} not ingested. "
            "Run: python scripts/ingest_smoke_document.py"
        )
    return client.select_graph(config.falkordb_graph_name), None


@pytest.fixture(scope="session")
def live_graph(request):
    """The ingested smoke graph.

    Skips by default when unavailable; fails under --require-graph.
    """
    graph, reason = _graph_or_reason()
    if graph is not None:
        return graph
    if request.config.getoption("--require-graph"):
        pytest.fail(
            f"--require-graph was given but the graph is unavailable: {reason}",
            pytrace=False,
        )
    pytest.skip(reason)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Make skipped integration tests impossible to miss."""
    skipped = [
        report
        for report in terminalreporter.stats.get("skipped", [])
        if "integration" in Path(str(getattr(report, "fspath", ""))).parts
    ]
    total_integration = sum(
        1
        for reports in terminalreporter.stats.values()
        for report in reports
        if getattr(report, "when", None) == "call"
        and "integration" in Path(str(getattr(report, "fspath", ""))).parts
    )

    if not skipped:
        if total_integration:
            terminalreporter.write_sep(
                "=", f"{total_integration} integration tests RAN", green=True
            )
        return

    terminalreporter.write_sep("=", "INTEGRATION COVERAGE NOT VERIFIED", red=True)
    terminalreporter.write_line(
        f"{len(skipped)} integration test(s) were SKIPPED. Graph schema, "
        "provenance and idempotency were NOT checked."
    )
    reasons = {
        (report.longrepr[2] if isinstance(report.longrepr, tuple) else "unknown")
        for report in skipped
    }
    for reason in sorted(reasons):
        terminalreporter.write_line(f"  reason: {reason}")
    terminalreporter.write_line("")
    terminalreporter.write_line(
        "  To verify the graph:  python -m pytest tests/integration "
        "--require-graph"
    )
    terminalreporter.write_sep("=", red=True)
