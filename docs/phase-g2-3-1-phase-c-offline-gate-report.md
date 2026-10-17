# Phase G2.3.1 — Phase C: offline entity-type gate

**Date:** 2026-10-16 · **Gold:** `gold-v2`, 31 rows, **all human-reviewed and resolved**
**Status:** **OFFLINE EXPERIMENT. No variant is enabled in production.**

---

## 1. Recommendation

**Adopt `component_anchored`, but not yet — and not on its own.**

It is the only variant that satisfies both obligations: it rejects all
five false positives the gold set identified *and* preserves the one
clearly valid technical dependency. The guide's hypothesised allowlist
rejects that valid case, confirming the warning raised at the end of
Phase B.

The qualifier matters. Enabling the gate today would change nothing
user-visible, because the validator already refuses the valid case for
an unrelated reason. The gate removes bad admissions; it does not
recover good ones. Both gaps need closing, and the sequencing should be
deliberate.

---

## 2. Pending reviews resolved first

Your two rulings were applied through the existing review mechanism
before any gate work. Both confirmed the retained values, so **no label
changed** — only status, plus an `owner_resolution` audit entry naming
the decision and its reason.

| Row | Ruling | Effect |
|---|---|---|
| `gold_dd925826738fca46` rollback → restore | keep `source_support=supported`, `modality=conditional`, `technical_impact_eligible=no`, `strong_impact_eligible=no` | status `needs_second_review` → `human_confirmed`; confirms the withheld `asserted` correction stays withheld |
| `gold_d035bd20bef08db8` Redwood Private → KMS/HSM | retain `source_support=ambiguous`, `strong_impact_eligible=no` — the source does not conclusively bind "we" | status → `human_confirmed`; confirms the conditional correction's precondition was correctly judged unmet |

Recorded in both `reports/phase-g2-3-gold-set-v2.jsonl` and the review
CSV. Backups taken first. **gold-v1 is byte-identical**
(`sha256 2b8716d5…150db`).

The evaluation artifact now reports, from the data rather than a
hardcoded string: *"All 31 rows are human-reviewed and resolved."*

One test had to change. `test_withheld_corrections_are_flagged_not_silently_dropped`
asserted that a row with withheld corrections may never read
`human_confirmed` — correct before your ruling, wrong after it. It was
**tightened, not relaxed**: a withheld correction may now reach
`human_confirmed` only if an `owner_resolution` event records the
decision *and* its reason. A second test asserts every resolution names
what it supersedes.

---

## 3. The three variants

| Variant | Rule |
|---|---|
| `current` | Today's policy: predicate allowlist plus evidence checks. No type condition. |
| `strict_allowlist` | Both endpoints must be `Service`, `Component`, `System`, `Pipeline` or `Platform`. The guide's hypothesis as written. |
| `component_anchored` | At least one endpoint is a technical component, and the other is a component or a supporting technical type (`Process`, `Data`). Non-technical types are never admitted. |

All type-aware variants **fail closed** on a missing, `Unknown` or
unrecognised type.

The gate composes with the existing checks and can only narrow:
`eligible = current_checks AND gate`. It never admits anything the
validator refuses.

---

## 4. Results

### Headline, per variant

| | `current` | `strict_allowlist` | `component_anchored` |
|---|---|---|---|
| Gap rows rejected | **0 / 5** | 5 / 5 | **5 / 5** |
| Counter-test survives the **gate** | n/a (no gate) | ❌ **rejected** | ✅ **passes** |
| Admitted overall (composed) | 6 | 0 | 0 |
| Confusion (31 rows) | FP 6, TN 23, FN 2 | TN 29, FN 2 | TN 29, FN 2 |

### The five gap rows, with reasons

Every one is an asserted `DEPENDS_ON` the current policy admits and a
human reviewer judged unfit for technical impact.

| Triple | Types | `strict_allowlist` | `component_anchored` |
|---|---|---|---|
| Credits decisions → contract terms | `None`/`None` | ❌ fail closed: both types missing | ❌ fail closed: both types missing |
| Restore time → data size | `Data`/`Data` | ❌ neither is a component | ❌ no component to anchor the dependency |
| Restore time → backup type | `Data`/`Data` | ❌ neither is a component | ❌ no component to anchor the dependency |
| rollback → restore | `Process`/`Process` | ❌ neither is a component | ❌ no component to anchor the dependency |
| security questionnaire → audit log delivery details | `Record`/`Data` | ❌ `Record` is not a component | ❌ a non-technical endpoint can never carry a technical dependency |

Both variants reject all five, but for different reasons — and the
difference is the point. `strict_allowlist` rejects `Data` and
`Process` categorically; `component_anchored` rejects these particular
rows because *neither* end is a component, while still permitting
`Data` and `Process` when one end is.

Note that `Credits decisions → contract terms` is rejected by the
fail-closed rule rather than by any judgement about its types: it is a
migrated v1 row and carries none. The right outcome, reached for a
weaker reason than it appears.

### The counter-test

`pre-upgrade jobs (Process) -AFFECTS-> Helm (Service)` — reviewer
confirmed as *"a technical causal sequence"*, and the only clearly
valid technical dependency in the quote-first arm.

| | gate decision | composed |
|---|---|---|
| `current` | passes (no type condition) | **false** |
| `strict_allowlist` | ❌ **rejects** — subject `Process` is not a component | false |
| `component_anchored` | ✅ **passes** — anchored by a technical component | **false** |

**This is the finding that decides the recommendation.** The guide's
allowlist would discard the best case available, exactly as predicted
at the end of Phase B. `component_anchored` keeps it.

