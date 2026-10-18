# Multi-hop traversal: policy isolation for variant C

**Date:** 2026-10-18 · **Status: OFFLINE. Production allowlist unchanged.**
**Graph used:** `CompanyBrainChainDemoV5` only. Nothing committed.

---

## 1. Where `CALLS` is rejected — four gates, not one

Tracing `POST /investigations` → `InvestigationRequest` → `InvestigationService.investigate`
→ `_impact` → `GraphRetriever.impact_paths`:

| # | Location | Check | Effect on `CALLS` |
|---|---|---|---|
| 0 | `api.py` `InvestigationRequest` | no `rel_types`/`policy` field exists | a caller cannot request it at all |
| 1 | `retrieval.validate_rel_types` | `r not in ALL_REL_TYPES` | **hard reject** — `CALLS` is absent from `ALL_REL_TYPES` |
| 2 | `retrieval.impact_paths` | `set(allowed) - DEPENDENCY_PREDICATES` | rejects it again even if gate 1 passed |
| 3 | `evidence.supports_impact` | `rel not in DEPENDENCY_PREDICATES` | edge not impact-eligible → whole path ineligible |

So removing any single gate would not have produced a two-hop path. Beyond
those four, three further restrictions apply to any path that does get
through, and all are preserved here:

- **Grounding** — `supports_impact` refuses an endpoint with no span.
- **Direction** — `impact_paths` classifies path shape; two edges pointing
  *into* a shared middle node are siblings, not a chain.
- **Polarity** — `investigation._attach_edge_diagnostics` downgrades a path
  containing a `negated` or `uncertain` edge to `insufficient_evidence`.

