# API integration for the offline traversal policy

**Date:** 2026-10-18 · **Default policy: `production`. Allowlist unchanged.**
**Graph used for verification:** `CompanyBrainChainDemoV5` (read-only). Nothing committed.

---

## 1. How the API builds the service

`POST /investigations` → `InvestigationRequest` → module-level singletons in
`api.py`:

```python
_retriever = None      # GraphRetriever(), lazily
_service   = None      # InvestigationService(retriever()), rebuilt if the retriever changes
```

No dependency-injection machinery — two cached globals. The policy therefore
hooks in at the same level: a `traversal_policy()` function resolving the name
from configuration on each request, passed to
`service().investigate(..., policy=...)` and to `api.impact_paths(..., policy=...)`
in the impact endpoint.

One thing worth knowing, pre-existing and unchanged: `GraphRetriever()` with no
argument defaults to `falkordb_benchmark_graph_name`, **not**
`falkordb_graph_name`. Graph-backed tests inject the retriever rather than
steering it through the environment.

## 2. Configuration

Two settings, because an evaluation policy should take two deliberate acts
rather than one typo:

| Setting | Default | Meaning |
|---|---|---|
| `TRAVERSAL_POLICY` | `production` | Which registered policy the endpoints run |
| `ENABLE_EVAL_POLICIES` | `false` | Opt-in required by any non-production policy |

**To run variant C** (isolated evaluation only):

```bash
TRAVERSAL_POLICY=eval_calls_variant_c
ENABLE_EVAL_POLICIES=true
```

Resolution is in `app_config.resolve_traversal_policy_name`, and it goes
through the existing closed registry — `get_policy` — so a name is usable only
if it is already a reviewed policy.

### Nothing falls back silently

The brief said "default to PRODUCTION when the setting is absent, invalid, or
disabled" and also "do not silently fall back from an explicitly invalid
configuration". Those pull in opposite directions for the *invalid* and
*disabled* cases, so the resolution is:

| Configuration | Result |
|---|---|
| absent | `production` |
| `TRAVERSAL_POLICY=production` | `production` |
| `ENABLE_EVAL_POLICIES=true` alone | `production` — the opt-in selects nothing |
| `TRAVERSAL_POLICY=eval_calls_variant_c`, no opt-in | **`ConfigError`** |
| unknown name, with or without opt-in | **`ConfigError`** |
| `ENABLE_EVAL_POLICIES=maybe` | **`ConfigError`** |

Only *absence* defaults. Anything explicitly set but unusable is an error,
because resolving it to production would leave an operator reading production
results believing they were evaluating variant C — a quiet wrong answer rather
than a loud one.

The error surfaces twice over: `load_config` raises, so a deployment with a bad
setting **fails at startup** (`GraphRetriever()` builds configuration too), and
if it is reached at request time the endpoints return **HTTP 500
`invalid_configuration`** with the message. Not 400 — the client did nothing
wrong and nothing it can change will fix it.

## 3. Files changed

| File | Change |
|---|---|
| `scripts/app_config.py` | `traversal_policy` + `enable_eval_policies` fields; `resolve_traversal_policy_name`; strict `_truthy`; both in `redacted()` |
| `scripts/api.py` | `traversal_policy()` resolver; `_misconfigured` 500 helper; policy passed by both investigation endpoints |
| `.env.example` | documents both settings and the two-step opt-in |
| `tests/integration/test_api_traversal_policy.py` | **new** — 31 HTTP-level tests |
| `tests/unit/test_traversal_policy.py` | one obsolete assertion replaced (see below) |

No change to `retrieval.py`, `evidence.py`, `investigation.py` or
`traversal_policy.py` — those already took a `policy` argument from the
previous step.

**One test was rewritten, not weakened.** `test_the_api_cannot_select_a_policy`
asserted `"traversal_policy" not in api.py`, which was true only while the API
had no policy at all. It is now `test_no_client_can_select_a_policy`, asserting
the property that actually matters — no request model has a `policy` or
`rel_types` field, and Pydantic drops an injected one before it reaches the
service — plus `test_the_api_never_hard_codes_the_evaluation_policy`, which
keeps `eval_calls_variant_c` out of `api.py` entirely.

## 4. Test results

| Suite | Result |
|---|---|
| `tests/integration/test_api_traversal_policy.py --require-graph` | **31 passed** |
| `tests/unit/test_traversal_policy.py` | **31 passed** |
| `tests/unit tests/integration` | **912 passed, 1 skipped** |
| `tests/unit tests/integration --require-graph` | **912 passed, 1 skipped** |

