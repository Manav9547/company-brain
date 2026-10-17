# Phase G2.2 — Live extraction pilot

**Date:** 2026-10-16 · **SDK:** graphrag_sdk 1.4.0 · **DB:** FalkorDB 4.22.1
**Model:** `gemini/gemini-3.5-flash-lite` · **Embedder:** `gemini/gemini-embedding-001` (dim 256)
**Prompt version:** `g2.2-quote-first-2` · **Graph:** `CompanyBrainPhaseG2Live3`
**Protected:** `CompanyBrainBenchmark`, `CompanyBrainSmokeTest` — verified unchanged

---

## 1. Executive result

**Live extraction is viable. Proceed to a larger pilot, with one caveat
about predicate yield.**

The G2 feasibility report named one main risk: that a model would not
reliably return exact source quotes. Measured on live output, that risk
did not materialise — **83 of 83 quotes (100%) were verbatim contiguous
substrings of their source chunk**, with no empty quotes and no reliance
on whitespace normalisation.

The more useful finding is the one the quote rate conceals: **exactness
is necessary and nowhere near sufficient**. Of 83 exact quotes, 26 did
not name both endpoints, only 4 carried a cue for the claimed predicate,
and 3 reached `source_backed`. **Zero unsupported relationships were
admitted to strong impact.**

The pipeline is sound. The constraint has moved from "can we capture
evidence" to "how much of what the model extracts is a real, directed,
typed relationship" — which is a far better problem to have.

---

## 2. What was run

Four documents, chosen against the Section 8 criteria:

| Document | Type | Why |
|---|---|---|
| `dsid_5d54f5f89bbc48a5b06b8dead39729b3` | github | explicit dependency/call language, entity names inside file paths (the Phase G false positive) |
| `dsid_9c8cb10d65324c03a8ededbd98c1b058` | confluence | Redwood API with the cross-type ambiguous Redwood Inference |
| `dsid_dd0fe40a2c71489793d566e46e95bb93` | confluence | short SOP, Hosted/Dedicated/Private as tiers — membership, not dependency |
| `dsid_3c9fe2220c204f13b878bd7d3a168f91` | fireflies | procurement via AWS Marketplace, which must not become a runtime dependency |

28 chunks, 0 API failures, 246s wall clock. Ingested through the SDK's
supported `GraphRAG.update(extractor=...)` argument — no patching, no
forking, no subclassing of internals.

---

## 3. Quote exactness

| Metric | Count |
|---|---|
| Relationships returned | 83 |
| **Exact raw substring matches** | **83 (100%)** |
| Empty quotes | 0 |
| Quotes not present in the chunk | 0 |
| Matched only after normalisation | 0 |

Exactness is decided on the raw string with no trimming or whitespace
collapsing, so this is the strict reading.

Extraction is non-deterministic: three runs of the same four documents
returned 56, 67 and 83 relationships. Treat the rate, not the count, as
the result.

---

## 4. Semantic validation

Each dimension is judged independently against the quote alone — never
the whole chunk, so a cue elsewhere in the document cannot prop up a
claim the quoted sentence does not make.

| Dimension | Model quote (n=83) | Local fallback (n=68) |
|---|---|---|
| Quote valid | 83 | 68 |
| Endpoint binding: both named | **57** | **68** |
| Endpoint binding: one only | 26 | 0 |
| Predicate supported | 4 | 5 |
| Direction `as_stated` | 3 | 3 |
| Identity ambiguous | 7 | 6 |
| `source_backed` | **3** | **3** |
| `extracted_not_verified` | 73 | 59 |
| `ambiguous` | 7 | 6 |
| **Strong-impact eligible** | **0** | **0** |
| **Unsupported admitted** | **0** | **0** |

### Why strong-impact eligibility is zero

Not because the gate is broken — because these four documents contain
almost no stated runtime dependencies. The predicate distribution:

```
RELATED_TO 56 · MEMBER_OF 20 · PROCURED_VIA 3 · CALLS 2 · AFFECTS 1 · OWNS 1
DEPENDS_ON 0 · PART_OF_SYSTEM 0
```

Strong impact requires `DEPENDS_ON`, `PART_OF_SYSTEM` or `AFFECTS`. The
model extracted one `AFFECTS` and no `DEPENDS_ON` at all.

This is the headline comparison with Phase G. The SDK's default
extractor produced 11 `DEPENDS_ON` edges across the benchmark corpus,
of which **0 of 45 dependency-predicate edges were supported by source
text**. The quote-first extractor produced **zero unsupported dependency
claims** — it declined to assert what the documents do not say.

---

## 5. Representative cases

**The Phase G false positive, avoided at extraction time.** Given
`private-installer/cmd/indexer: indexer changed to call origin-mapper`,
the model returned subject `indexer`, not `private-installer`:

> `indexer -CALLS-> origin-mapper` — `source_backed`, strong impact **false**

