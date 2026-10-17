"""Entity-resolution quality against the live graph.

Needs an ingested graph. Run with:

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from entity_resolution import (  # noqa: E402
    find_ungrounded,
    load_entities_from_graph,
    propose_merges,
)


def test_no_unresolved_duplicate_entities(live_graph):
    """Two grounded entities sharing a canonical key is a resolution miss.

    Extraction is non-deterministic, so this can legitimately start
    failing after a rebuild. That is the point: it surfaces drift rather
    than hiding it.
    """
    entities = load_entities_from_graph(live_graph)
    groups = propose_merges(entities)
    assert not groups, (
        "entities that should be one: "
        + "; ".join(
            f"{[m.name for m in g.members]} -> {g.canonical_name!r}"
            for g in groups
        )
    )


def test_ungrounded_entities_are_reported_not_hidden(live_graph):
    """Ungrounded entities may exist, but must stay visible.

    This asserts the detector works on real data rather than demanding
    a clean graph -- the LLM will keep inventing the occasional entity,
    and the project's position is that those are quarantined, not merged.
    """
    entities = load_entities_from_graph(live_graph)
    assert entities, "graph holds no entities"
    ungrounded = find_ungrounded(entities)
    grounded = [e for e in entities if e.grounded]
    assert grounded, "no entity in the graph has a span; extraction is broken"
    # Every entity is classified one way or the other, nothing silently dropped.
    assert len(ungrounded) + len(grounded) == len(entities)


def test_grounded_entity_spans_quote_the_source_text(live_graph):
    """A span must actually locate the entity name in its chunk.

    This is what makes groundedness evidence rather than a flag: if the
    offsets did not quote the name, R1 would be meaningless.
    """
    import json

    chunks = {
        row[0]: row[1]
        for row in live_graph.query(
            "MATCH (c:Chunk) RETURN c.id, c.text"
        ).result_set
    }
    entities = load_entities_from_graph(live_graph)
    checked = 0
    for entity in entities:
        spans = entity.spans
        if isinstance(spans, str):
            try:
                spans = json.loads(spans)
            except ValueError:
                continue
        if not isinstance(spans, dict):
            continue
        for chunk_id, offsets in spans.items():
            text = chunks.get(chunk_id)
            if text is None:
                continue
            for offset in offsets or []:
                quoted = text[offset["start"] : offset["end"]]
                assert quoted.casefold() == entity.name.casefold(), (
                    f"span for {entity.name!r} quotes {quoted!r} instead"
                )
                checked += 1
    assert checked > 0, "no spans were verifiable against chunk text"
