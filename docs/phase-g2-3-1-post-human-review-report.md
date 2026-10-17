# Phase G2.3.1 — Applying the human review to gold-v2

**Date:** 2026-10-16 · **Gold:** `gold-v2`, 31 rows
**Reviewer:** project owner (human) · **Applied by:** script, literally

---

## 1. Which CSV was used

The guide named `reports/phase-g2-3-human-review-queue(2).csv`. **That
file does not exist in the repository.** A search found only one review
file, and it is the completed one:

`reports/phase-g2-3-human-review-queue.csv` — generated 17:40, modified
**19:23**, i.e. edited in place after generation. All 31 rows carry a
`review_status` and reviewer notes, so this is the completed review.

Backed up before any change:

| Backup | Of |
|---|---|
| `reports/backups/phase-g2-3-human-review-queue.completed-2026-10-16.csv` | the completed review |
| `reports/backups/phase-g2-3-gold-set-v2.pre-review-2026-10-16.jsonl` | gold-v2 before review |
| `reports/backups/phase-g2-3-aligned-evaluation.pre-review.json` | the pre-review metrics |

`reports/phase-g2-gold-set.jsonl` (gold-v1) is byte-identical before and
after: `sha256 2b8716d5…150db`.

---

## 2. Review status counts

### As submitted

| | Count |
|---|---|
| `human_confirmed` | **31** |
| `human_corrected` | 0 |
| `needs_second_review` | 0 |
| Rows carrying `corrected_labels` | **2** |
| Rows carrying reviewer notes | 31 |

### Conflict detected

**Two rows are marked `human_confirmed` yet carry explicit
`corrected_labels`.** A confirmation says "labels unchanged"; a
correction says "labels changed". Both cannot hold.

| Row | Triple | corrected_labels |
|---|---|---|
| `gold_dd925826738fca46` | rollback → restore | `source_support: supported, modality: asserted` |
| `gold_d035bd20bef08db8` | Redwood Private → KMS/HSM | `source_support: supported; strong_impact_eligible: yes (only if original source context confirms…)` |

Rather than pick one reading, both rows are resolved below and marked
`needs_second_review`.

### After application

| | Count |
|---|---|
| `human_confirmed` | 29 |
| `human_corrected` | 0 |
| `needs_second_review` | **2** |
| Never seen by a human | 0 |

---

## 3. Every label change

### Applied — 1

| Row | Field | From | To |
|---|---|---|---|
| `gold_dd925826738fca46` | `source_support` | `ambiguous` | `supported` |

**Rationale.** The source — *"Some steps are 'non-reversible' and then
rollback requires restore, not just 'undo.'"* — does state the
relationship. Labelling it `ambiguous` double-counted the scoping that
`modality: conditional` already records. The reviewer's correction here
is well founded and `supported` + `conditional` is a coherent pair:
the source states it, conditionally.

This change does not alter eligibility: `strong_impact_eligible` stays
`no` because modality is conditional and `technical_impact_eligible` is
`no`.

### Withheld — 3

Not applied, not silently dropped. Each is recorded in
`audit_history.fields_withheld` and in
`reports/phase-g2-3-review-decisions.json`.

**`gold_dd925826738fca46` · `modality`: reviewer asked `asserted`, retained `conditional`.**

The reviewer's note reads "Rollback is a clean restore statement". The
source does not support reading it as unconditional: *"**Some steps**
are 'non-reversible' **and then** rollback requires restore"*. The
requirement holds for a named subset of steps. The guidelines direct a
labeller to judge the clause containing the claim, and that clause is
scoped.

The guide for this task is explicit — *"Do not change modality to
`asserted` merely to simplify the label"* — so the correction is
flagged, not overwritten. **If you intended `asserted`, say so and I
will apply it**; this is a disagreement about the source, not a
mechanical failure.

**`gold_d035bd20bef08db8` · `source_support` and `strong_impact_eligible`: retained `ambiguous` / `no`.**

This correction was **conditional**. The note says: *"Review the
original surrounding context; if it explicitly confirms the dependency
and endpoint identities, correct source support to supported and
strong-impact eligibility to yes."*