**And the composed column is false everywhere, including under
`current`.** That is not the gate's doing: the validator already
refuses this row because it finds no `AFFECTS` cue in *"pre-upgrade
jobs time out and then Helm rolls back"*. The composed result cannot
distinguish the variants here, which is why the gate decision is
reported separately. Reading only the composed column would have hidden
the single most important difference between the two proposals.

---

## 5. Trade-offs

**What the gate buys.** Six false admissions fall to zero. Every one is
a sentence that genuinely says "X depends on Y" about things a change
cannot propagate through — business decisions, durations, document
requirements. These are the admissions most likely to produce a
confident, wrong impact answer, because the evidence looks perfect.

**What it costs — and the honest answer is: in this sample, nothing
measurable.** Both type variants show FN 2, the same as `current`. No
true positive is lost, because there is no true positive to lose: zero
rows are admitted by the current policy *and* gold-eligible.

That is a weak endorsement, not a strong one. The gate's cost cannot be
measured on a sample where the thing it might damage does not occur.
What can be said is narrower and more useful: **at the gate level**,
`strict_allowlist` rejects a reviewer-confirmed valid dependency and
`component_anchored` does not.

**Where `component_anchored` could still be wrong.** It admits any
`Data` or `Process` endpoint anchored by a component. `Restore time →
data size` is rejected only because *both* ends are `Data`; a
mislabelled `Service` on either end would let it through. The gate
constrains types, not evidence quality, and should never be presented
as doing more.

**Type quality is now load-bearing.** Under `current`, a wrong entity
type is cosmetic. Under any gate it decides eligibility. Types come
from the extractor's allowlist, normalised from model output — and the
17 migrated v1 rows have no types at all. Enabling a gate makes type
accuracy a correctness concern for the first time.

---

## 6. Why no precision or recall figures

Deliberately omitted, as instructed.

- Only **2 of 31** gold rows are strong-impact eligible. A precision
  figure over a positive class of two would move by 50% on one row.
- The two `Restore time` rows share **one source sentence**, so the five
  gap rows are **four independent observations**.
- `current` has zero true positives, so recall is 0/2 for every variant
  and distinguishes nothing.

Per-row decisions with reasons are in
`reports/phase-g2-3-type-gate-evaluation.json`.

---

## 7. Tests

| Suite | Before Phase C | After |
|---|---|---|
| Unit | 501 | **547 passed** |
| Integration (`--require-graph`) | 205 | **205 passed** |

`test_impact_type_gate.py` adds 45 tests, balanced across both
obligations:

- **False-positive rejection** — all five gap rows rejected by both type
  variants, and the baseline confirmed to admit all five.
- **Valid dependency preservation** — the counter-test survives
  `component_anchored`; component-to-component pairs survive both;
  supporting types survive when anchored.
- **Documented failure** — an explicit test asserts `strict_allowlist`
  rejects the counter-test, so the reason it was not adopted is pinned
  rather than described.
- **Fail closed** — missing, `Unknown`, empty and unrecognised types.
- **Non-technical endpoints** — `Person`, `Team`, `Customer`, `Role`,
  `Record`, `Organization`.
- **Composition** — the gate narrows and never widens.
- **Isolation** — a test reads the seven production modules and asserts
  none imports `impact_type_gate`. If the experiment ever reaches the
  live path it will be a reviewed decision, not an accident.

No test was skipped, weakened or deleted. The one test that changed was
tightened, as described in §2.

| Graph | Expected | Actual |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | 9 / 12 ✅ |
| `CompanyBrainBenchmark` | 573 nodes / 1752 edges | 573 / 1752 ✅ |

No container restart or rebuild. No ingestion. No graph writes. The
validator and production impact policy are unchanged.

---

## 8. Recommendation in detail

**Adopt `component_anchored` as the intended policy. Do not enable it
yet.** Sequence:

1. **Close the validator gap first.** `pre-upgrade jobs → Helm` is
   refused today for lack of an `AFFECTS` cue in *"time out and then …
   rolls back"*. Enabling the gate while this stands would produce a
   system that correctly rejects five bad edges and still cannot
   surface the one good one. The gate is worth little until there is
   something for it to protect.
2. **Backfill entity types where they are missing.** 17 of 31 gold rows
   carry none and would fail closed. That is safe but uninformative,
   and it means the gate is currently untested against roughly half the
   set.
3. **Re-run this comparison on the remaining seven documents** (Phase
   D) before enabling anything. Four independent observations is not a
   basis for a policy change, however clean the result looks.
4. **Then enable behind an explicit flag**, defaulting off, with the
   composed decision recorded on each impact path so a reviewer can see
   which edges the gate removed.

**Do not adopt `strict_allowlist`.** It rejects a reviewer-confirmed
technical dependency. Its apparent equality with `component_anchored`
in the composed numbers is an artifact of the validator gap, and would
disappear the moment that gap is fixed.

---

## 9. Artifacts

| File | Contents |
|---|---|
| `scripts/impact_type_gate.py` | The three variants, offline, imported by nothing in production |
| `scripts/evaluate_type_gate.py` | The comparison harness |
| `scripts/resolve_pending_reviews.py` | Records the owner's two rulings with audit history |
| `reports/phase-g2-3-type-gate-evaluation.json` | Per-row decisions and reasons for all 31 rows |
| `reports/phase-g2-3-gold-set-v2.jsonl` | Fully reviewed and resolved |
| `reports/backups/` | Pre-resolution CSV and gold-v2 |

```
python scripts/resolve_pending_reviews.py --dry-run
python scripts/resolve_pending_reviews.py --write
python scripts/evaluate_gold_v2.py --write
python scripts/evaluate_type_gate.py --write
python -m pytest tests/unit/test_impact_type_gate.py -q
```
