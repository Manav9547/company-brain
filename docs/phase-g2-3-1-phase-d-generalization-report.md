# Phase G2.3.1 — Phase D: validator repair, type backfill, generalization

**Date:** 2026-10-17 · **Gold:** `gold-v2`, 31 rows, all human-reviewed and resolved
**Status:** All three workstreams complete. **Nothing was enabled in production.**

> **Note on sequence.** This report was first written while FalkorDB
> and the Docker daemon were down, with Workstream 3 recorded as
> blocked. The database was subsequently restored by the project owner
> and **all data survived** — the protected graphs verified at 9/12 and
> 573/1752, and all fourteen experiment graphs were intact. Workstream
> 3 then ran. §5 and §7 are rewritten accordingly; §2–4 are unchanged,
> as they never depended on the database.

---

## 1. Summary

Two of three workstreams completed, and together they change the
recommendation from "adopt eventually" to "adopt, pending one
generalization run".

| | before Phase D | after |
|---|---|---|
| True positives | 0 | **1** |
| False negatives | 2 | **1** |
| `component_anchored` admitted | 0 | **1** |
| `component_anchored` gap rows rejected | 5/5 | 5/5 |
| `strict_allowlist` counter-test | rejected | **still rejected** |

The validator fix produced the project's **first true positive**. With
it in place, the two gate variants are no longer indistinguishable:
`component_anchored` keeps that true positive while removing all six
false admissions; `strict_allowlist` destroys it.

**Workstream 3 ran on the seven remaining documents and found that the
gate changes nothing there** — because current policy admits nothing
there. Across 114 extracted edges, zero are strong-impact eligible
under today's rules, so all three variants compose to zero. The gate
is shown to be *safe* on unseen data (it removes no true positive)
but remains *unproven* (there was no positive to protect). Details in
§5.

---

## 2. Workstream 1 — the validator gap

### Root cause, traced before editing

`pre-upgrade jobs (Process) -AFFECTS-> Helm (Service)`, from
*"pre-upgrade jobs time out and then Helm rolls back"*.

```
has_cue(AFFECTS)      : False
cue_between endpoints : False
subject mention       : True
object mention        : True
verdict  : endpoint_binding_only
reason   : both endpoints appear but no AFFECTS cue is present
```

Both endpoints bind. The failure is entirely in the cue list: every
`AFFECTS` cue is an explicit causal verb — `affects`, `impacts`,
`causes`, `triggers`, `results in`, `leads to`. The sentence states
causation through a **failure-consequence construction** instead, which
operational prose uses constantly and the cue list did not cover.

### The fix, and what it deliberately does not do

The tempting repair — adding `and then` to the `AFFECTS` cues — would
make every temporal sequence a causal claim. *"The meeting ended and
then everyone left"* would become an `AFFECTS` edge. **Sequence is not
causation**, and the task is explicit about not conflating them.

The implemented rule requires three parts in subject-to-object order:

```
<subject> … <failure condition> … <consequence connective> … <object> … <state change>
```

- **failure condition**: `times out`, `fails`, `errors`, `crashes`,
  `stalls`, `exceeds`, `breaches`, `unavailable`, …
- **consequence connective**: `and then`, `and so`, `so that`,
  `which causes/means/triggers/forces`, `therefore`,
  `as a result`, `consequently`, `resulting in`, `forcing`
- **state change**: `rolls back`, `restarts`, `aborts`, `retries`,
  `reverts`, `fails over`, `shuts down`, `degrades`, `stops`, `halts`

A bare connective proves nothing. A failure on one side followed by a
remediation on the other is the pattern that actually means "X broke,
so Y reacted". It applies to `AFFECTS` only — a causal sequence does
not establish a runtime dependency, so `DEPENDS_ON` is untouched.

It remains a heuristic and is documented as one. It can fire on a
coincidental pairing, and it is narrow rather than complete.

### Behaviour

| Sentence | Result |
|---|---|
| **pre-upgrade jobs time out and then Helm rolls back** | **supported, as_stated, eligible** |
| The meeting ended and then everyone left | not supported |
| pre-upgrade jobs complete and then Helm proceeds | not supported (no failure) |
| pre-upgrade jobs time out and then Helm logs it | not supported (no state change) |
| Helm rolls back and then pre-upgrade jobs time out | not supported (reversed) |
| If pre-upgrade jobs time out then Helm rolls back | not eligible (conditional) |
| pre-upgrade jobs time out. Separately Helm rolls back | not eligible |
| pre-upgrade jobs may time out and then Helm rolls back | uncertain (hedged) |
| pre-upgrade jobs do not time out and then Helm rolls back | not eligible (negated) |
| same sentence, predicate `DEPENDS_ON` | not supported |

