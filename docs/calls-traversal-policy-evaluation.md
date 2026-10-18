# Should `CALLS` be traversable for impact? — offline evaluation

**Date:** 2026-10-17 · **Status: OFFLINE. Production allowlist unchanged.**
**Allowlist today:** `{DEPENDS_ON, PART_OF_SYSTEM, AFFECTS}` — `CALLS` absent, verified after the run.
**`component_anchored`:** still disabled, imported by no production module.
**Nothing committed.**

---

## 1. Recommendation

**Adopt variant C — add `CALLS` *and* require both endpoints to be technical
component types. Do not adopt `CALLS` on its own.**

On the frozen set, C admits both genuine component calls and nothing else.
B admits the same two plus one false edge. A admits neither.

But this does **not** unblock a real-corpus multi-hop path, and that is the
more important finding. See §6.

---

## 2. The whole `CALLS` universe is six edges

Every `CALLS` edge any run has ever produced, read back from the graphs with
its persisted quote. This is not a sample — it is the population.

| # | Edge | Types | Quote | Interaction asserted? | Kind | Direction |
|---|---|---|---|---|---|---|
| c1 | release pipeline → origin-mapper | Pipeline/Service | *"new step in release pipeline to call origin-mapper"* | **yes** | build-time | correct |
| c2 | indexer → origin-mapper | Service/Service | *"indexer changed to call origin-mapper and persist origins into index JSON"* | **yes** | runtime | correct |
| a1 | auditors → artifact origins | Role/Data | *"auditors to query artifact origins during upgrades/rollbacks"* | yes, but by humans | administrative | correct |
| a2 | Support → escalation matrix | Team/Record | *"Page per escalation matrix (SRE vs Platform vs Runtime)"* | no | administrative | unsupported |
| a3 | Support → P-level | Team/Record | *"Support assigns \*\*P-level\*\* in Jira."* | no — verb is *assigns* | administrative | correct |
| a4 | Engineering/SRE → Sev-level | Team/Record | *"Engineering/SRE assigns \*\*Sev-level\*\* when an incident is declared"* | no | administrative | correct |

**Two of six are genuine component calls.** That ratio is the policy question.

The targets matter as much as the verbs: `artifact origins`, `escalation
matrix`, `P-level` and `Sev-level` are not downstream components. A change to
"P-level" is not a thing that can happen.

### `RELATED_TO` candidates for the second hop

| # | Edge | Quote | Asserts a dependency? |
|---|---|---|---|
| r1 | origin-mapper → buildkite | *"initial service with buildkite and jenkins adapters"* | **no** — a commit-message fragment saying an adapter exists |
| r2 | origin-mapper → job metadata APIs | *"minimal privileges for origin-mapper to query job metadata APIs"* | **no** — a security-review checklist item about privilege scoping |

Neither was inferred from co-occurrence; both were read in context and
rejected on what the sentence actually says.

---

## 3. The frozen evaluation set

`reports/calls-policy-evaluation.json` — 12 cases, labels recorded before any
variant was run, separately from system output.

| Category | Cases | Provenance |
|---|---|---|
| Genuine runtime call | c2 | corpus graph |
| Genuine build-time call | c1 | corpus graph |
| Administrative / tooling | a1–a4 | corpus graph |
| Generic `RELATED_TO` | r1 | corpus graph |
| Operational permission | r2 | corpus graph |
| Hypothetical (future tense) | h1 | corpus graph |
| Misleading entity mention | m1 | **synthetic fixture** |
| Negated call | x1 | **synthetic probe** |
| Optional / hypothetical call | x2 | **synthetic probe** |

**Provenance is tracked per case and the counts are separable.** The real
corpus contains no negated `CALLS` and no optional `CALLS`, so x1 and x2 are
explicitly synthetic validator probes rather than corpus findings. m1 comes
from the labelled synthetic fixture. Nine of twelve cases are corpus-derived.

---

## 4. Variant comparison

| | **A** current | **B** add CALLS | **C** CALLS + type gate |
|---|---|---|---|
| Valid dependencies admitted | 0 / 2 | 2 / 2 | **2 / 2** |
| **False edges admitted** | 0 | **1** | **0** |
| Valid dependencies rejected | 2 | 0 | 0 |
| Negated / hypothetical admitted | 0 | 0 | 0 |
| Direction errors | 0 | 0 | 0 |
| Corpus-derived false admissions | 0 | 1 | 0 |

**Precision / recall trade-off, in counts rather than rates** (the positive
class is two):

- **A** — perfect precision, zero recall. Both real calls are rejected purely
  for carrying a predicate outside the allowlist, not for any evidential
  weakness.
- **B** — full recall, one false admission: `auditors -CALLS-> artifact
  origins`. The validator accepts it because the verb genuinely is *query*
  and both names appear; nothing in the evidence layer knows that auditors
  are people.
- **C** — full recall, no false admissions. The type gate rejects a1 on
  `Role`/`Data` endpoints.

### Why `CALLS` is less dangerous than six-versus-two suggests

Three of the four administrative edges (a2, a3, a4) are already rejected by
the **existing** validator, before any type gate: the quotes say *assigns* and
*page per*, not *call*. Only a1 survives to need the gate.

