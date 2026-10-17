# Phase G2.3.1 — Phase B: gold alignment

**Date:** 2026-10-16 · **Commit at start:** `54063f8`
**Gold version:** `gold-v2` (31 rows) · **Supersedes:** `gold-v1` (17 rows, preserved)
**Scope:** Phase B only. Phase C (type gate), Phase D (seven documents) and Phase E (demo) were not started.

---

## 1. Headline

The gold set now covers the five evaluated documents from both extractor
arms plus source-derived candidates, so precision and recall can be
computed at all. Measuring it immediately changed the picture:

| | before alignment (`gold-v1`) | after alignment (`gold-v2`) |
|---|---|---|
| Rows | 17 | **31** |
| False admissions to strong impact | 1 | **6** |
| Distinct causes identified | 1 | **3** |

The jump from 1 to 6 is not a regression. It is what alignment was for:
the v1 set simply did not contain the cases that expose the gap.

**The single clearest finding:** four independent rows are
linguistically correct `DEPENDS_ON` statements that must not drive
impact analysis, and the current policy admits all four. In G2.3 this
was one anecdote ("Credits decisions depend on contract terms"). It is
now a measured class.

**No row has been human-reviewed.** Every metric here is provisional.

---

## 2. What was done

### A — inventory (§2)

Commit `54063f8`. Protected graphs read, not written, and matched the
counts the guide records exactly: `CompanyBrainSmokeTest` 9 nodes / 12
edges, `CompanyBrainBenchmark` 573 / 1752. Verified again after all
work; unchanged.

The five evaluated documents were taken from
`reports/phase-g2-dependency-pilot.json`, never inferred from graph
ordering:

| Source | Document |
|---|---|
| confluence | `dsid_9c8cb10d65324c03a8ededbd98c1b058` — Go-Live Protocols |
| confluence | `dsid_dd0fe40a2c71489793d566e46e95bb93` — SOP: audit log export |
| fireflies | `dsid_9ed01291d81947f49500df5fb28ab724` — Private upgrades deep dive |
| github | `dsid_707ad933d7fd447197439ed606abfb26` — typed errors + reconnect API |
| github | `dsid_302783937bc849ecb7ef7323233d1efe` — variance-aware autoscaler |

No command that overwrites a frozen artifact was re-run. `gold-v1`
remains byte-identical at `reports/phase-g2-gold-set.jsonl`; v2 is a new
file.

### B1 — candidate universe

A gap was found and worked around honestly: **`compare_extractors.py`
did not persist per-row candidates.** The graphs did, so the universe
was recovered by read-back — which the guide prefers anyway, since SDK
write counters are not evidence.

| Source | Unit | Count |
|---|---|---|
| quote-first | occurrence | 66 recovered |
| SDK default | merged edge | 28 |
| source-derived | sentence | 16 |

**Two quote-first occurrences are unrecoverable.** The arm reported 68
occurrences but wrote 66 edges; the two whose quotes failed the
exactness check produced no edge and are therefore absent. Stated in the
artifact rather than papered over.

Per-document coverage is in
`reports/phase-g2-3-candidate-universe.json`. The three units are never
pooled into one denominator.

### B2 — schema

`gold-v2` adds what the guide requires be kept apart:

- **`technical_impact_eligible`** — could this relation support
  technical change propagation? Distinct from `source_support`, which
  only asks whether the sentence states it.
- **`modality`** gains `desired` and `completed`.
- **`review_status`** — `needs_human_review` / `human_confirmed` /
  `human_corrected` / `needs_second_review`.
- **`origin`** — which population the row came from, so precision and
  recall are computed over the right denominators.
- **`audit_history`** — migrated v1 rows carry their original labels,
  reviewer and rationale. Nothing was silently rewritten.

### B3 — human review: **not done, and not claimed**

The guide requires a person to review all 17 existing rows. **I am not
a person and did not review them.** All 31 rows carry
`review_status: needs_human_review` and `human_reviewed: false`, and a
test fails if any row claims otherwise.

What was produced instead is a review package that makes the job small:

- `reports/phase-g2-3-human-review-queue.md` — every row with ±260
  characters of real source context, the span marked 《like this》, the
  proposed labels, the rationale, and the validator's verdict shown
  separately as comparison only.
- `reports/phase-g2-3-human-review-queue.csv` — editable, with columns
  for status, corrections and notes.

Ordered by consequence: the 8 rows where the validator and the proposed
label disagree come first. Reviewing just those 8 would settle every
number in §4.

### B4 — independence

`build_gold_set.py` and `build_gold_set_v2.py` do not import
`relationship_validator`, and two tests enforce it. Validator output is
stored beside the labels in the evaluation artifact, never inside the
gold file.