Thirteen tests cover these, including a check that the explicit causal
verbs still work and that the construction needs both endpoints named.

One honest detail: the conditional case is refused because bare `then`
is not a recognised connective, so the construction never matches and
modality is never consulted. The outcome is correct; the reason is
narrower than it looks.

### Row-level effect on the gold evaluation

| | before | after |
|---|---|---|
| True positive | 0 | **1** |
| False negative | 2 | **1** |
| False positive | 6 | 6 |
| True negative | 23 | 23 |

**One decision changed.** `pre-upgrade jobs -AFFECTS-> Helm` moved from
`false_negative` to `true_positive`. No other row moved: the
construction requires a failure term, a connective and a state change,
and no other row in the set has all three.

The remaining false negative is the passive-voice case
(*"the events are emitted by the Private control-plane components"*),
untouched by this fix and still a known limitation.

---

## 3. Workstream 2 — entity type backfill

17 rows migrated from gold-v1 carried no types, so every gate variant
failed closed on them.

**34 endpoint slots considered · 14 resolved · 20 left unresolved · 10 rows changed.**

### Assigned, with evidence

| Name | Type | Evidence |
|---|---|---|
| Support | Team | *"Support owns keeping the customer looped in"*, *"Support's responsibility is to provide an accurate timeline"* |
| Engineering | Team | *"incident response proceeds through Engineering/SRE"* |
| Private Deployments | Team | *"Page immediately to Private Deployments/Platform on-call"* |
| GCP Marketplace team | Team | The span names it "the GCP Marketplace team" |
| Northpeak Analytics | Customer | *"Northpeak Analytics wants to purchase…"* — the buying organisation |
| AWS Marketplace | Platform | A procurement marketplace; the extractor's own synonym map sends `marketplace → Platform` |
| Private control-plane components | Component | *"events are emitted by the Private control-plane components running in your cluster"* |
| events | Data | *"emitted … and they can be forwarded out to your SIEM"* |
| customer data | Data | Named as a data category |
| Support SLAs | Record | *"This page defines Redwood Inference Support SLAs by customer tier"* |

### Left unresolved — deliberately

**Cross-type ambiguous (5 slots):** `Redwood Inference`, `Redwood`,
`Dedicated`. Phase F recorded three graph nodes for `Redwood
Inference` (Team, Service, Customer). Assigning one would erase the
ambiguity the gold set exists to record.

**Not entities (15 slots):** `Credits decisions`, `contract terms`,
`mitigation`, `config change`, `Broad impact`, `public comms`,
`incident response`, `customer communication`, `log event signing`,
`marketplace subscription`, `entitlement`, `product surface`,
`Enterprise`. These are nominalised activities, checklist headings,
form fields and contractual content. Forcing `Process` onto "Credits
decisions" would imply a technical step where the source describes a
commercial judgement.

Unresolved means `None`, which every gate variant fails closed on. **14
rows still fail closed** after the backfill.

### The weakest part of this workstream

**No assignment was corroborated against the graph**, because FalkorDB
was unreachable. Every type above rests on source text plus the type
vocabularies declared in this repository. They are **AI-assigned and
not human confirmed**, recorded as such in the audit history of each
changed row. This should be re-checked against ingested entity types
when the database is back.

A near-miss worth recording: an earlier probe reported "no graph match"
for all 26 names. That output was **meaningless** — the probe caught
connection errors per graph and continued, so absence of matches meant
absence of a database, not absence of entities. It was caught by
checking rather than trusting the result.

---

## 4. The gate comparison, after both fixes

| | `current` | `strict_allowlist` | `component_anchored` |
|---|---|---|---|
| Admitted overall | 7 | 0 | **1** |
| Gap rows rejected | 0 / 5 | 5 / 5 | **5 / 5** |
| Counter-test — gate decision | pass | **reject** | **pass** |
| Counter-test — composed | true | **false** | **true** |
| True positive | 1 | **0** | **1** |
| False positive | **6** | 0 | **0** |
| False negative | 1 | 2 | 1 |
| True negative | 23 | 29 | 29 |