Correct on both counts: the relationship is real, and `CALLS` is not a
dependency, so it cannot drive impact.

**Procurement stayed procurement.**

> `Northpeak Analytics -PROCURED_VIA-> AWS Marketplace`
> *"Northpeak Analytics wants to purchase Redwood Inference through AWS Marketplace"*
> `source_backed`, strong impact **false**

**Ambiguity preserved.**

> `Redwood Inference -RELATED_TO-> enterprise tenant cutovers` → `ambiguous`

**The dominant failure mode — an exact quote that does not carry the
relationship.** 26 of 83 quotes named only one endpoint:

> `origin-mapper -RELATED_TO-> release index`
> *"This PR extends the release index generation to aggregate origin provenance across repos/pipelines…"*

The quote is verbatim; it simply does not mention `origin-mapper`. The
model quoted a sentence about the topic rather than the relationship.
Caught by endpoint binding, graded `extracted_not_verified`.

---

## 6. Local fallback comparison

Reported over the **whole** set of 83 occurrences, not only where it
succeeds:

| | Count |
|---|---|
| Candidate sentence found | 68 |
| No candidate | 15 |
| Blocked as path-only or heading-only | 3 |
| Ambiguous (tied candidates) | 0 |

Where it fires, the fallback binds both endpoints by construction
(68/68 vs 57/83 for model quotes) because that is its selection
criterion. It reaches the same 3 `source_backed` records.

**Conclusion: the fallback is not needed as a replacement.** At 100%
quote exactness there is nothing to recover. It remains valuable as a
cross-check — it independently guarantees endpoint binding, and it would
be the path to fall back on if a future model or provider quotes less
faithfully. Keep it; do not make it primary.

---

## 7. Persistence

| Check | Result |
|---|---|
| Evidence records written | 151 |
| **Fully linked (subject, object, chunk)** | **151 / 151** |
| Read back with identical quote | 151 / 151 |
| Records after first write | 146 |
| Records after identical rewrite | 146 — **idempotent** |
| Logical pairs with multiple occurrences | 67 |
| Evidence nodes carrying `__Entity__` | **0** |

Final graph: 4 Documents, 28 Chunks, 100 `__Entity__`, 82 `RELATES`,
146 `RelationshipEvidence` with 146 `SUBJECT_OF`, 146 `OBJECT_OF`,
146 `EVIDENCED_IN`.

Record count (146) is below records written (151) because evidence ids
are deterministic: when the model quote and the recovered sentence are
the same text, both collapse onto one record. That is the idempotency
property working, not data loss.

**Durability is only partially verified.** Cross-process read-back
confirms the data is in the server and survives serialisation. The
container still has no mounted volume (`docker inspect` → `Mounts: []`),
so survival across container recreation was **not** tested and is not
claimed. No restart was performed.

---

## 8. Three defects found and fixed

All three were mine, not the SDK's, and each was found by measurement
rather than reading.

**1. The batch-item shape.** `_unpack` read `item.result`; the SDK's
`LLMBatchItem` exposes `index`, `response`, `error`. Every reply became
an empty string, so the first run reported *28 chunks processed, 0 API
failures, 0 relationships*. The deterministic tests passed throughout
because my fake exposed the same wrong attribute — it validated my
misconception. `FakeItem` is now built from the real `LLMBatchItem`, a
missing response is reported as an **error** rather than an empty
answer, and a test pins
`LLMBatchItem.__dataclass_fields__ == {index, response, error}`.

**2. The default ontology prunes custom labels.** A `GraphRAG` built
without an ontology installs the SDK's `DEFAULT_ENTITY_TYPES` (Person,
Organization, Technology, Product, Location, Date, Event, Concept, Law,
Dataset, Method), and `IngestionPipeline._prune` drops every node whose
label is not declared. Letting the model invent types (`service`,
`system`, `pipeline`, `artifact`, `role`) cost **55 exact-quote
occurrences reduced to 10 entity nodes and 2 edges**.

A related trap: `GraphStore.upsert_relationships` counts
`count += len(batch)` whether or not the endpoint `MATCH` found
anything, so it reported 99 relationships created while 2 existed. **A
write count from this SDK is not proof of a write.**

Fixed with a declared entity-type allowlist, model types normalised onto
it (unmapped → `Unknown`, which `_prune` keeps by design), and a
matching ontology whose relations carry **no patterns** — the same
lesson the benchmark ingestion learned in Phase D.

**3. `Document` is a reserved structural label.** It was in my
allowlist, but `GraphStore._STRUCTURAL_LABELS = {"Chunk", "Document"}`
denies those nodes `__Entity__`. Seven extracted entities
(`aws_terms__document`, `iso_27001__document`, `release_index__document`)
collided with real provenance documents and could not be linked as
evidence endpoints, leaving `OBJECT_OF` at 100 of 112. Renamed to
`Record`. Structurally the same mistake as Day 1's attribute named
`name` shadowing the SDK's own field.

