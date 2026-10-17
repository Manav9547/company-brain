# Phase G2.3 — Dependency pilot and extractor comparison

**Date:** 2026-10-16 · **SDK:** graphrag_sdk 1.4.0 · **DB:** FalkorDB 4.22.1
**Model:** `gemini/gemini-3.5-flash-lite` · **Prompt:** `g2.2-quote-first-2`
**Ontology:** `build_g2_ontology()` — identical in both arms
**Chunking:** SDK default `SentenceTokenCapChunking` — identical in both arms
**Graphs:** `CompanyBrainG23Pilot` (quote-first), `CompanyBrainG23Baseline` (SDK default)
**Protected:** `CompanyBrainBenchmark`, `CompanyBrainSmokeTest` — verified unchanged

---

## 1. Result

On five dependency-rich documents, run through identical ingestion:

| | quote-first | SDK default |
|---|---|---|
| Rows produced | 68 occurrences | 28 merged edges |
| **Evidence verbatim in source** | **66 / 68** | **0 / 28** |
| Edges carrying a `source_quote` | 66 | **0** |
| Both endpoints locatable in one chunk | 46 / 68 | 12 / 28 |
| Predicate supported by the evidence | 2 | 0 |
| **Strong-impact eligible** | **2** | **0** |
| Unsupported admitted to strong impact | **0** | **0** |
| Wall clock | 193s | 151s |

The quote-first extractor produces evidence that can be checked. The
default extractor does not — **0 of 28 of its facts appear verbatim in
any chunk**, reproducing on fresh documents what Phase G measured as
0 of 186 across the benchmark.

More striking: **16 of the default extractor's 28 edges (57%) have no
chunk in which both endpoints appear at all**. Those relationships
cannot be located in the source even in principle.

---

## 2. Method

Both arms received the same five documents, the same ontology, the same
chunker and the same model, into separate graphs so neither could see
the other's writes. Both were scored by the same deterministic
validator, whose calibration against the gold set is reported in
`reports/phase-g2-gold-evaluation.json`.

**Denominators are not interchangeable.** The quote-first arm yields one
row per extracted *occurrence*; the default arm yields one row per
*merged edge*, because its writer keeps no occurrence-level record —
`SET r += item.properties` overwrites, as established in G2. 68 and 28
count different things and are reported separately throughout.

**The default extractor was given the benefit of the doubt.** It records
no quote, so scoring it on absent evidence would be unfair. The local
sentence fallback supplied the strongest sentence from a chunk naming
both endpoints. Only 12 of 28 edges had one; the other 16 were scored
with no evidence because none exists.

**Write counts were not trusted.** All graph figures are read back with
Cypher, following the G2.2 finding that
`upsert_relationships` increments its counter whether or not the
endpoint `MATCH` succeeded.

### Documents

| Source | Document | Why selected |
|---|---|---|
| confluence | Go-Live Protocols: Cross-Org Communications & Escalation | Phase G drew 8 dependency edges here |
| confluence | SOP: customer-managed audit log export | Phase G drew 4 dependency edges here |
| fireflies | Private upgrades technical deep dive | highest dependency-cue density in the corpus |
| github | typed errors + ergonomic iterable reconnect API | Phase G drew 9 dependency edges here |
| github | variance-aware-autoscaler and surge fairness | Phase G drew 6 dependency edges here |

Selected by scanning **source text** for dependency language, never by
reading graph edges — those edges are what this phase evaluates, so
selecting on them would be circular. Four slots were reserved for
documents Phase G drew dependency edges from, because Phase G measured
0 of 45 of those as source-supported, making them the richest available
source of false positives. Full rationale and content hashes:
`reports/phase-g2-dependency-pilot-manifest.json`.

This is **5 of the 12 selected documents**, not all 12. The run was
reduced for API quota and time. The denominator is stated everywhere
rather than scaled up.

---

## 3. Metrics with denominators

### Quote exactness
- quote-first: **66 / 68** occurrences had a quote that is an exact
  contiguous substring of its chunk (2 invalid, 0 empty).
- default: **0 / 28**. It emits a generated `fact` string, not a quote.

### Endpoint binding
Does the evidence name both endpoints?
- quote-first: 46 both / 20 one only / 2 neither, of 68.
- default: 12 both / 16 neither, of 28.

### Predicate support
Does the evidence state the claimed predicate?
- quote-first: 2 supported, 1 uncertain, 65 not supported, of 68.
- default: **0 supported**, 28 not supported, of 28.