This is the table Phase C could not produce. There, every variant
showed `composed = false` for the counter-test because the validator
refused it upstream, making `strict_allowlist` and
`component_anchored` look identical. With the validator repaired, the
difference is visible and decisive:

- **`component_anchored` removes all six false admissions and keeps the
  one true positive.**
- **`strict_allowlist` removes the same six and destroys the true
  positive**, because the subject `pre-upgrade jobs` is typed `Process`
  and the allowlist admits only component types.

### The five false positives, and why each is rejected

| Triple | Types | Rejected because |
|---|---|---|
| Credits decisions → contract terms | `None`/`None` | fail closed — both types unresolved |
| Restore time → data size | `Data`/`Data` | no technical component to anchor the dependency |
| Restore time → backup type | `Data`/`Data` | no technical component to anchor the dependency |
| rollback → restore | `Process`/`Process` | no technical component to anchor the dependency |
| security questionnaire → audit log delivery details | `Record`/`Data` | a non-technical endpoint can never carry a technical dependency |

Note the first is rejected by the fail-closed rule, not by a judgement
about its types — the right outcome for a weaker reason than it looks.

### Valid dependency preserved

`pre-upgrade jobs (Process) -AFFECTS-> Helm (Service)` passes
`component_anchored` because `Service` anchors it. This is the case the
guide's hypothesised allowlist would have discarded, predicted at the
end of Phase B and now measured twice — once at gate level in Phase C,
and now end-to-end.

---

## 5. Workstream 3 — generalization to seven unseen documents

Both extractors were run over the seven manifest documents not covered
by Phase C, into fresh graphs (`…Part3`) so no earlier result was
overwritten. The split was asserted in code: 7 remaining, zero overlap
with the 5 completed, union exactly 12.

### The run had to be done twice, and the first attempt is reported too

| | run 1 (concurrency 2) | run 2 (concurrency 1) |
|---|---|---|
| Chunks processed | 86 | 86 |
| **Chunks lost to API rate limiting** | **35 (41%)** | **21 (24%)** |
| Quote-first occurrences | 105 | **127** |
| Quotes exact | 100 / 105 | **118 / 127** |
| SDK-default merged edges | 54 | **66** |

Run 1 was discarded as a comparison: the quote-first arm effectively
saw 51 of 86 chunks while the SDK arm completed all 86, because the
SDK's own retry absorbed the limits. Comparing those would have
favoured the default arm for reasons unrelated to extraction quality.
Run 2 at concurrency 1 is the reported result, and **still lost 21
chunks**. Gemini free-tier quota is a standing constraint here, not
something concurrency alone fixes.

The loss is recorded explicitly as `chunks_failed_at_api` rather than
silently counting as "no relationships found" — the failure mode that
produced a false zero-relationship result back in G2.2.

### Extractor comparison, seven documents

| | quote-first | SDK default |
|---|---|---|
| Rows | 127 occurrences | 66 merged edges |
| **Evidence verbatim in source** | **118 / 127** | **0 / 66** |
| Both endpoints locatable | 56 / 127 | 29 / 66 |
| Predicate supported | 2 | 0 |
| Entity identity ambiguous | 15 | — |
| **Strong-impact eligible** | **0** | **0** |
| Wall clock | 219s | 158s |

`0 / 66` verbatim is the fourth independent reproduction of Phase G's
central finding, now across 30 benchmark documents, 4 pilot documents,
5 dependency documents and these 7.

Quote exactness was **118/127 (93%)** here, against 100% in the G2.2
pilot and 97% in the five-document run. The rate varies by corpus and
run; it is not a fixed property of the extractor.

### Gate behaviour on unseen output

114 edges were read back from the Part3 graph and put through all
three variants. There are no gold labels for these documents, so no
precision or recall is reported — only what each variant decides.

| | `current` | `strict_allowlist` | `component_anchored` |
|---|---|---|---|
| Gate passes | 114 | 9 | **15** |
| **Composed eligible** | **0** | **0** | **0** |
| Gate passes, impact predicates only | 1 | 0 | 0 |

**Composed is zero everywhere because current policy admits nothing.**
The gate cannot remove what was never admitted.

The reason is visible in the predicate distribution:

```
RELATED_TO 83 · MEMBER_OF 18 · OWNS 6 · PROCURED_VIA 3 · CALLS 3 · AFFECTS 1 · DEPENDS_ON 0
```

**One** impact-predicate edge in 114, and it is not a dependency:

> `docs -AFFECTS-> region`  [Record/Unknown]
> *"docs need to clarify what region affects."*

