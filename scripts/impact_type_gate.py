"""EXPERIMENTAL entity-type gate for strong impact. Not wired to production.

Phase G2.3.1, Phase C. Nothing in the production path imports this
module, and nothing here mutates traversal eligibility. It exists to
answer one question offline: if strong-impact eligibility also
required both endpoints to be the *kind* of thing a change propagates
through, what would be gained and what would be lost?

The question comes from five measured rows in the human-reviewed gold
set. Each is a grammatically correct, asserted ``DEPENDS_ON`` that the
current policy admits and a reviewer judged unfit for technical impact
— for example "Credits decisions depend on: contract terms, measured
impact, prior credits, and Finance/CS approvals."

A gate is only interesting if it rejects those while keeping real
technical dependencies. The one clearly valid case in the pilot,
``pre-upgrade jobs (Process) -AFFECTS-> Helm (Service)``, is the
explicit counter-test: a variant that rejects it has failed, however
many false positives it removes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

# Types a change can propagate through: running things with code,
# configuration or deployed state.
TECHNICAL_COMPONENT_TYPES = frozenset({
    "Service", "Component", "System", "Pipeline", "Platform",
})

# Types that may legitimately take part in a technical dependency but
# cannot anchor one on their own. A pipeline depending on a dataset is
# real; a duration depending on a size is not a propagation path.
SUPPORTING_TECHNICAL_TYPES = frozenset({"Process", "Data"})

# Types that never make a technical dependency, whatever the other end.
NON_TECHNICAL_TYPES = frozenset({
    "Person", "Team", "Customer", "Organization", "Role", "Record",
    "Product", "Feature", "Incident",
})

# Absent or unresolved: must fail closed.
UNKNOWN_TYPES = frozenset({"", "Unknown", "unknown", None})


class GateVariant(str, Enum):
    CURRENT = "current"
    """Today's policy: predicate allowlist plus evidence checks, no
    type condition at all."""

    STRICT_ALLOWLIST = "strict_allowlist"
    """Both endpoints must be a technical component type. This is the
    hypothesis as written in the G2.3.1 guide."""

    COMPONENT_ANCHORED = "component_anchored"
    """At least one endpoint is a technical component, and the other is
    a component or a supporting technical type (Process, Data).
    Admits 'pipeline depends on dataset' and 'job affects service'
    while still rejecting 'duration depends on size'."""


@dataclass
class GateDecision:
    variant: str
    passes: bool
    reason: str
    subject_type: str | None
    object_type: str | None

    def to_dict(self) -> dict:
        return {
            "variant": self.variant, "passes": self.passes,
            "reason": self.reason,
            "subject_type": self.subject_type,
            "object_type": self.object_type,
        }


def _normalise(value) -> str | None:
    if value in UNKNOWN_TYPES:
        return None
    return str(value).strip()


def _classify(entity_type: str | None) -> str:
    if entity_type is None:
        return "unknown"
    if entity_type in TECHNICAL_COMPONENT_TYPES:
        return "component"
    if entity_type in SUPPORTING_TECHNICAL_TYPES:
        return "supporting"
    if entity_type in NON_TECHNICAL_TYPES:
        return "non_technical"
    return "unrecognised"


def evaluate_gate(variant: str, subject_type, object_type) -> GateDecision:
    """Would this pair of entity types be allowed to carry impact?

    Independent of evidence: a caller composes this with the existing
    checks rather than replacing them.
    """
    subject = _normalise(subject_type)
    obj = _normalise(object_type)

    if variant == GateVariant.CURRENT.value:
        return GateDecision(
            variant, True,
            "current policy applies no type condition", subject, obj)

    # Every type-aware variant fails closed on a missing or
    # unresolved type. An unknown endpoint is not evidence of a safe
    # one, and a gate that waved them through would be no gate at all.
    if subject is None or obj is None:
        missing = [name for name, value in
                   (("subject", subject), ("object", obj)) if value is None]
        return GateDecision(
            variant, False,
            f"fail closed: {' and '.join(missing)} type is missing or "
            "Unknown", subject, obj)

    subject_kind, object_kind = _classify(subject), _classify(obj)

    if "unrecognised" in (subject_kind, object_kind):
        return GateDecision(
            variant, False,
            f"fail closed: type not in any declared set "
            f"({subject}/{obj})", subject, obj)

    if variant == GateVariant.STRICT_ALLOWLIST.value:
        if subject_kind == object_kind == "component":
            return GateDecision(
                variant, True,
                f"both endpoints are technical components "
                f"({subject}, {obj})", subject, obj)
        offenders = [
            f"{name}={value} ({kind})"
            for name, value, kind in
            (("subject", subject, subject_kind), ("object", obj, object_kind))
            if kind != "component"]
        return GateDecision(
            variant, False,
            "requires both endpoints to be technical components; "
            + ", ".join(offenders) + " is not", subject, obj)

    if variant == GateVariant.COMPONENT_ANCHORED.value:
        kinds = {subject_kind, object_kind}
        if "non_technical" in kinds:
            offenders = [
                f"{name}={value}"
                for name, value, kind in
                (("subject", subject, subject_kind),
                 ("object", obj, object_kind))
                if kind == "non_technical"]
            return GateDecision(
                variant, False,
                "a non-technical endpoint can never carry a technical "
                "dependency: " + ", ".join(offenders), subject, obj)
        if "component" not in kinds:
            return GateDecision(
                variant, False,
                f"no technical component to anchor the dependency "
                f"({subject}/{obj} are both supporting types)",
                subject, obj)
        return GateDecision(
            variant, True,
            f"anchored by a technical component ({subject}/{obj})",
            subject, obj)

    raise ValueError(f"unknown gate variant {variant!r}")


def compose(current_eligible: bool, decision: GateDecision) -> bool:
    """Final eligibility: the gate narrows, it never widens.

    A row the current checks already refuse stays refused, so the gate
    can only ever remove admissions.
    """
    return bool(current_eligible) and decision.passes


ALL_VARIANTS = [v.value for v in GateVariant]