The one skip is the long-standing conditional ("no partially bound path in this
build"). Previous total was 880; +32 new.

The HTTP tests cover each required point: default rejects `CALLS` and returns
one-hop paths only; the evaluation configuration returns the two-hop path; both
quotations and evidence ids are present, distinct, chunk-bound and resolvable
in the response's own `edge_evidence` block; client-supplied `policy` /
`rel_types` are inert in **both** directions; unknown names enable nothing;
direction-invalid paths are returned but never as claims; every quoted passage
was re-checked verbatim against its chunk.

### A correction found by these tests

I first asserted that any path with `supports_impact_claim=True` has all
predicates verified. That is false, and the system is right. The demo graph
contains `release pipeline -AFFECTS-> v2 indexes`, quoted from *"release
pipeline will emit v2 indexes"* — traversable, but "emit" is not an `AFFECTS`
cue, so the validator does not verify the predicate. The path is returned and
labelled `inferred_hypothesis`, with `contains_unverified_edges: true` and a
caveat.

The real guarantee, which the tests now assert in both directions: a path
labelled `source_backed` has every predicate verified and supported, and a path
with an unverified edge is never labelled `source_backed`.

## 5. The actual HTTP response

`POST /investigations` with `TRAVERSAL_POLICY=eval_calls_variant_c`,
`ENABLE_EVAL_POLICIES=true`, against `CompanyBrainChainDemoV5` → **HTTP 200**:

```json
{
  "answer_status": "partial",
  "hops": 2,
  "claim_status": "source_backed",
  "supports_impact_claim": true,
  "all_predicates_verified": true,
  "path_evidence_status": "all_hops_endpoint_bound",
  "entities": [
    "release pipeline (Pipeline) [release_pipeline__pipeline]",
    "origin-mapper (Service) [origin-mapper__service]",
    "internal buildkite/jenkins/job-run APIs (Data) [internal_buildkite/jenkins/job-run_apis__data]"
  ],
  "relationships": [
    {
      "rel_type": "CALLS",
      "evidence_id": "ev_e453093f9b874b39",
      "evidence_passage": "new step in release pipeline to call origin-mapper",
      "evidence_chunk_id": "085769ea-54ef-46c0-9ed1-49a77291dc8e",
      "predicate_polarity": "supported"
    },
    {
      "rel_type": "DEPENDS_ON",
      "evidence_id": "ev_881bc63ba194b329",
      "evidence_passage": "origin-mapper microservice (lightweight Go lambda) that merges build metadata across internal buildkite/jenkins/job-run APIs",
      "evidence_chunk_id": "085769ea-54ef-46c0-9ed1-49a77291dc8e",
      "predicate_polarity": "supported"
    }
  ]
}
```

The same request under the default configuration returns one-hop paths only,
and no `CALLS` edge.

## 6. Unchanged, re-verified after the run

```
TRAVERSABLE_REL_TYPES  ['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']
DEPENDENCY_PREDICATES  ['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']
'CALLS' in ALL_REL_TYPES   False
default server policy      production
```

`CompanyBrainSmokeTest` 9/12 · `CompanyBrainBenchmark` 573/1752 · both frozen
gold hashes unchanged · `CompanyBrainChainDemoV5` 15 entities / 12 relates ·
nothing committed.

## 7. Limitations

**This is not production multi-hop support.** The default policy is
`production`, which refuses `CALLS` at four separate gates. Returning the
two-hop path requires a deployment to be explicitly configured for an offline
evaluation policy against an isolated graph. Enabling `CALLS` in production
needs separate authorization and its own validation, which this work does not
provide and does not shorten.

**The permission-only edge is unchanged — neither fixed nor worsened.**
`origin-mapper -DEPENDS_ON-> job metadata APIs`, from *"minimal privileges for
origin-mapper to query job metadata APIs"*, is still an impact claim. It is
reachable under the **production** policy as a one-hop path, so exposing
variant C over HTTP does not make it newly available: same edge, same claim,
one hop further along. No entity-type gate can reject it, because it and the
genuine dependency are both `Service → Data`. The fix is a validator change —
distinguishing a permission scope from an asserted data flow — and is out of
scope here. `test_the_permission_only_edge_is_unchanged_by_the_api_work`
fails if any of that changes.

Also still true: both hops are `extracted_not_verified` (machine-validated
against one sentence, not human-reviewed), and both quotes come from the same
chunk of the same release note, so the chain rests on a single document rather
than independent corroboration.