Graded `extracted_not_verified` by the validator, and rejected by both
type variants (fail closed on the `Unknown` object type). A sentence
about documentation needing clarification, not an impact relationship.

### Where the variants actually diverge

Six of 114 edges are decided differently by the two type variants:

| Triple | Types | strict | anchored |
|---|---|---|---|
| Redwood → usage | Platform/Data | ✗ | ✓ |
| API → token usage | Service/Data | ✗ | ✓ |
| GCP → entitlement name | Platform/Data | ✗ | ✓ |
| AWS → 5–15 minutes | Platform/Data | ✗ | ✓ |
| AWS → entitlement delays | Platform/Data | ✗ | ✓ |
| AWS → customer identifier | Platform/Data | ✗ | ✓ |

All six are `RELATED_TO`, which is not an impact predicate. **The
divergence is real but inert**: `component_anchored` is more permissive
at gate level, and every edge it additionally admits is one the
predicate policy already excludes from strong impact.

`AWS -RELATED_TO-> 5–15 minutes` also shows the type system accepting
a duration as `Data`, which is a reminder that type quality is now
load-bearing and the extractor's typing is not reliable.

Eight edges fail closed on missing or `Unknown` types.

### What this does and does not establish

**Establishes:** on 114 edges from seven unseen documents,
`component_anchored` removes nothing that current policy admits. It
introduces no false negatives here.

**Does not establish:** that it protects anything. There were no
admissions to protect. The corpus — support runbooks, escalation
protocols, procurement transcripts — barely asserts runtime
dependencies between typed technical components, which is the same
finding as G2.2 and the five-document run, now on a third sample.

## 6. Tests and environment

| Suite | Result |
|---|---|
| Unit | **559 passed** |
| Integration (`--require-graph`) | **205 passed** |

No test was weakened, skipped or removed. Phase D added 13 unit tests
for the failure-consequence construction (positive case, bare temporal
sequence, missing failure term, missing state change, reversed order,
unrelated events, conditional, hedged, negated, predicate scoping,
explicit causal verbs still working, endpoint requirement).

| Graph | Expected | Verified |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | 9 / 12 / 1 doc / 6 entities / 5 relates ✅ |
| `CompanyBrainBenchmark` | 573 nodes / 1752 edges | 573 / 1752 / 30 docs / 319 entities / 186 relates ✅ |

Frozen artifacts unchanged, by hash:

| File | sha256 (first 24) |
|---|---|
| `reports/phase-g2-gold-set.jsonl` (gold-v1) | `2b8716d54c6b868b99d97565` |
| `reports/phase-g2-dependency-pilot.json` (Phase C) | `2e4dbe7b1516af4cf44e98f4` |

The Phase C artifact needed protecting deliberately: it is both the
frozen five-document result **and** the file that defines which
documents are already evaluated. The harness would have overwritten it.
It now writes to a suffixed path and refuses to replace an existing
report without `--overwrite`.

No container restart, rebuild or recreate was performed by me. The
owner restarted Docker between the two halves of this phase; all data
survived.

### A pre-existing gap, surfaced by the outage

While the database was down, two integration tests *failed* rather
than skipped:

- `test_relationship_grading.py::test_the_smoke_fixture_is_untouched`
- `test_trust_contract.py::test_retrieval_mode_is_optional_on_the_unified_endpoint`

Both query the graph outside the fixture carrying the `--require-graph`
skip guard the other 193 use. Unrelated to Phase D's changes. Left
unchanged: adding a skip during an outage risks masking a real
failure. Both pass now that the database is back. Worth fixing as its
own small change.

## 7. Recommendation

**Keep offline. Reject `strict_allowlist`. Adopt `component_anchored`
as the intended policy, but do not enable it yet — the evidence for it
is directional, not sufficient.**

**Reject `strict_allowlist`** on the gold set evidence: it destroys the
only true positive in the corpus. Its Phase C parity with
`component_anchored` was an artifact of the validator gap and
disappeared once that was repaired.

**`component_anchored` is the better variant on every measure taken.**
On the human-reviewed gold set it removes all six false admissions and
keeps the one true positive. On seven unseen documents it removes
nothing, because nothing was admitted.

**Why not enable it now.** The honest reading of Workstream 3 is that
it did not test the gate. Zero current-policy admissions across 114
edges means zero opportunities for the gate to be wrong. The evidence
for `component_anchored` still rests on **one true positive and five
false positives from four distinct sentences**, all in the
five-document sample.