---

## 3. Coverage and exclusions (B5)

| | Count |
|---|---|
| Rows in `gold-v2` | 31 |
| — migrated from v1 | 17 |
| — quote-first occurrences | 4 |
| — SDK-default edges | 2 |
| — source-derived sentences | 8 |
| Human-confirmed | **0** |
| Awaiting human review | **31** |
| Documents covered | 5 of 5 evaluated |

**This is a sampled-candidate evaluation, not exhaustive annotation.**
Sampling method, stated plainly:

- **Exhaustive** over the decision-relevant stratum: all 4 quote-first
  occurrences carrying a dependency predicate (`DEPENDS_ON`, `AFFECTS`,
  `PART_OF_SYSTEM`) were labelled. These are the only quote-first rows
  that could reach strong impact.
- **Purposive** for SDK-default: 2 of the 4 non-generic edges, chosen to
  cover its two characteristic failures — unverifiable arrow notation,
  and a fact that contradicts its own triple.
- **Purposive** for source-derived: 8 of 16, covering every distinct
  linguistic shape among the uncaptured sentences.
- **Not labelled:** 62 quote-first `RELATED_TO`/`MEMBER_OF`/`INVOLVES`
  occurrences and 26 SDK-default edges of the same kinds. These cannot
  reach strong impact under any policy under discussion, so labelling
  them would not change a conclusion.

**No full-recall claim is made.** The recall population here is one row.

---

## 4. Metrics (B6)

Denominators are stated. Where a denominator is in single figures, the
cases are listed instead of a rate.

### Strong-impact eligibility, all 31 rows

| | Count |
|---|---|
| True positive | 0 |
| True negative | 23 |
| **False positive (false admission)** | **6** |
| False negative | 2 |
| Gold-eligible total | 2 |

By arm — note the differing units:

| Arm | Unit | TP | TN | FP | FN |
|---|---|---|---|---|---|
| quote-first | occurrence | 0 | 1 | 2 | 1 |
| SDK default | merged edge | 0 | 2 | 0 | 0 |

The SDK default arm's clean column is not a quality signal: it has no
quotes, so every row fails closed for absent evidence.

### The six false admissions, by cause

**(a) Linguistically correct, not technically eligible — 4 rows.** All
asserted `DEPENDS_ON` between endpoints a change cannot propagate
through:

| Triple | Origin |
|---|---|
| Credits decisions → contract terms | v1 |
| Restore time → data size | quote-first |
| Restore time → backup type | quote-first |
| security questionnaire → audit log delivery details | source-derived |

*"Restore time depends on backup type and data size"* is a flawless
sentence-level `DEPENDS_ON`. Both endpoints are measurements. This is
**Phase C's target population**, now with four instances rather than one.

**(b) Non-entity endpoints — 1 row.** *"It depends on where you are."*
The validator binds "It" and "where you are" as endpoints and finds
`depends on` between them. It has no notion of whether a string could be
an entity. Deferred to Phase C: "is this a valid endpoint" is an
entity-type question.

**(c) Scoped conditional — 1 row.** *"Some steps are 'non-reversible'
and then rollback requires restore"* carries no `if`, so the modality
pattern misses the scoping. A documented limitation of lexical
modality detection, not fixed.

### The two false negatives

Both are recall costs in the safe direction:

- *"the events are emitted by the Private control-plane components"* —
  passive voice; direction read from cue position.
- *"pre-upgrade jobs time out and then Helm rolls back"* — a stated
  causal sequence the labeller accepted as `AFFECTS`; the validator
  finds no cue for `AFFECTS` in "time out and then … rolls back".

### Recall on source-derived technical dependencies

**Population: 1. Recovered: 0.**

Of 16 source sentences containing dependency cues, exactly one was
judged a genuine technical dependency that an extractor could have
produced: *"we store references and rely on your KMS/HSM for actual
material."* It is not recovered, because the subject is the pronoun
"we", never resolved to a named entity.

**That is the real recall lesson, and it is not about quotes.** The
quote-first design is not what loses this relationship — pronoun
subjects are.

### Source sentences correctly skipped

**7 of 8 labelled source-derived rows are *not* technical
dependencies**: negated ("rollback doesn't require un-migrating"),
pronoun-only ("It depends on where you are"), conditional, operational
routing, process requirements, or a reviewer's request.

A cue-based "missed relationships" count would have reported 14 misses.
Adjudication reduces that to one. **Cue density is not recall.**

### Other dimensions