### Direction
- quote-first: 2 `as_stated`, 66 `unclear`, of 68.
- default: 0 `as_stated`, 28 `unclear`, of 28.

### Entity identity
- quote-first: 10 `ambiguous_type`, 58 unambiguous, of 68.
- default: 0 ambiguous, 28 unambiguous, of 28 — it produced no
  cross-type ambiguous names in this sample, not a point in its favour
  so much as a consequence of extracting fewer entities.

### Predicate distribution

| Predicate | quote-first (66 edges) | default (28 edges) |
|---|---|---|
| `RELATED_TO` | 48 | 17 |
| `MEMBER_OF` | 9 | 7 |
| `INVOLVES` | 3 | 0 |
| `AFFECTS` | 2 | 1 |
| `CALLS` | 2 | 1 |
| `DEPENDS_ON` | **2** | 0 |
| `OWNS` | 0 | 2 |

Both arms are dominated by `RELATED_TO`. Even on documents chosen for
dependency language, explicit runtime dependencies between named system
components are rare.

### Relationship precision against gold labels
**Not computed.** The gold set labels spans from a different five-document
selection, and only one of its rows is `strong_impact_eligible: yes`.
Computing precision across the two sets would be unsound. Validator
calibration is reported separately against the gold set; extractor
output is reported here as counts. Claiming a precision figure from
this sample would be the kind of overreach the guide warns against.

### Valid-relationship retention / recall
**Not computed**, for the same reason: no gold labels exist over these
five documents' extractions. This is the principal measurement gap and
the main argument for extending the gold set before scaling.

### Unsupported relationships admitted to strong traversal
**0 in both arms.** For the default extractor this is not a sign of
safety — it reaches zero because it produces no checkable evidence at
all, so everything fails closed. Failing closed for lack of evidence
and passing on merit are different outcomes with the same number.

### Evidence traceability
- quote-first: 66 edges carry a `source_quote` property; occurrence
  records carry chunk and document ids with character offsets.
- default: **0 edges carry any source quote.**

### Idempotency
Verified in G2.2 and unchanged here: evidence ids are deterministic
from chunk, resolved entity ids, predicate and quote offsets, so an
identical rewrite adds nothing.

### Latency and cost
quote-first 193s for 32 chunks; default 151s for the same 32. The
quote-first prompt is longer and asks for more per relationship. No
token accounting was captured, so no cost figure is claimed.

---

## 4. Defect found by the gold set, and fixed

The gold set caught a live safety defect in the validator — not in
either extractor.

*"Northpeak Analytics wants to purchase Redwood Inference through AWS
Marketplace"* was labelled `modality: planned`. The validator graded it
`supported`: its modality pattern covered *may / might / planned* but no
volition verbs. Verified directly that this reached strong impact:

```
"Checkout Service wants to depend on Payments API for settlement."
  predicate_support : supported
  STRONG IMPACT     : True      ← before the fix
```

Fixed by extending modality to volition and intent, with tests
asserting a completed past-tense purchase still grades as asserted.
Uncertain-modality recall went from 1 to 3 of the 3 gold rows that
reach the modality stage; predicate-unsupported recall is 10 of 10.

---

## 5. Open disagreement: a policy gap, not a bug

One gold row remains a false positive and it is deliberate.

*"Credits decisions depend on: contract terms, measured impact, prior
credits, and Finance/CS approvals."* is a correct, asserted
`DEPENDS_ON`, so the validator admits it to strong impact. The gold
label says `no`: neither endpoint is a system component, and a change
cannot propagate through "contract terms".

Clause 6 of the labelling guidelines requires both endpoints to be
things a change can propagate through. **The code has no counterpart**,
because deciding it needs entity *type*, not the sentence.

Not fixed here. The safety constraints forbid changing impact policy
during evaluation, and a type gate needs its own evaluation — restrict
strong-impact endpoints to `Service`, `Component`, `System`,
`Pipeline`, `Platform` and reject `Process`, `Concept`, `Record`,
`Data`, `Role`. That is a policy decision with its own false-negative
risk, and it should be made deliberately rather than slipped in.

**Recommended as the single highest-value next change.**

