"""Day 1 regression: ontology attributes must not shadow SDK properties.

Declaring an Attribute named ``name`` overwrites the entity name the SDK
sets, and ``finalize()`` then deletes every NULL-name entity as a stub --
while ingestion still reports a healthy nodes_created count. These tests
fail if that collision is reintroduced.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _ingest_module():
    return pytest.importorskip("ingest_smoke_document")


def test_reserved_property_set_matches_installed_sdk():
    """The guard's reserved list must match what the SDK actually sets.

    If a future SDK version adds or renames a system-managed property,
    this fails and the guard gets updated deliberately rather than
    silently protecting the wrong names.
    """
    pytest.importorskip("graphrag_sdk")
    mod = _ingest_module()
    source = Path(
        pytest.importorskip(
            "graphrag_sdk.ingestion.extraction_strategies.graph_extraction"
        ).__file__
    ).read_text(encoding="utf-8")

    start = source.index("def _entities_to_nodes")
    block = source[start : start + 1200]
    for reserved in ("name", "type", "description", "source_chunk_ids"):
        assert f'"{reserved}": ent.' in block, (
            f"SDK no longer sets {reserved!r} in _entities_to_nodes; "
            "review RESERVED_ENTITY_PROPERTIES"
        )
    assert "props.update(ent.attributes)" in block, (
        "SDK no longer lets ontology attributes overwrite system properties; "
        "the guard may no longer be needed -- review it deliberately"
    )
    assert {"name", "type", "description", "source_chunk_ids"} <= set(
        mod.RESERVED_ENTITY_PROPERTIES
    )


def test_project_ontology_declares_no_reserved_attribute():
    """The shipped ontology must not shadow an SDK-managed property."""
    pytest.importorskip("graphrag_sdk")
    mod = _ingest_module()
    ontology = mod.build_ontology()
    declared = {
        f"{e.label}.{a.name}"
        for e in ontology.entities
        for a in (e.properties or [])
        if a.name in mod.RESERVED_ENTITY_PROPERTIES
    }
    assert not declared, f"ontology shadows SDK properties: {sorted(declared)}"


def test_guard_rejects_a_reserved_attribute():
    """The guard must actually fire -- not just pass on a clean ontology."""
    pytest.importorskip("graphrag_sdk")
    from graphrag_sdk import Attribute, Entity, Ontology

    mod = _ingest_module()
    bad = Ontology(
        entities=[
            Entity(label="Project", properties=[Attribute(name="name", type="STRING")])
        ]
    )
    with pytest.raises(mod.OntologyCollisionError, match="Project.name"):
        mod.assert_no_reserved_attributes(bad)


@pytest.mark.parametrize(
    "reserved", ["name", "type", "description", "source_chunk_ids", "spans", "id"]
)
def test_guard_covers_every_reserved_name(reserved):
    """Each reserved name individually triggers the guard."""
    pytest.importorskip("graphrag_sdk")
    from graphrag_sdk import Attribute, Entity, Ontology

    mod = _ingest_module()
    bad = Ontology(
        entities=[
            Entity(label="Thing", properties=[Attribute(name=reserved, type="STRING")])
        ]
    )
    with pytest.raises(mod.OntologyCollisionError, match=f"Thing.{reserved}"):
        mod.assert_no_reserved_attributes(bad)


def test_guard_allows_legitimate_attributes():
    """Non-reserved attributes must pass -- the guard is not blanket-deny."""
    pytest.importorskip("graphrag_sdk")
    from graphrag_sdk import Attribute, Entity, Ontology

    mod = _ingest_module()
    fine = Ontology(
        entities=[
            Entity(
                label="Decision",
                properties=[
                    Attribute(name="decision_id", type="STRING"),
                    Attribute(name="status", type="STRING"),
                ],
            )
        ]
    )
    mod.assert_no_reserved_attributes(fine)  # must not raise


def test_build_ontology_runs_the_guard(monkeypatch):
    """build_ontology() is itself guarded, not only the raw helper."""
    pytest.importorskip("graphrag_sdk")
    mod = _ingest_module()
    real = mod.assert_no_reserved_attributes

    def spy(ontology):
        spy.called = True
        return real(ontology)

    spy.called = False
    monkeypatch.setattr(mod, "assert_no_reserved_attributes", spy)
    mod.build_ontology()
    assert spy.called, "build_ontology() does not run the collision guard"