| | run 1 | run 2 (ontology) | run 3 (final) |
|---|---|---|---|
| Quote exactness | 0/28 chunks parsed | 98.2% | **100%** |
| `__Entity__` nodes | — | 10 | **100** |
| `RELATES` edges | — | 2 | **82** |
| Evidence fully linked | — | 3/106 | **151/151** |
| `Document` nodes | — | 11 (7 bogus) | **4** |

---

## 9. Tests

| Suite | Before G2.2 | After |
|---|---|---|
| Unit | 437 | **455 passed** |
| Integration (`--require-graph`) | 205 | **205 passed** |

No test was weakened or removed. No skips. New modules:
`test_evidence_extraction_strategy.py` (44), `test_sentence_fallback.py`
(13), `test_g2_regression_cases.py` (24, one per Section 11 item).

All seventeen Section 11 regression cases pass, including the
`private-installer` path fragment, negation, hypothetical, procurement
mislabelled as dependency, cross-type `Redwood Inference`, the `SRE`/
`SREs` and `Platform`/`PlatformOps` substring traps, fail-closed
eligibility, the protected-graph guard, and the SDK custom-attribute
propagation compatibility check.

---

## 10. Isolation

| Graph | Before | After |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges / 5 RELATES | identical |
| `CompanyBrainBenchmark` | 573 / 1752 / 186 | identical |

Every write went to `CompanyBrainPhaseG2Live3`. The evidence store
refuses to construct against a protected name. No container restart, no
volume change, no full-corpus ingestion, no production policy change.

The earlier G2 fixture graph `CompanyBrainPhaseG2` was left intact
rather than reset: `update()` skips documents whose content hash is
unchanged, so each pilot run needed a graph of its own. `…Live` and
`…Live2` remain as the superseded runs and can be dropped.

---

## 11. Limitations

- **No container-rebuild durability test.** No mounted volume; a rebuild
  would destroy the protected graphs. Cross-process read-back is a
  narrower check and is reported as such.
- **Four documents, one model, one prompt version.** Non-deterministic
  output (56/67/83 across runs). Rates are indicative, not established.
- **No gold set.** Valid-relationship retention was not measured, so
  there is no recall figure and no claim of accuracy. The 67% of
  relationships returned as `RELATED_TO` may be correct conservatism or
  may be lost signal — this cannot be settled without human labels.
- **Validation remains lexical.** Direction is read from cue position
  between endpoints; passive voice and inversion yield
  `direction_unclear` rather than analysis.
- **Latency and cost were measured only as wall clock** (246s for 28
  chunks). No token accounting.
- **`PROCURED_VIA` and `CALLS` are allowlisted but not impact
  predicates**, by design. If a later phase wants procurement in the
  dependency graph, that is a policy decision needing its own argument.

---

## 12. Decision

**Proceed to a larger pilot.** The Section 14 gate conditions are met:
evidence is exact and traceable (83/83, 151/151 linked), the four
semantic dimensions are evaluated separately, unsupported cases stayed
ineligible (0 admitted), persistence and idempotency pass, protected
graphs are unchanged, and this report separates observation from
assumption.

Recommended order:

1. **Build a human-adjudicated gold set** on these same four documents
   before scaling. Without it the `RELATED_TO` share cannot be judged,
   and no retention or accuracy number is defensible.
2. **Widen to 10–15 documents** chosen to contain real stated
   dependencies — the current four barely do, which is why impact
   eligibility is zero. Reuse the Phase G benchmark documents that
   yielded `DEPENDS_ON` edges, so the two extractors can be compared on
   the same text.
3. **Keep the fallback as a cross-check**, not the primary path.
4. **Do not change production retrieval or impact policy** until the
   gold set exists.

Full benchmark re-ingestion is still not justified.

---

## 13. Artifacts

| File | Contents |
|---|---|
| `scripts/evidence_extraction_strategy.py` | Quote-first `ExtractionStrategy`, type allowlist, G2 ontology |
| `scripts/sentence_evidence_fallback.py` | Local sentence recovery with offsets |
| `scripts/run_g2_live_pilot.py` | Pilot harness with safety gates |
| `tests/unit/test_evidence_extraction_strategy.py` | 44 tests |
| `tests/unit/test_sentence_fallback.py` | 13 tests |
| `tests/unit/test_g2_regression_cases.py` | 24 tests, Section 11 checklist |
| `reports/phase-g2-live-pilot.json` | Full metrics and per-occurrence rows |
| `reports/phase-g2-live-evidence-ledger.jsonl` | Append-only graded occurrences (377 lines across all three runs, of which 151 are this one) |
| `reports/phase-g2-live-test-results.txt` | Test output and graph integrity |
| `reports/baselines/phase-g2-live-pilot-run.txt` | Pilot run log |

Reproduce with `python scripts/run_g2_live_pilot.py --dry-run` for the
safety gate, then without the flag. Credentials come from `.env`, which
is git-ignored; no key appears in any artifact.