| | |
|---|---|
| Quote exactness | 31 / 31 valid (every gold span is verbatim by construction) |
| Endpoint binding, both named | 19 / 31 |
| Gold-unsupported, validator agrees | 14 / 16 |
| Gold-supported, validator agrees | 5 / 12 |
| Direction accuracy among judgeable | 6 / 15 |
| Identity ambiguity: gold vs validator | 7 vs 8 |
| Unresolved labels (`ambiguous` / `not_enough_context`) | 8 |
| Any dimension `unclear` | 17 |

Two of these deserve comment rather than being left as bare ratios.

**Gold-supported, validator agrees: 5 of 12.** The validator misses
over half the relations a reader judges the source to state. Four of
the seven misses are the passive-voice and causal-sequence shapes
already described; the rest are predicates whose cue lists do not cover
the phrasing used. This is the clearest quantification so far of how
much lexical matching gives up.

**Direction accuracy: 6 of 15.** Direction is only judged when a cue
sits between the endpoints, so most rows return `unclear` and count as
disagreement whenever the labeller could read a direction. This number
measures coverage more than correctness, and should not be read as
"the validator gets direction wrong 60% of the time".

---

## 5. One defect fixed during Phase B

Cause (b) above was a two-line fix of the same class already accepted in
G2.3, so it was made rather than deferred: **request language**.

*"Please add a guard for non-resumable streams or require explicit
caller opt-in"* was graded an asserted dependency. A reviewer asking for
something to be built is not a report that it exists. Modality now
covers `please …`, `we should`, `recommend`, `suggest`,
`consider …ing`, `TODO`, `needs to be added`, with a test asserting
plain assertions are untouched.

False admissions fell from 7 to 6.

**Gold labels were not revised to match.** Editing a gold set to agree
with the system under test destroys its purpose.

---

## 6. Gate B

| Requirement | Status |
|---|---|
| Candidate coverage and exclusions documented | ✅ §3, with sampling method stated |
| Existing 17 rows have explicit review status | ✅ all `needs_human_review` |
| Labelling independent of the validator | ✅ enforced by two tests |
| Metrics reproduce from saved artifacts | ✅ commands in §8 |

**Gate B is met on everything except human review, which is blocked on a
person.** The review package exists; reviewing the 8 flagged rows would
convert every number above from provisional to real.

---

## 7. Tests

| Suite | Before G2.3.1 | After |
|---|---|---|
| Unit | 483 | **497 passed** |
| Integration (`--require-graph`) | 205 | **205 passed** |

`test_gold_set.py` grew from 20 to 29 tests, adding v2 coverage: verbatim
spans, modality and review-status vocabularies, declared origins, the
separation of `technical_impact_eligible` from `source_support`,
preservation of v1 labels in `audit_history`, presence of all three
populations, and the independence guard on the v2 builder.

No test was skipped, weakened or removed. No container restart. No
production policy change.

---

## 8. Artifacts and reproduction

| File | Contents |
|---|---|
| `reports/phase-g2-3-candidate-universe.json` | 110 candidates, three populations |
| `reports/phase-g2-3-gold-set-v2.jsonl` | 31 labelled rows with audit history |
| `reports/phase-g2-3-aligned-evaluation.json` | Metrics and all disagreements |
| `reports/phase-g2-3-human-review-queue.md` | Review package with source context |
| `reports/phase-g2-3-human-review-queue.csv` | Editable review sheet |
| `reports/phase-g2-gold-set.jsonl` | `gold-v1`, unchanged |

```
python scripts/build_candidate_universe.py --write
python scripts/build_gold_set_v2.py
python scripts/evaluate_gold_v2.py --write
python scripts/make_review_queue.py --write
```

---

## 9. What Phase C should test

Phase B hands Phase C a concrete target rather than a hypothesis:

1. **Four measured instances** of asserted `DEPENDS_ON` between
   non-system endpoints, all currently admitted. Types involved:
   `Data → Data`, `Record → Data`, and two untyped v1 rows.
2. **One non-entity endpoint case** ("It", "where you are") that a type
   gate should also catch, since missing or implausible types must fail
   closed.
3. **A false-negative risk to watch:** the one true technical dependency
   in the recall population is `System → System` (`Redwood Private` →
   `KMS/HSM`). A gate that rejects `Data` endpoints must not also reject
   legitimate data dependencies — the guide warns about exactly this,
   and `pre-upgrade jobs (Process) → Helm (Service)`, labelled
   technically eligible, would be rejected by a naive allowlist that
   excludes `Process`.

That last point matters: the hypothesised allowlist in the guide
(`Service`, `Component`, `System`, `Pipeline`, `Platform`) would reject
`pre-upgrade jobs → Helm`, which the gold set marks as a genuine
technical dependency. **The candidate policy as written would introduce
a false negative in the only clearly valid quote-first case.** Phase C
must measure that, not assume the allowlist is right.