Enabling it today would be low-risk and low-value: it would change no
user-visible behaviour on any corpus measured so far.

### What would actually settle it

1. **Find or construct a corpus that states runtime dependencies.**
   Three independent samples — 4 pilot documents, 5 dependency-rich
   documents, 7 remaining — have now produced 0, 2 and 0 strong-impact
   eligible relationships. These documents are support runbooks,
   escalation protocols and sales transcripts. The limiting factor is
   no longer extraction or validation; **it is that this corpus mostly
   does not contain the relationships Change Impact Radar is built to
   find.** That deserves a decision before more extraction work.
2. **Human-confirm the 14 backfilled types**, which have no graph
   corroboration.
3. **Fix the extractor's typing**, which labelled "5–15 minutes" as
   `Data`. Under a type gate, a wrong type is a wrong eligibility
   decision.
4. **Then enable behind a flag**, defaulting off, recording the
   composed decision on each path so a reviewer sees what the gate
   removed.

### Limitations

- **The corpus is the binding constraint**, not the gate. See above.
- **Entity-type errors are now load-bearing**; 14 backfilled types are
  uncorroborated and the extractor mistypes durations as data.
- **21 of 86 chunks were lost to API quota** in the reported run, so
  the seven-document extraction is incomplete.
- **The positive class is one row.** No recall figure is meaningful.
- **The consequence construction is lexical** and can fire on a
  coincidental failure/remediation pairing.
- **14 of 31 gold rows still fail closed** on unresolved types.

## 8. Changed files, commands, blockers

### Changed

| File | Change |
|---|---|
| `scripts/relationship_validator.py` | Failure-consequence construction for `AFFECTS` |
| `scripts/backfill_entity_types.py` | **new** — evidence-based type backfill |
| `scripts/evaluate_gate_generalization.py` | **new** — gate variants over unseen extractor output |
| `scripts/compare_extractors.py` | `--remaining` document split with assertion, `--suffix` for isolated graphs, `--concurrency`, and an overwrite guard on the output path |
| `reports/phase-g2-3-gold-set-v2.jsonl` | 10 rows gained types; audit history appended |
| `reports/phase-g2-3-type-backfill.json` | **new** — every type decision with evidence |
| `reports/phase-g2-dependency-pilot-part2.json` | **new** — discarded run 1 (41% chunk loss), kept for the record |
| `reports/phase-g2-dependency-pilot-part3.json` | **new** — reported seven-document run |
| `reports/phase-d-gate-generalization.json` | **new** — 114 edges through all three variants |
| `reports/phase-g2-3-aligned-evaluation.json` | Regenerated |
| `reports/phase-g2-3-type-gate-evaluation.json` | Regenerated |
| `tests/unit/test_relationship_validator.py` | +13 tests |
| `reports/backups/*` | Pre-change copies |

Unchanged and hash-verified: `reports/phase-g2-gold-set.jsonl`,
`reports/phase-g2-dependency-pilot.json`. No production module imports
the gate; a test asserts it.

### Commands

```
python scripts/backfill_entity_types.py --dry-run
python scripts/backfill_entity_types.py --write
python scripts/evaluate_gold_v2.py --write
python scripts/evaluate_type_gate.py --write
python scripts/compare_extractors.py --remaining --suffix Part2 --dry-run
python scripts/compare_extractors.py --remaining --suffix Part2              # discarded
python scripts/compare_extractors.py --remaining --suffix Part3 --concurrency 1
python scripts/evaluate_gate_generalization.py --write
python -m pytest tests/unit -q
python -m pytest tests/integration --require-graph -q
```

### Unresolved blockers

1. **Gemini free-tier quota.** 21 of 86 chunks lost in the reported
   run, 35 of 86 at concurrency 2. Any larger extraction will need
   paid quota, batching across days, or a different provider.
2. **The corpus does not contain the target relationships.** Three
   samples have yielded 0, 2 and 0 strong-impact eligible
   relationships. This is now the principal obstacle to demonstrating
   Change Impact Radar at all, and it is a scoping decision rather
   than an engineering one.
3. **14 backfilled types lack graph corroboration and human review.**
4. **Extractor typing is unreliable** — "5–15 minutes" typed as
   `Data`. Material now that types gate eligibility.
5. **Two integration tests fail rather than skip without a database.**
   Pre-existing; passing now; worth a small separate fix.
