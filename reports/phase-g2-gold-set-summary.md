# Phase G2.3 — Gold set summary (`gold-v1`)

**Frozen:** 2026-10-16, before any rule tuning
**Rows:** 17 · **Documents:** 5 · **File:** `reports/phase-g2-gold-set.jsonl`
**Labelling rubric:** [`docs/phase-g2-gold-set-guidelines.md`](../docs/phase-g2-gold-set-guidelines.md)

## Provenance of the labels

**These labels are AI-adjudicated and have not been confirmed by a
human reviewer.** Every row carries `human_reviewed: false` and
`reviewer: "AI-adjudicated — PENDING HUMAN CONFIRMATION"`;
`second_reviewer_label` and `disagreement` are `null` throughout,
reserved for a human pass.

The labels are independent of the validator — candidates were selected
by surface pattern, labels were made by reading the source sentence,
and `relationship_validator` was neither imported nor consulted. They
are not independent of the system's author. **Disagreement between gold
and validator is therefore stronger evidence than agreement.**

## Construction

Candidates came from `scripts/extract_gold_candidates.py`, which scans
the twelve selected dependency-rich documents for sentences matching
eleven category patterns. Nothing in that step assigns a label.

`scripts/build_gold_set.py` holds the adjudications and refuses to
write unless **every span is found verbatim and exactly once** in its
source document. That check caught four wrong document ids and two
misquoted spans during construction; all 17 surviving rows are
byte-verified against the corpus with recorded character offsets.

## Composition

Deliberately negative-heavy. A gold set made of cases the validator
already handles measures nothing.

| Label | Distribution |
|---|---|
| `relationship_present` | yes 7 · unclear 4 · no 6 |
| `endpoint_identity_correct` | yes 6 · no 5 · ambiguous 5 · unclear 1 |
| `predicate_supported` | yes 6 · no 10 · unclear 1 |
| `direction_correct` | yes 6 · unclear 10 · no 1 |
| `modality` | asserted 9 · conditional 2 · negated 2 · planned 2 · hypothetical 1 · unclear 1 |
| `source_support` | unsupported 10 · ambiguous 3 · not_enough_context 2 · supported 2 |
| `strong_impact_eligible` | **no 16 · yes 1** |

Predicates: `DEPENDS_ON` 8, `CALLS` 2, `OWNS` 2, `AFFECTS` 2,
`PART_OF_SYSTEM` 2, `PROCURED_VIA` 1.
Sources: confluence 9, fireflies 8.

### Categories covered

| Category | Rows |
|---|---|
| negation | 2 |
| slash-joined names mistaken for paths | 2 |
| passive voice (correct and reversed readings of one span) | 2 |
| procurement as intent, and procurement mislabelled as dependency | 2 |
| stated dependency between non-system endpoints | 1 |
| conditional requirement | 1 |
| hypothetical requirement | 1 |
| conditional process routing | 1 |
| imperative with no grammatical subject | 1 |
| arrow notation inside prose | 1 |
| ownership of an activity | 1 |
| cross-type ambiguity (`Redwood Inference`) | 1 |
| generic co-occurrence | 1 |

Only **one** row is `strong_impact_eligible: yes`. That imbalance is a
property of the corpus, not a sampling choice: these documents are
support runbooks, escalation protocols and sales transcripts, and they
rarely assert runtime dependencies between system components.

## What the set found

Scored in `reports/phase-g2-gold-evaluation.json`. Two disagreements
out of 17, each pointing at a different kind of gap.

**A false positive the gold set caught, now fixed.**
*"Northpeak Analytics wants to purchase Redwood Inference through AWS
Marketplace"* was labelled `modality: planned` — an intention, not a
completed procurement. The validator graded it `supported`, because its
modality list covered *may/might/planned* but not volition verbs. The
same phrasing with an impact predicate and unambiguous entities reached
`strong_impact_eligible: True`, which was verified directly:

```
"Checkout Service wants to depend on Payments API for settlement."
  predicate_support : supported
  STRONG IMPACT     : True      ← before the fix
```

Fixed by extending the modality pattern to volition and intent
(`wants to`, `aims to`, `expected to`, `next steps`, `pending`, …),
with tests asserting that a completed past-tense purchase still grades
as asserted. Uncertain-modality recall went from 1 to 3 of the 3 rows
that reach the modality stage.

**A false positive still open — and it is a policy question.**
*"Credits decisions depend on: contract terms, measured impact, prior
credits, and Finance/CS approvals."* is a correct, asserted
`DEPENDS_ON`, so the validator admits it to strong impact. The gold
label says `no`: neither endpoint is a system component, and a change
cannot propagate through "contract terms".

Guidelines clause 6 states this requirement; the code has no
counterpart, because deciding it needs entity *type*, not just the
sentence. Not fixed here — §3 forbids changing impact policy during
evaluation, and a type gate needs its own evaluation. Recorded as the
principal recommendation.

**A false negative — a known recall cost, not a safety failure.**
*"the events are emitted by the Private control-plane components"* is
passive voice: the components are the actor though they appear second.
The validator reads direction from cue position and returns
`not_supported`. It refuses a relationship the labeller accepted, which
is the safe direction to be wrong in.

**A trap the set documents but which is not yet measured.** Two rows
cover `Hosted/Dedicated/Private` — slash-joined product tiers that the
Phase G2.2 path-fragment rule treats as file paths. The rule exists to
stop `private-installer/cmd/indexer` becoming a subject, and it does.
Whether it also over-rejects legitimate slash-joined names could not be
settled by these two rows, because both are independently unsupported
on predicate grounds. Flagged for the next gold version.

## Limits

- **17 rows.** Percentages would overstate it; the evaluation reports
  counts and lists every disagreement individually.
- **One eligible row.** Precision on the positive class rests on a
  single example. No recall claim is defensible.
- **Five documents**, confluence and fireflies only. No github or gmail
  rows, so code-review and email phrasing are unrepresented.
- **No human confirmation, no second reviewer, no disagreement rate.**
- Labels were frozen before the modality fix and were **not** revised
  afterwards.
