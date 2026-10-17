"""The experimental entity-type gate.

Phase G2.3.1, Phase C. Two obligations are tested in equal measure:
the gate must reject the false positives the gold set identified, and
it must preserve the valid technical dependency. A gate that passes
only the first has not passed.

    python -m pytest tests/unit/test_impact_type_gate.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from impact_type_gate import (  # noqa: E402
    ALL_VARIANTS,
    GateVariant,
    compose,
    evaluate_gate,
)

STRICT = GateVariant.STRICT_ALLOWLIST.value
ANCHORED = GateVariant.COMPONENT_ANCHORED.value
CURRENT = GateVariant.CURRENT.value

# The five rows the human-reviewed gold set marks source-supported but
# not technically eligible, with the entity types they carry.
GAP_ROWS = [
    ("Credits decisions", "contract terms", None, None),
    ("Restore time", "data size", "Data", "Data"),
    ("Restore time", "backup type", "Data", "Data"),
    ("rollback", "restore", "Process", "Process"),
    ("security questionnaire", "audit log delivery details",
     "Record", "Data"),
]


# -- False positives must be rejected ----------------------------------


@pytest.mark.parametrize("subject,obj,s_type,o_type", GAP_ROWS)
@pytest.mark.parametrize("variant", [STRICT, ANCHORED])
def test_gap_rows_are_rejected_by_every_type_variant(
        subject, obj, s_type, o_type, variant):
    decision = evaluate_gate(variant, s_type, o_type)
    assert not decision.passes, (
        f"{variant} admitted {subject} -> {obj} ({s_type}/{o_type}): "
        f"{decision.reason}")
    assert decision.reason


def test_current_policy_admits_all_gap_rows():
    """The baseline this experiment exists to improve on."""
    for subject, obj, s_type, o_type in GAP_ROWS:
        assert evaluate_gate(CURRENT, s_type, o_type).passes


# -- The valid dependency must be preserved ----------------------------


def test_the_counter_test_survives_the_anchored_variant():
    """pre-upgrade jobs (Process) -AFFECTS-> Helm (Service).

    Reviewer-confirmed as a technical causal sequence and the only
    clearly valid technical dependency in the quote-first arm.
    """
    decision = evaluate_gate(ANCHORED, "Process", "Service")
    assert decision.passes, decision.reason


def test_the_strict_allowlist_rejects_the_counter_test():
    """Documents why the guide's hypothesis as written is not adopted:
    it removes the one case that should survive."""
    decision = evaluate_gate(STRICT, "Process", "Service")
    assert not decision.passes
    assert "Process" in decision.reason


@pytest.mark.parametrize("s_type,o_type", [
    ("Service", "Service"),
    ("Component", "Service"),
    ("System", "Platform"),
    ("Pipeline", "Component"),
])
def test_component_to_component_dependencies_survive_both_variants(
        s_type, o_type):
    for variant in (STRICT, ANCHORED):
        assert evaluate_gate(variant, s_type, o_type).passes


@pytest.mark.parametrize("s_type,o_type", [
    ("Pipeline", "Data"),
    ("Data", "Service"),
    ("Process", "Service"),
    ("Service", "Process"),
])
def test_supporting_types_survive_when_anchored_by_a_component(
        s_type, o_type):
    assert evaluate_gate(ANCHORED, s_type, o_type).passes
    assert not evaluate_gate(STRICT, s_type, o_type).passes


# -- Fail closed --------------------------------------------------------


@pytest.mark.parametrize("s_type,o_type", [
    (None, "Service"), ("Service", None), (None, None),
    ("Unknown", "Service"), ("Service", "Unknown"), ("", "Service"),
])
@pytest.mark.parametrize("variant", [STRICT, ANCHORED])
def test_missing_or_unknown_types_fail_closed(s_type, o_type, variant):
    decision = evaluate_gate(variant, s_type, o_type)
    assert not decision.passes
    assert "fail closed" in decision.reason


def test_an_unrecognised_type_fails_closed():
    for variant in (STRICT, ANCHORED):
        decision = evaluate_gate(variant, "Wibble", "Service")
        assert not decision.passes
        assert "fail closed" in decision.reason


# -- Non-technical endpoints --------------------------------------------


@pytest.mark.parametrize("s_type,o_type", [
    ("Person", "Service"), ("Team", "Service"), ("Customer", "Platform"),
    ("Role", "System"), ("Record", "Data"), ("Organization", "Service"),
])
def test_non_technical_endpoints_are_rejected(s_type, o_type):
    for variant in (STRICT, ANCHORED):
        assert not evaluate_gate(variant, s_type, o_type).passes


# -- Composition --------------------------------------------------------


def test_the_gate_only_narrows_never_widens():
    """A row the existing checks refuse can never be admitted by the
    gate, whatever the types say."""
    passing = evaluate_gate(ANCHORED, "Service", "Service")
    assert passing.passes
    assert compose(False, passing) is False
    assert compose(True, passing) is True


def test_composition_requires_both_current_and_gate():
    failing = evaluate_gate(STRICT, "Process", "Service")
    assert compose(True, failing) is False


# -- Isolation from production ------------------------------------------


def test_no_production_module_imports_the_gate():
    """Phase C is offline. If the gate ever reaches the live path it
    must be a deliberate, reviewed change, not an accident."""
    for name in ("investigation.py", "retrieval.py", "api.py",
                 "relationship_evidence.py", "relationship_validator.py",
                 "content_retrieval.py", "evidence.py"):
        source = (PROJECT_ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "impact_type_gate" not in source, (
            f"{name} imports the experimental gate")


def test_every_variant_is_covered_by_these_tests():
    assert set(ALL_VARIANTS) == {CURRENT, STRICT, ANCHORED}


def test_an_unknown_variant_is_an_error():
    with pytest.raises(ValueError):
        evaluate_gate("no_such_variant", "Service", "Service")