### Every negative control, and what stopped it

| Case | Stopped by |
|---|---|
| r1, r2 generic `RELATED_TO` | predicate not in allowlist |
| h1 hypothetical future | validator: `not_supported` |
| m1 misleading mention | validator: `not_supported` (endpoint binding failed) |
| x1 negated call | validator: `negated` |
| x2 optional call | validator: `uncertain` |
| a1 administrative | **type gate only** — the case for C |

Five different mechanisms, each firing for its own reason. No control depends
on another to catch it.

**One honest caveat on m1.** Both its endpoints are `Service`, so the type
gate cannot help; it is rejected because `Checkout API` does not string-match
`checkout-api` in the quote. That is the right outcome reached by a fragile
route — a differently spelled compound modifier would still get through. This
is the same unresolved subject-identification limitation recorded in earlier
phases.

---

## 5. The second hop, investigated

The candidate chain needs `origin-mapper → buildkite/job-metadata`.

**Does the source support a directional technical dependency? Yes — but not
on any edge that exists.**

The asserting sentence is:

> *"Adds origin-mapper microservice (lightweight Go lambda) that merges build
> metadata across internal buildkite/jenkins/job-run APIs and returns a
> normalized origin statement for an artifact digest."*

That states origin-mapper reads from those APIs: directional, technical, and
present-tense. **Zero edges are bound to it** — verified by searching all 20
extracted edges for that quote.

What exists instead is r1, bound to a commit-message fragment, and r2, bound
to a privilege checklist item. Neither sentence asserts the dependency.

**So the narrowest evidence-based correction is not a predicate change.** The
extractor's predicate classification is not simply wrong — the edge is bound
to the wrong sentence. Changing `RELATED_TO` to `DEPENDS_ON` on r1 would
attach a real dependency claim to evidence that does not support it, which is
the precise failure this project exists to prevent.

**The edge stays unverified. `RELATED_TO` was not promoted.**

---

## 6. Is a real-corpus multi-hop path supported?

**No. It remains blocked — under all three variants.**

| Variant | Hop 1 | Hop 2 | Multi-hop |
|---|---|---|---|
| A current | ✗ not in allowlist | ✗ | **No** |
| B add CALLS | ✓ admitted | ✗ | **No** |
| C CALLS + gate | ✓ admitted | ✗ | **No** |

Hop 1 — `release pipeline -CALLS-> origin-mapper`, evidence *"new step in
release pipeline to call origin-mapper"* — is admitted by B and C.

Hop 2 has no admissible candidate. Both available edges carry `RELATED_TO`
and, more fundamentally, are bound to sentences that do not assert the
relationship.

**The blocker has moved, and that is the real result of this evaluation.** It
is no longer the predicate allowlist. It is that the second hop's edge is
bound to the wrong sentence. Adopting C would be correct on its own merits
and would still not produce a multi-hop path today.

---

## 7. Acceptance criteria

| Criterion | Result |
|---|---|
| Unit and integration tests pass | **559 unit · 227 integration** (1 pre-existing conditional skip) |
| No negative-control regression | **37/37** in `test_edge_diagnostics.py` + `test_trust_contract.py` |
| No unsupported edge made traversable | Nothing changed in production; `CALLS` still absent from `TRAVERSABLE_REL_TYPES` |
| Production policy unchanged | Verified after the run: `['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']` |
| Best policy identified with trade-off | §1 and §4 |
| Multi-hop status stated | §6 — **blocked** |

Protected graphs unchanged: `CompanyBrainSmokeTest` 9/12, `CompanyBrainBenchmark`
573/1752. `gold-v1` hash `2b8716d5…` unchanged. No container action, no
ingestion, nothing committed.

---

## 8. Recommended sequence

1. **Fix the hop-2 binding, not the predicate.** The extractor should emit an
   edge from the *"merges build metadata across…"* sentence. That is an
   extraction-recall item of the same class as the Phase 3 prompt fix, and it
   is the only thing standing between this corpus and a genuine multi-hop
   result.
2. **Then adopt C**, behind a flag defaulting off, recording per path which
   edges the gate removed. Adopting it before (1) buys correctness but no new
   capability.
3. **Do not adopt B.** It admits an administrative edge, and the gap it
   leaves is exactly the kind this project keeps finding.

### Limits of this evaluation

- Two positives and twelve cases. Counts, not rates.
- Labels are AI-adjudicated against source text, **not human confirmed**.
- Three of twelve cases are synthetic, flagged per case and counted separately.
- `CALLS` is build-time as often as runtime here (c1 is a CI pipeline step).
  Whether build-time calls belong in a *runtime* impact radar is a product
  question this evaluation does not answer.

---

## 9. Artifacts

| File | Contents |
|---|---|
| `scripts/evaluate_calls_policy.py` | The frozen set and the three variants |
| `reports/calls-policy-evaluation.json` | Per-case results, direction scoring, hop evidence |
| `reports/phase3-extraction-eval-set.json` | The labelled dependency set this builds on |

```
python scripts/evaluate_calls_policy.py --write
python -m pytest tests/unit -q
python -m pytest tests/integration --require-graph -q
```
