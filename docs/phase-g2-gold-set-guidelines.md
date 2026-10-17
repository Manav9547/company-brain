# Phase G2.3 — Gold set labelling guidelines

**Version:** `gold-v1` (frozen 2026-10-16, before any rule tuning)

## 0. Who labelled this, and what that means

**The labels in `reports/phase-g2-gold-set.jsonl` were produced by AI
adjudication and have NOT been confirmed by a human reviewer.** Every
row carries `reviewer: "AI-adjudicated — PENDING HUMAN CONFIRMATION"`
and `human_reviewed: false`.

This matters for how the results may be used. A gold set is supposed to
be an *independent* reference. These labels are independent of the
validator — they were made by reading the source sentence, and
`relationship_validator` was neither consulted nor used to select the
candidates — but they are not independent of the system's author. Where
the gold label and the validator disagree, that disagreement is real
signal. Where they agree, agreement is weaker evidence than it would be
from a human reviewer, because the same reasoning may have produced
both.

Treat published metrics as **provisional pending human confirmation**.
The intended next step is for a person to review these rows against the
original documents and either confirm them or record disagreements.

## 1. What a labeller is judging

For each row: a sentence taken verbatim from a source document, and a
candidate `(subject, predicate, object)` triple. The question is not
"is this plausible?" but **"does this sentence state this?"**

Read the original chunk, not just the tuple. A sentence can be quoted
exactly and still fail to support the relationship attached to it.

## 2. The labels

### `relationship_present`
`yes` / `no` / `unclear` — does the sentence express a relationship
between the two named entities at all?

`no` covers the most common failure: both names appear, but the
sentence is about something else. "Alpha and Beta were reviewed in the
Q3 audit" names two entities and relates neither to the other.

### `endpoint_identity_correct`
`yes` / `no` / `ambiguous` — are the subject and object the entities the
sentence actually refers to?

- `no` when an endpoint is a **path fragment**: in
  `private-installer/cmd/indexer: indexer changed to call origin-mapper`,
  the caller is `indexer`. `private-installer` is a directory.
- `ambiguous` when a name maps to more than one entity type and the
  sentence does not disambiguate. `Redwood Inference` appears in this
  corpus as a company, a team and a service. If the sentence does not
  settle which, the label is `ambiguous`, never a guess.
- `no` for substring traps: `SRE` is not `SREs`, `Platform` is not
  `PlatformOps`.

### `predicate_supported`
`yes` / `no` / `unclear` — does the sentence state *this* predicate?

The distinction that matters most: **co-occurrence is not predicate
support**. Two entities in one sentence with no stated relation between
them supports nothing.

Keep these apart; they are routinely conflated:

| Predicate | Means | Does NOT mean |
|---|---|---|
| `DEPENDS_ON` | A needs B to function | A and B are both mentioned |
| `CALLS` | A invokes B | A depends on B at runtime |
| `PROCURED_VIA` | A is bought through B | A depends on B |
| `OWNS` | A is accountable for B | A uses B |
| `MEMBER_OF` | A belongs to B | A depends on B |
| `PART_OF_SYSTEM` | A is a component of B | A is related to B |
| `RELATED_TO` | association only | anything specific |

**Procurement is not a runtime dependency.** Buying a service through a
marketplace says nothing about whether it calls that marketplace at
runtime. This is a frequent and consequential error.

### `direction_correct`
`yes` / `no` / `unclear` — is the stated subject the one acting?

Passive voice inverts surface order: in *"the events are emitted by the
control-plane components"*, the components are the actor. If the
grammar does not settle it, use `unclear`. Do not infer direction from
which name appears first.

### `modality`
`asserted` / `negated` / `hypothetical` / `conditional` / `planned` /
`unclear`

Judge the **clause containing the claim**, not the whole sentence. An
unrelated conditional elsewhere does not make the claim conditional.

- `negated` — "does not depend on", "no longer uses"
- `hypothetical` — "may depend on", "could require"
- `conditional` — "if X, then A requires B"
- `planned` — "will move to", "wants to purchase", "next steps include"

`planned` is easy to miss. *"Northpeak wants to purchase Redwood
Inference through AWS Marketplace"* describes an intention, not a
completed procurement.

### `source_support`
`supported` / `unsupported` / `ambiguous` / `not_enough_context`

The overall verdict on whether this sentence establishes the triple.
`not_enough_context` is for when the sentence alone cannot settle it and
surrounding text would be needed — distinct from `unsupported`, which
means the sentence is present and does not support the claim.

**Prefer explicit uncertainty to a forced label.**

### `strong_impact_eligible`
`yes` / `no` — should this relationship be allowed to drive a Change
Impact Radar conclusion?

This is a judgement about consequences, deliberately stricter than the
other fields. Answer `no` unless all hold:

1. predicate is `DEPENDS_ON`, `PART_OF_SYSTEM` or `AFFECTS`
2. `source_support` is `supported`
3. `direction_correct` is `yes`
4. `endpoint_identity_correct` is `yes`
5. `modality` is `asserted`
6. both endpoints are things a change can actually propagate through

Clause 6 has no counterpart in the code, and that is intentional.
*"Credits decisions depend on contract terms"* is a correct
`DEPENDS_ON` with asserted modality, but neither endpoint is a system
component, so it must not appear in an impact path. Rows where the
labeller says `no` and the policy would say `yes` are the most valuable
rows in the set.

## 3. Recording uncertainty and disagreement

- Use `unclear` / `ambiguous` / `not_enough_context` freely. A forced
  label is worse than a recorded doubt.
- `notes` must say *why*, quoting the deciding words where useful.
- `second_reviewer_label` and `disagreement` are reserved for a human
  pass and are currently `null` throughout.

## 4. Separation of concerns

Four things are kept distinct and must never be merged:

| | Source |
|---|---|
| **Model output** | what the extractor returned |
| **Source evidence** | the verbatim span from the document |
| **Validator decision** | what `relationship_validator` concluded |
| **Gold label** | this file's judgement |

The gold set stores no validator output. Comparison happens later, in
the evaluation, so the labels cannot be contaminated by the thing they
are measuring.

## 5. Freezing

`gold-v1` is frozen before any rule tuning. If a validator change is
made because of these labels, the labels are **not** revised to match —
a later version is created and the change is recorded. Editing a gold
set to agree with the system under test destroys its purpose.