I checked the surrounding transcript. The condition is **not met**:

> [07:26] Priya Raman: What about secrets? We don't want secrets copied around.
> [07:30] **Irene Choi: We don't copy raw secret values if we can avoid it; we store references and rely on your KMS/HSM for actual material. But for on-prem, it depends—if you're using Kubernetes secrets, we need to be explicit about what's included.**

Two things block it:

1. **Endpoint identity is not confirmed.** "We" is Irene Choi speaking
   for the vendor and its backup tooling — the same "we" that two turns
   earlier says *"we back up config and the installer state"* about
   *"your Private deployment"*. It is never bound to the entity
   `Redwood Private`. The subject of the row is the customer-side
   product; the subject of the sentence is the vendor.
2. **The dependency is immediately qualified.** The next clause reads
   *"But for on-prem, it depends—if you're using Kubernetes secrets…"*,
   which makes the KMS/HSM reliance conditional on deployment shape.

So by the reviewer's own rule, nothing changes. This also matches the
task instruction: *"If endpoint identity remains ambiguous, retain the
conservative eligibility decision and explain the unresolved identity
binding."*

### Confirmed without change — 29

Including all remaining rows named in the task. Several notes
independently corroborate the labels rather than merely accepting them:

| Row | Reviewer note (abridged) | Effect |
|---|---|---|
| `gold_54990734d2303dc5` It → where you are | "No need of this relationship" | Confirms; no `corrected_labels`, so **a note alone is not a correction** and nothing changed |
| `gold_a4efc7bb25552856` Credits decisions → contract terms | "supported by the source, but describes business decision criteria rather than a technical dependency" | Independently reproduces the `source_support: supported` + `technical_impact_eligible: no` split |
| `gold_00511954eb10e802` / `gold_b250a28a37494b49` Restore time → data size / backup type | "describes factors affecting restore time rather than a technical change-propagation dependency" | Same split, confirmed twice |
| `gold_f33ef431aca3498d` security questionnaire → audit log delivery details | "The source supports the relationship" | Confirms |
| `gold_22e9fe58b5d289a9` control-plane components → events | "supported, but confirm whether AFFECTS captures the intended … direction" | Confirmed; caveat noted, no field changed |
| `gold_d1ccea06dd07a5a7` pre-upgrade jobs → Helm | "a technical causal sequence" | Confirms `technical_impact_eligible: yes` |
| `gold_babc004a482a81d6` events → control-plane components | "**Do not admit this reversed relationship**" | Confirms `direction_correct: no` |

The three dimensions stayed distinct throughout: `source_support`,
`technical_impact_eligible` and `strong_impact_eligible` were never
collapsed, and the reviewer's notes use the same distinction.

---

## 4. Metrics, before and after review

| | Before review | After review |
|---|---|---|
| True positive | 0 | 0 |
| True negative | 23 | 23 |
| **False positive** | **6** | **6** |
| False negative | 2 | 2 |
| Gold-eligible total | 2 | 2 |
| Linguistically supported but not technically eligible | 4 | **5** |
| Unresolved labels (`ambiguous` / `not_enough_context`) | 8 | 7 |

**No evaluation outcome changed.** The single applied correction moved
`source_support` on a row whose eligibility was already `no` for other
reasons, so the confusion matrix is identical. That is the expected
result, not a sign the review was ignored.

The one number that did move is the important one: the
**technical-vs-linguistic gap grew from 4 to 5**, because
`rollback → restore` is now labelled `source_support: supported` while
remaining `technical_impact_eligible: no`. All five are admitted by the
current policy:

| Triple | Validator admits |
|---|---|
| Credits decisions → contract terms | yes |
| Restore time → data size | yes |
| Restore time → backup type | yes |
| rollback → restore | yes |
| security questionnaire → audit log delivery details | yes |

### Is this a fully human-reviewed evaluation?

**No, and the artifact says so from the data rather than from a
hardcoded string.** `reports/phase-g2-3-aligned-evaluation.json` now
carries:

> All 31 rows were human-reviewed, but 2 remain unresolved and are
> flagged needs_second_review. Metrics are human-grounded but not final.

