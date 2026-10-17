# Day 3 addendum — acceptance criteria 8–11

**Date:** 2026-10-15, after the Day 3 review.
Companion to [day3-retrieval.md](day3-retrieval.md).

Status when the criteria arrived: **two were not met, two were partial.**
All four are now implemented and tested. Nothing was expanded beyond them
— no new data, no frontend.

| # | On arrival | Now |
| --- | --- | --- |
| 8 | **Partial** — named in the policy doc and one evaluation case; no regression test, and nothing checked cited text against the triple | Done |
| 9 | **Not done** — `Cascade FG` appeared in no test, script or doc | Done |
| 10 | **Partial** — tests mostly used invariants already, but non-determinism was undocumented and nothing stopped count assertions creeping in | Done |
| 11 | **Mostly done** — preserved and tested, but no programmatic report | Done |

Tests: **207 unit + 101 integration, all passing** (was 207 + 83).
New file: `tests/integration/test_known_defects.py`, 18 tests.

---

## #8 — the cited source must support source, predicate and target

### What was missing

The edge was described in `docs/evidence-policy.md` and exercised as an
evaluation behaviour case, but there was **no regression test**, and
nothing verified that the cited text supports the *binding*. The only
protection was indirect: `OWNS` is not a dependency predicate, so the
edge could not reach an impact result. That protects against this edge;
it does not detect a wrong target in general.

### What the source actually says

```text
fact on the edge:
  "The Oncall SRE owns the live monitoring dashboard tracking
   Redwood API performance metrics."

cited chunk, around "Oncall SRE":
  "- Live monitoring dashboard (owner: Oncall SRE):
     - Tenant-specific dashboard showing throughput, p50/p95/p99
       latency, error rate, KV cache hits, token consumption."

same chunk, around "Redwood API" — a different section entirely:
  "- Synthetic journey (happy path) passes end-to-end:
     <customer> -> Redwood API -> response < 1s."
```

Both names are in the chunk. The relationship between them is not. The
fluent sentence on the edge is the model's invention.

### The check

`verify_binding()` in `scripts/evidence.py` requires both entity names in
**one sentence**, not merely one chunk. A chunk-level test would pass
this very defect.

Applied across all 45 dependency-predicate edges in the live graph:

| Verdict | Count |
| --- | --- |
| `supports_binding` | 12 |
| `entities_not_co_located` | 33 |

**A failure is not a disproof**, and the check must not be read as one.
`(Sales)-[PART_OF_SYSTEM]->(Redwood Inference)` fails it but was manually
confirmed correct in Day 2 — the supporting sentence lists the teams
without repeating the company name. So the check raises confidence when
it passes and flags for review when it fails. It never deletes a claim.

### Tests (6)

- the edge is present to test against, else skip with an explicit reason
- `verify_claim()` returns `entities_not_co_located` with **both**
  entities present — the direct assertion that a fact string is not proof
  of the target
- `supports_impact()` is False for it
- it is absent from `/investigations/impact` at 3 hops
- **the verifier accepts a genuinely supported binding**, so it is not
  simply rejecting everything
- a unit-level case proving same-sentence and same-chunk differ

---

## #9 — `Cascade FG` quarantined

### What was missing

`Cascade FG` appeared **nowhere** outside Day 2 report prose — no test,
no code path, no rule.

Worse, inspection showed it is ungrounded *and carries two `RELATES`
edges*. It produced no impact claims, but only because both happen to be
`MEMBER_OF`, which is not a dependency predicate. **Had extraction given
it a `DEPENDS_ON` edge, it would have anchored an impact claim.** The
evidence policy judged a claim's fact and provenance; it never asked
whether the entities themselves were grounded.

### The rule

`supports_impact()` now rejects a claim when either endpoint is
ungrounded, whatever the predicate or evidence level. Every serialised
claim carries `source_grounded` and `target_grounded`.

### Tests (4)

- ungrounded entities are identified and stay flagged
- `Cascade FG`, if present, is ungrounded and excluded from merges by R1
- **a hypothetical `DEPENDS_ON` edge from an ungrounded entity is
  rejected** — the rule, not the luck
- API output marks groundedness of both endpoints

---

## #10 — extraction non-determinism

New document:
[`docs/extraction-non-determinism.md`](../docs/extraction-non-determinism.md).
It records the measured variation (5 vs 6 entities from one document;
321 vs 319 overall; `Tomas`/`Tomás`, `Checkout`/`Checkout project`),
states that re-ingestion without `--reset` is stable, and lists the ten
invariants that hold regardless of what extraction produces.

Enforced, not merely stated:

- `test_graph_invariants_hold_without_asserting_counts` asserts the ten
  invariants with no count equality.
- `test_test_suite_contains_no_brittle_entity_count_assertions` scans the
  integration suite for `assert ... == <2+ digit literal>` and fails if
  one appears outside an HTTP `status_code` check.
- `test_evidence_correctness_is_asserted_not_volume` checks every
  relationship has a name, a semantic type and a fact — properties, not
  totals.

Entity-specific regressions `skip` with an explicit reason when a rebuild
does not produce that entity. That is distinct from the Day 2 problem of
integration tests skipping en masse because the graph was missing, which
`--require-graph` still turns into a hard failure.

---

## #11 — cross-type ambiguity preserved and reported

### A correction, twice over

Day 2 reported `Redwood Inference` as a **Team/Service pair**. The first
Day 3 report corrected that to **three types**, adding Customer.

Both undercounted the problem. `GET /ambiguities` reports **15 ambiguous
names**:

| Name | Types |
| --- | --- |
| `Redwood` | Customer, Project, Service, **Team** |
| `Redwood Inference` | Customer, Service, Team |
| `AWS`, `GCP`, `Marketplace` | Customer, Service |
| `Dedicated`, `Hosted`, `Private`, `billing` | Component, Service |
| `CSM`, `SRE/Engineering On-Call` | Person, Team |
| `Cascade` | Customer, Project |
| `Private Deployments` | Project, Team |
| `Redwood Private` | Project, Service |
| `Tethys` | Customer, Team |

A larger quality issue than previously described: roughly 5% of entity
names are typed inconsistently across documents. None is merged — R3
forbids it and no source evidence selects a type.

### Tests (5)

- cross-type ambiguities preserved, with no same-type duplicates
- the resolver refuses to pick, returning candidates instead
- `ambiguities()` lists exactly the cross-type names, each `unresolved`
  with a reason
- the API surfaces ambiguity and assesses no impact
- R5 non-specific entities are kept and visible, not deleted

---

## Test results

```powershell
python -m pytest tests\unit -q
#   207 passed                                   exit 0

python -m pytest tests\integration --require-graph
#   101 integration tests RAN
#   101 passed                                   exit 0
```

No failures, no skips, no xfails. Evaluation re-run: **6/6 behaviour
cases still pass**; document recall unchanged at 2/8, for the reasons in
§7 of the main report.

`CompanyBrainSmokeTest` re-verified **byte-identical**: 9 nodes, 12 edges,
1 document, 6 entities, 5 triples.

---

## What these criteria changed about the risk picture

Two were real holes, not paperwork:

1. **#9 was a latent correctness bug.** An invented entity could have
   anchored an impact claim; it did not, only because of which predicate
   extraction happened to assign.
2. **#8 had no general detection.** The one known mis-binding was handled
   by a rule that did not generalise. There is now a check that finds the
   same shape of error elsewhere — and it immediately showed that only
   **12 of 45** dependency edges have sentence-level support, a more
   sobering number than anything in the original Day 3 report.

#11 showed the ambiguity problem is 15 names, not one.

**Stopping for review. No Day 4 work has begun.**
