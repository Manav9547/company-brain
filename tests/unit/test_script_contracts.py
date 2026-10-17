"""Static guards on the scripts themselves.

These parse the source rather than run it, so they hold even when no
database is reachable. They protect two conventions that fail silently
when broken: ontology relations are not physical edge types, and
ingestion must stay idempotent.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

# Ontology relations stored in RELATES.rel_type, never as edge types.
ONTOLOGY_RELATIONS = ("DEPENDS_ON", "OWNS", "AFFECTS")
EDGE_PATTERN = re.compile(
    r"[-<]\[\s*\w*\s*:\s*(" + "|".join(ONTOLOGY_RELATIONS) + r")\b"
)


def _code_strings(path: Path) -> list[str]:
    """String literals a script executes, minus its docstrings.

    Cypher lives in string literals, so this is where to look.
    Docstrings and comments are excluded on purpose: they legitimately
    quote the wrong-way-round pattern in order to warn against it.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            body = getattr(node, "body", None)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstrings.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_scripts_do_not_query_ontology_relations_as_edge_types():
    """No executed query may match an ontology relation as an edge type.

    Those edges do not exist, so such a query silently returns nothing
    instead of failing.
    """
    offenders = []
    for path in sorted(SCRIPTS.glob("*.py")):
        for literal in _code_strings(path):
            hit = EDGE_PATTERN.search(literal)
            if hit:
                offenders.append(f"{path.name}: {hit.group(1)}")
    assert not offenders, (
        f"queries match ontology relations as edge types: {offenders}. "
        "Filter on r.rel_type instead."
    )


def test_the_edge_type_guard_actually_detects_a_violation(tmp_path):
    """The guard above must fail on a real offender, not just pass."""
    bad = tmp_path / "bad_script.py"
    bad.write_text(
        '"""MATCH ()-[:DEPENDS_ON]->() in a docstring is fine."""\n'
        'QUERY = "MATCH (a)-[:DEPENDS_ON]->(b) RETURN a"\n',
        encoding="utf-8",
    )
    literals = _code_strings(bad)
    assert any(EDGE_PATTERN.search(s) for s in literals), (
        "guard failed to see the offending query"
    )
    assert not any(
        EDGE_PATTERN.search(s) for s in literals if "docstring" in s
    ), "guard should ignore docstrings"


def test_document_id_is_stable():
    """A fixed id is what keeps a rerun from creating a second Document."""
    source = (SCRIPTS / "ingest_smoke_document.py").read_text(encoding="utf-8")
    assert 'DOCUMENT_ID = "smoke:DEC-SMOKE-001"' in source
    assert "document_id=DOCUMENT_ID" in source


def test_ingest_uses_idempotent_update_not_additive_ingest():
    """Plain ingest() is additive: a rerun adds chunks and duplicate edges.

    update(..., if_missing="ingest") re-syncs instead. Guarding the call
    shape matters because swapping it back reintroduces the duplicates
    silently -- both forms exit zero.
    """
    path = SCRIPTS / "ingest_smoke_document.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))

    called = set()
    update_kwargs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
            if node.func.attr == "update":
                update_kwargs |= {kw.arg for kw in node.keywords if kw.arg}

    assert "update" in called, "ingestion no longer calls update()"
    assert "if_missing" in update_kwargs, "update() lost if_missing"
    assert "document_id" in update_kwargs, "update() lost the stable id"
    assert "ingest" not in called, (
        "ingest() reintroduced; it is additive across runs"
    )


def test_no_script_performs_database_wide_cleanup():
    """delete_all() is scoped to one graph; FLUSHALL and friends are not."""
    banned = ("FLUSHALL", "FLUSHDB", "flushall", "flushdb")
    offenders = []
    for path in sorted(SCRIPTS.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in banned:
            if token in text:
                offenders.append(f"{path.name}: {token}")
    assert not offenders, f"database-wide destructive calls found: {offenders}"