`ALL_REL_TYPES` is also incomplete as documented ("every semantic type present
in the graph"): it omits `CALLS` and `PROCURED_VIA`, both of which the
extractor writes. I did not change it — widening it would alter the one-hop
context view in production.

## 2. The isolation mechanism

New module `scripts/traversal_policy.py`. A `TraversalPolicy` bundles the
three answers that were previously module-level constants: which predicates
may be **walked**, which may **carry an impact claim**, and which **entity-type
gate** applies per predicate.

```
PRODUCTION            traversable = impact = DEPENDENCY_PREDICATES, no gate
EVAL_CALLS_VARIANT_C  + CALLS, gated on STRICT_ALLOWLIST (both endpoints technical)
```

`PRODUCTION` is **built from `DEPENDENCY_PREDICATES`**, so it cannot drift from
the production constants, and `get_policy(None)` returns it — every existing
call site that passes nothing is unchanged by construction.

Three properties make this isolation rather than a backdoor:

- **`validate_rel_types` is extended, not bypassed.** It gained a `universe`
  parameter that defaults to `ALL_REL_TYPES`. The policy *supplies* the set the
  function enforces; it never skips the check. `validate_rel_types(["CALLS"])`
  still raises.
- **The registry is closed.** `get_policy` refuses an unknown name *and* an
  unregistered `TraversalPolicy` instance, so no caller can construct a policy
  admitting arbitrary types. `__post_init__` additionally rejects unknown
  predicates, impact-without-traversal, and gating a predicate the policy does
  not admit.
- **No HTTP caller can reach it.** No request model has a `policy` or
  `rel_types` field. A request carrying `"policy": "eval_calls_variant_c"` is
  silently dropped by Pydantic before the service is called — verified.

### One design decision worth challenging

**The type gate applies to `CALLS` only, not to every edge.** Variant C as
written is "add `CALLS` *and* require both endpoints to be technical component
types" — the gate is the safeguard that makes admitting `CALLS` safe, and it is
what rejects the corpus's one false edge, `auditors (Role) -CALLS-> artifact
origins (Data)`.

Applying the strict gate to *every* edge would reject hop 2 of the target path,
because `internal buildkite/jenkins/job-run APIs` is typed `Data`, not a
component. It would also let an evaluation policy reject paths production
accepts, which would make it useless for measuring what adding `CALLS` costs.
`test_the_gate_applies_to_calls_only` pins this.

## 3. Files changed

| File | Change |
|---|---|
| `scripts/traversal_policy.py` | **new** — policy dataclass, registry, `get_policy` |
| `scripts/evidence.py` | `supports_impact(claim, policy=None)`; composes the type gate |
| `scripts/retrieval.py` | `validate_rel_types(rel_types, universe=None)`; `impact_paths(..., policy=None)` |
| `scripts/investigation.py` | `investigate(..., policy=None)` → `_impact` → `impact_paths` |
| `tests/unit/test_traversal_policy.py` | **new** — 30 tests |
| `tests/integration/test_calls_policy_traversal.py` | **new** — 17 graph-backed tests |

`scripts/api.py` was **not** changed.

This builds on the entity-resolution fix from earlier today
(`docs/origin-mapper-entity-resolution.md`); without the merged
`origin-mapper__service` node the two edges would still not meet.

## 4. Results

**Production allowlist — before and after, identical:**

```
TRAVERSABLE_REL_TYPES  ['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']
DEPENDENCY_PREDICATES  ['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']
'CALLS' in ALL_REL_TYPES   False
offline policies       ['eval_calls_variant_c']
```

**Production behaviour on the demo graph:** `release pipeline` returns one-hop
paths only; the target path is absent; `rel_types=["CALLS"]` raises
`RetrievalError`.

**Offline variant C, through `InvestigationService`:**

```
release pipeline ──CALLS──> origin-mapper ──DEPENDS_ON──> internal buildkite/jenkins/job-run APIs
```

- `hops=2`, `claim_status=source_backed`, `supports_impact_claim=True`
- `path_evidence_status=all_hops_endpoint_bound`, `all_predicates_verified=True`
- hop 1 — `ev_e453093f9b874b39` · *"new step in release pipeline to call origin-mapper"* · chunk `085769ea…`
- hop 2 — `ev_881bc63ba194b329` · *"origin-mapper microservice (lightweight Go lambda) that merges build metadata across internal buildkite/jenkins/job-run APIs"* · chunk `085769ea…`
- both quotes verified verbatim in their cited chunks; both `predicate_polarity=supported`

Variant C returned 7 paths for this entity. **Three two-hop results were
correctly refused** (`supports_impact_claim=False`): each is two `CALLS` edges
pointing *into* `origin-mapper`, which makes the endpoints siblings rather than
a chain. The direction check, not the policy, is what caught them.

**Tests:** 880 passed, 1 skipped, with and without `--require-graph`
(833 before + 47 new). The one skip is the long-standing conditional. The
targeted files: `test_traversal_policy.py` 30 passed,
`test_calls_policy_traversal.py` 17 passed.

Protected state re-verified after the run: `CompanyBrainSmokeTest` 9/12,
`CompanyBrainBenchmark` 573/1752, both frozen gold hashes unchanged.

## 5. Does the API return the two-hop path?

**No, and it should not.** `POST /investigations` has no way to select a
policy, so it runs production, which refuses `CALLS`. The two-hop path is
reachable only by offline code passing `policy="eval_calls_variant_c"`
explicitly.

**This is not production multi-hop support.** Enabling `CALLS` in production
requires separate authorization and its own validation. What exists now is the
means to evaluate variant C through the real retrieval and investigation code
instead of a parallel reimplementation — which is what the previous offline
evaluation recommended investigating, and no more.

## 6. Remaining evidence-quality limitations

**The permission-only edge is not rejected, and a type gate cannot fix it.**
Task requirement "reject administrative, permission-only …" is **not met**, and
I did not force it.

`origin-mapper -DEPENDS_ON-> job metadata APIs` rests on *"minimal privileges
for origin-mapper to query job metadata APIs"* — a security-review checklist
item that scopes a permission. The CALLS policy evaluation labelled it
`operational_permission`. The validator grades it `supported` because the cue
"query" sits between two bound endpoints.

Two facts decide what can be done about it:

1. It is **already an impact claim in production today**, as a one-hop path.
   Variant C did not introduce it, and blocking it is not part of adding `CALLS`.
2. The permission edge and the genuine dependency have **identical type
   signatures** — both `Service → Data`. No entity-type gate can separate them.

> ```
> origin-mapper (Service) -DEPENDS_ON-> job metadata APIs (Data)              ← permission scope
> origin-mapper (Service) -DEPENDS_ON-> internal …/job-run APIs (Data)        ← genuine data flow
> ```

**Required design change:** the distinction is linguistic, not structural. The
validator would need to classify a *permission scope* ("minimal privileges for
X to query Y", "grant X access to Y") separately from an asserted data flow —
a modality/intent class alongside the existing negation and hypothetical
handling, not a predicate or type rule. That is a change to relationship
validation and is out of scope here. `test_the_permission_only_edge_is_a_known_unfixed_gap`
pins the current behaviour so it cannot change silently.

Also unchanged from before:

- Both hops are `extracted_not_verified` — entity binding is machine-validated
  against one sentence, not human-reviewed.
- Both hops' quotes come from the **same chunk and document**, so the chain
  rests on a single release note, not independent corroboration.
- `component_anchored` remains disabled and is imported by no production module.