A second, accepted disagreement: passive voice (*"the events are
emitted by the Private control-plane components"*) is refused because
direction is read from cue position. A recall cost in the safe
direction.

---

## 6. Sentence fallback as a cross-check (Task D)

Kept as a cross-check, not promoted. On this run it was what made the
default extractor scoreable at all: it recovered a both-endpoint
sentence for 12 of 28 edges that carried no quote.

Measured against the criteria in the guide:
- **Selects exact source spans** — yes, by construction, with offsets.
- **Finds sentences with both endpoints but unsupported predicates** —
  yes; all 12 recovered sentences graded `not_supported`, so it did not
  manufacture support.
- **Selects headings or paths** — 3 candidates were rejected as
  path-only in the G2.2 run; none slipped through here.
- **Improves recall without increasing strong-impact false positives** —
  it added 0 strong-impact admissions in either arm.

It did not raise `source_backed` counts in either arm. Its value is
diagnostic: it distinguishes "no evidence was recorded" from "no
evidence exists", and 16 of 28 default edges fall in the second,
worse category.

---

## 7. Tests and integrity

| Suite | Count |
|---|---|
| Unit | **483 passed** |
| Integration (`--require-graph`) | **205 passed** |

New in G2.3: `test_gold_set.py` (20) covering schema, vocabulary,
verbatim spans, uniqueness, internal label consistency, the guarantee
that nothing claims human review, and that `build_gold_set.py` does not
import the validator.

No test was weakened or removed. No skips.

| Graph | Before | After |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | identical |
| `CompanyBrainBenchmark` | 573 / 1752 | identical |

All writes went to `CompanyBrainG23Pilot` and `CompanyBrainG23Baseline`,
both new. No container restart, no volume change, no production policy
change, no full-corpus ingestion.

---

## 8. Decision gates

**Gate 1 — gold set quality: met, with a stated caveat.** Labels
reference original source text with byte-verified offsets, uncertainty
is recorded explicitly, hard negatives dominate. The caveat is that the
labels are AI-adjudicated and await human confirmation.

**Gate 2 — fair comparison: met.** Same documents, same ontology, same
chunker, same model, isolated graphs, explicit denominators, both
false positives and the measurement gap reported.

**Gate 3 — impact safety: met in evaluated cases.** No unsupported or
ambiguous relationship entered strong traversal in either arm. The one
known policy gap is documented rather than hidden, and the modality
defect the gold set exposed is fixed and tested.

**Gate 4 — demo integrity: not yet attempted.** See below.

---

## 9. What was not done

Stated plainly rather than implied.

- **Seven of the twelve selected documents were not run.** Reduced for
  quota and time. Everything above is 5 documents.
- **Precision and recall against gold were not computed.** No gold
  labels exist over these extractions. This is the main gap.
- **Task F (retrieval re-evaluation) was not started.**
- **Task G (Change Impact Radar demo) was not started.** Note that with
  2 strong-impact-eligible relationships in this pilot and 0 in G2.2,
  an honest demo would most likely have to show abstention. That is a
  legitimate Gate 4 outcome and must not be dressed up.
- **No human confirmed the gold labels**, and no second reviewer
  labelled a subset, so no disagreement rate exists.

## 10. Recommended next steps

1. **Extend the gold set to cover these five documents' extractions**,
   so precision and recall can be computed at all. Nothing else
   unblocks a defensible accuracy claim.
2. **Get a human to confirm or correct `gold-v1`.** Seventeen rows is
   an hour's work and converts every metric from provisional to real.
3. **Decide the entity-type gate** for strong impact, as its own
   evaluated change.
4. **Then** run the remaining seven documents, and only then consider
   the demo.

## 11. Artifacts

| File | Contents |
|---|---|
| `reports/phase-g2-gold-set.jsonl` | 17 frozen labelled rows |
| `docs/phase-g2-gold-set-guidelines.md` | Labelling rubric |
| `reports/phase-g2-gold-set-summary.md` | Composition and findings |
| `reports/phase-g2-gold-evaluation.json` | Validator scored against gold |
| `reports/phase-g2-dependency-pilot-manifest.json` | Document selection |
| `reports/phase-g2-dependency-pilot.json` | This comparison, full detail |
| `reports/phase-g2-gold-candidates.json` | Unlabelled candidate pool |
| `reports/baselines/phase-g2-3-comparison-run.txt` | Run log |

Reproduce: `python scripts/select_dependency_documents.py --write-manifest`,
`python scripts/build_gold_set.py`,
`python scripts/evaluate_against_gold.py --write`,
`python scripts/compare_extractors.py --limit 5`.
Credentials come from the git-ignored `.env`; no key appears in any artifact.