The previous hardcoded warning ("NO row has been human-reviewed") would
have been false after this change. It is now computed from the rows, so
it cannot drift again.

The evaluation was regenerated **after** the review was applied, from
the updated file; `reports/backups/phase-g2-3-aligned-evaluation.pre-review.json`
holds the prior version for comparison.

---

## 5. Tests and environment

| Suite | Before | After |
|---|---|---|
| Unit | 497 | **501 passed** |
| Integration (`--require-graph`) | 205 | **205 passed** |

Four tests added, all about review provenance:

- every human-reviewed row records a `human_review` event with its
  reviewer and prior labels;
- any changed field has a recorded before-value;
- a row with withheld corrections may **not** claim `human_confirmed`;
- `review_status` and `human_reviewed` agree.

No test was skipped, weakened or removed.

| Graph | Expected | Actual |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | 9 / 12 ✅ |
| `CompanyBrainBenchmark` | 573 nodes / 1752 edges | 573 / 1752 ✅ |

No container restart, no rebuild, no ingestion. The validator,
production impact policy and graph data were not changed by this task.

---

## 6. Unresolved rows

| Row | Why it is unresolved | What would resolve it |
|---|---|---|
| `gold_dd925826738fca46` | Reviewer asked for `modality: asserted`; the source scopes the requirement to non-reversible steps | A decision: either accept `conditional` as labelled, or state that `asserted` is intended despite the scoping |
| `gold_d035bd20bef08db8` | Conditional correction whose precondition was checked and not met — "we" is not bound to `Redwood Private`, and the next clause qualifies the reliance | Either accept the conservative labels, or resolve "we" to a named entity and re-label with that binding stated |

Both are genuine judgement calls about the source, not defects. Either
answer is defensible; I have not picked one for you.

---

## 7. Recommended next step for Phase C

The review strengthened the case for the entity-type gate and sharpened
its target.

**What the gate must reject — 5 rows, all currently admitted.** Every
one is an asserted `DEPENDS_ON` whose endpoints a change cannot
propagate through. The reviewer's own notes describe three of them as
"business decision criteria" and "factors affecting restore time
rather than a technical change-propagation dependency" — independent
agreement on the category, which is the strongest signal in this set.

**What the gate must not break — and the guide's hypothesis would break
it.** The candidate allowlist (`Service`, `Component`, `System`,
`Pipeline`, `Platform`) would reject
`pre-upgrade jobs (Process) → Helm (Service)`, which the reviewer
confirmed as "a technical causal sequence". That is the only clearly
valid technical dependency in the quote-first arm, so the allowlist as
written would introduce a false negative in the best case available.

Concretely, Phase C should:

1. Test at least three arms: current policy, the guide's allowlist, and
   a variant that admits `Process` and `Data` endpoints when the
   *other* endpoint is a technical component.
2. Report, per arm, which of the 5 gap rows are rejected and whether
   `pre-upgrade jobs → Helm` survives. An arm that rejects all five by
   also rejecting the valid case has not passed.
3. Treat missing or `Unknown` endpoint types as fail-closed.
4. Keep it offline. Production impact policy stays unchanged until the
   trade-off is reviewed.

Two caveats worth carrying into Phase C. The positive class is tiny —
**2 gold-eligible rows out of 31**, so no arm's recall figure will be
meaningful; report cases, not rates. And both `Restore time` rows share
one source sentence, so the five gap rows represent four distinct
sentences, not five independent observations.

---

## 8. Artifacts

| File | Contents |
|---|---|
| `reports/phase-g2-3-gold-set-v2.jsonl` | Reviewed gold set, with human-review events in `audit_history` |
| `reports/phase-g2-3-review-decisions.json` | What was applied, withheld, and conflicted, with reasons |
| `reports/phase-g2-3-aligned-evaluation.json` | Post-review metrics |
| `reports/backups/` | Completed CSV, pre-review gold-v2, pre-review evaluation |

```
python scripts/apply_human_review.py --dry-run   # inspect, change nothing
python scripts/apply_human_review.py --write
python scripts/evaluate_gold_v2.py --write
python -m pytest tests/unit/test_gold_set.py -q
```
