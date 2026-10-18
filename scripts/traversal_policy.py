"""Named traversal policies. Production is the default and is unchanged.

Impact traversal is governed by three separate questions, and until now
each was answered by a module-level constant:

1. Which predicates may a walk *follow*?      ``TRAVERSABLE_REL_TYPES``
2. Which predicates may carry an impact claim? ``DEPENDENCY_PREDICATES``
3. What entity types may anchor one?           nothing -- no gate at all

A policy bundles those three answers under a name, so an offline
evaluation can ask "what would variant C return?" through the real
retrieval code instead of a parallel reimplementation, without any
production default moving.

``PRODUCTION`` reproduces today's constants exactly. Every existing
call site that passes no policy gets it, so behaviour is unchanged by
construction -- ``test_production_policy_matches_the_legacy_constants``
pins that against the constants themselves.

Why a registry and not a ``rel_types`` argument
-----------------------------------------------
A caller-supplied list of relationship types would be a general
mechanism for traversing anything, which is exactly what the evidence
layer exists to prevent. A policy is a closed set of named, reviewed
combinations: ``get_policy`` refuses an unknown name, and the only
non-production entry is marked ``production=False`` so callers and
tests can assert on it.

The evaluation policy
---------------------
``EVAL_CALLS_VARIANT_C`` is variant C from
``docs/calls-traversal-policy-evaluation.md``: add ``CALLS``, and
require both of a ``CALLS`` edge's endpoints to be technical component
types.

The gate attaches to the ``CALLS`` admission, not to every edge. That
is what the evaluation measured -- the gate was the safeguard that made
admitting ``CALLS`` safe, and it is what rejects the one false edge the
corpus contains (``auditors (Role) -CALLS-> artifact origins (Data)``).
The predicates already in production keep today's behaviour exactly,
which also means this policy cannot reject a path that production
would have accepted.

**This policy is not authorized for production.** It is selected
explicitly, by name, by offline evaluation code and tests. Nothing in
``api.py`` can reach it: the request model has no policy field.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evidence import DEPENDENCY_PREDICATES  # noqa: E402
from impact_type_gate import GateVariant, evaluate_gate  # noqa: E402

# Predicates a policy may name. A policy cannot invent a predicate the
# extractor never writes.
KNOWN_PREDICATES = frozenset({
    "AFFECTS", "CALLS", "DEPENDS_ON", "INVOLVES", "MEMBER_OF", "OWNS",
    "PART_OF_SYSTEM", "PROCURED_VIA", "RELATED_TO",
})


class PolicyError(RuntimeError):
    """An unknown policy, or one that does not describe a safe traversal."""


@dataclass(frozen=True)
class TraversalPolicy:
    """One named answer to all three traversal questions."""

    name: str
    traversable: frozenset[str]
    impact_predicates: frozenset[str]
    production: bool = False
    #: Predicate -> GateVariant. A predicate absent from this mapping
    #: is subject to no type gate, which is today's behaviour.
    type_gates: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        unknown = sorted((self.traversable | self.impact_predicates)
                         - KNOWN_PREDICATES)
        if unknown:
            raise PolicyError(
                f"policy {self.name!r} names unknown predicate(s): {unknown}")
        # A predicate that can carry an impact claim but cannot be
        # walked is incoherent, and the reverse hides a silent downgrade.
        orphan = sorted(self.impact_predicates - self.traversable)
        if orphan:
            raise PolicyError(
                f"policy {self.name!r} marks {orphan} impact-eligible "
                "without making it traversable")
        for predicate, variant in self.type_gates.items():
            if predicate not in self.impact_predicates:
                raise PolicyError(
                    f"policy {self.name!r} gates {predicate!r}, which it "
                    "does not admit for impact")
            if variant not in {v.value for v in GateVariant}:
                raise PolicyError(
                    f"policy {self.name!r} names unknown gate {variant!r}")

    def gate_for(self, predicate: str) -> str:
        """The type gate this policy applies to ``predicate``."""
        return self.type_gates.get(
            (predicate or "").strip(), GateVariant.CURRENT.value)

    def check_types(self, predicate: str, subject_type, object_type):
        """Compose this policy's type gate for one edge.

        Returns the ``GateDecision``. ``current`` -- no gate -- always
        passes, so an ungated predicate behaves exactly as before.
        """
        return evaluate_gate(
            self.gate_for(predicate), subject_type, object_type)


#: Today's production policy, built from the production constants so it
#: cannot drift from them.
PRODUCTION = TraversalPolicy(
    name="production",
    traversable=frozenset(DEPENDENCY_PREDICATES),
    impact_predicates=frozenset(DEPENDENCY_PREDICATES),
    production=True,
    type_gates={},
)

#: OFFLINE ONLY. Variant C: CALLS, gated on technical component types.
EVAL_CALLS_VARIANT_C = TraversalPolicy(
    name="eval_calls_variant_c",
    traversable=frozenset(DEPENDENCY_PREDICATES | {"CALLS"}),
    impact_predicates=frozenset(DEPENDENCY_PREDICATES | {"CALLS"}),
    production=False,
    type_gates={"CALLS": GateVariant.STRICT_ALLOWLIST.value},
)

_REGISTRY: dict[str, TraversalPolicy] = {
    p.name: p for p in (PRODUCTION, EVAL_CALLS_VARIANT_C)
}


def get_policy(policy) -> TraversalPolicy:
    """Resolve a policy by name or instance. Unknown names are refused.

    ``None`` resolves to ``PRODUCTION`` so that every call site which
    passes nothing keeps today's behaviour.
    """
    if policy is None:
        return PRODUCTION
    if isinstance(policy, TraversalPolicy):
        # Only registered policies are usable: an ad-hoc instance would
        # be the general mechanism this design exists to avoid.
        if _REGISTRY.get(policy.name) is not policy:
            raise PolicyError(
                f"policy {policy.name!r} is not in the registry; "
                f"register it or use one of {sorted(_REGISTRY)}")
        return policy
    try:
        return _REGISTRY[policy]
    except (KeyError, TypeError) as exc:
        raise PolicyError(
            f"unknown traversal policy {policy!r}; "
            f"available: {sorted(_REGISTRY)}") from exc


def production_policies() -> list[str]:
    return sorted(n for n, p in _REGISTRY.items() if p.production)


def offline_policies() -> list[str]:
    return sorted(n for n, p in _REGISTRY.items() if not p.production)
