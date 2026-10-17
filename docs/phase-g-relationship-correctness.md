# Phase G — Where unsupported relationships enter, and what now catches them

**Date:** 2026-10-16 · **Graph:** `CompanyBrainBenchmark` (30 documents, 319 entities, 186 `RELATES` edges)
**Status:** complete. No graph was mutated. No edge was promoted, deleted, or marked human-reviewed.

This report supersedes nothing. Earlier reports remain as written.

---

## 1. The finding in one paragraph

Unsupported relationships enter at **extraction**, not at retrieval. The
model is asked to name a source, a target, a predicate and a description,
and the SDK turns that answer into an edge without ever checking the
source text. Measured on this graph, **0 of 186 edge `fact` strings are a
verbatim span of any chunk that names both endpoints** — every one is
model prose. The `spans` property that should locate the relationship does
not: resolving all 186 span offsets against their chunk text, **10 quote
both endpoints, 42 quote one, and 134 quote neither**. Everything
downstream faithfully propagates whatever extraction decided, so no
retrieval-side change can recover evidence that was never recorded.

---

## 2. The trace

| Stage | Introduces defects | Evidence |
|---|---|---|
| 1. Load and chunk | No | Chunks hold verbatim document text; no relationship exists yet |
| **2. LLM relation extraction** | **Yes — root cause** | `fact` is built as `f"({source}, {type}, {target}): {description}"` where `description` is free text. 0/186 facts are verbatim |
| 3. Span recording | Yes — high | `ExtractedRelation` declares no `spans` field; `getattr(rel, "spans", None)` reads a dynamically attached attribute. 134/186 spans quote neither endpoint |
| 4. Graph write | No | Writes faithfully what extraction produced |
| 5. Retrieval / traversal | No | Predicate-restricted and shape-checked, but trusts each edge as given |
| 6. Phase F endpoint binding | No — partial mitigation | Catches edges whose endpoints never share a sentence, but treats co-occurrence as the ceiling of verification |

**Earliest entry point:** `graphrag_sdk.ingestion.extraction_strategies.graph_extraction.GraphExtraction`.

A representative misalignment, `(Oncall SRE) -[OWNS]-> (Redwood API)`, whose
recorded span resolves to:

> `etrics (if applicable). 4. Whitelist and firewall confirm`

It begins mid-word and names neither endpoint.

### Why the fix is not at the root cause

Correcting stage 2 means supplying a custom `ExtractionStrategy`. The SDK
does expose that hook — `ExtractionStrategy.extract(chunks, ontology, ctx)`
— so it is viable, but it only changes the graph **on re-ingestion**, which
Phase G forbids. The bounded fix therefore grades existing edges at read
time and records verdicts beside the graph.

---

## 3. The fix: a relationship validator

[`scripts/relationship_validator.py`](../scripts/relationship_validator.py)
grades one relationship against one candidate sentence. It is deterministic
and lexical — no LLM — so it cannot be rate-limited, costs nothing, and
returns the same verdict every run.

Phase F asked a single question: *does a sentence name both entities?*
Phase G separates that from three questions it cannot answer:

| Dimension | Values |
|---|---|
| `endpoint_binding_status` | `both_in_sentence`, `one_endpoint_only`, `neither_endpoint` |
| `predicate_support_status` | `supported`, `negated`, `uncertain`, `not_supported` |
| `direction_support_status` | `as_stated`, `reversed`, `unclear` |
| `entity_identity_status` | `unambiguous`, `ambiguous_type` |

These combine into one `verification_status`: `supported_by_evidence`,
`endpoint_binding_only`, `predicate_not_supported`, `direction_unclear`,
`entity_identity_ambiguous`, `insufficient_evidence`, or `validator_error`.
`human_reviewed` exists but is never set by code.

Two guarantees worth stating plainly:

- **A negation never becomes a dependency.** "A does not depend on B" grades
  `negated`. Negation is only counted within 45 characters of the cue, so
  "A depends on B, not C" stays a positive A→B.
- **No status means "false".** Every non-supported status means *this
  sentence does not establish the relationship*. Absence of evidence is not
  evidence of absence, and nothing in the pipeline may read it that way.

---

## 4. Results across all 186 edges

| Verdict | Count |
|---|---|
| `insufficient_evidence` (no sentence names both) | 107 |
| `endpoint_binding_only` (co-occurrence, no predicate cue) | 74 |
| `supported_by_evidence` | 3 |
| `predicate_not_supported` (negated or hypothetical) | 2 |

Of the **45 dependency-predicate edges** (`DEPENDS_ON`, `PART_OF_SYSTEM`,
`AFFECTS`), **2 are supported by a sentence in the source**. All 85
`RELATED_TO` and 26 `INVOLVES` edges are structurally ineligible: a generic
predicate has no cue to look for, so co-occurrence can never establish it.

Nine edges have no chunk naming both endpoints at all.

### Before and after, on live impact answers

Across three impact questions, 6 distinct edges appear in supported paths:

| | Phase F | Phase G |
|---|---|---|
| Edges treated as evidenced | 5 of 6 | 2 of 6 |

The three downgraded edges and why:

- `customer -DEPENDS_ON-> Redwood API` → `endpoint_binding_only`. The source
  says `<customer> -> Redwood API -> response < 1s`; the extracted fact
  claims it "sends requests to" the API. The arrow is not that assertion.
- `Redwood Inference -DEPENDS_ON-> AWS Marketplace` → `insufficient_evidence`.
- `Redwood -AFFECTS-> customer` → `insufficient_evidence`.

The two retained edges are the `Origin-mapper` dependencies, supported by
*"indexer changed to call origin-mapper and persist origins into index
JSON"*. This matters: the validator is not a blunt rejector — it keeps
relationships the source actually states.

### The flagged Redwood edge (Step 7)

`redwood_api__service -PART_OF_SYSTEM-> redwood_inference__team`, recorded in
`phase-f-redwood-binding-review.jsonl` as unsupported by a whole-document
search, is graded `insufficient_evidence` / `eligible_for_strong_impact:
false` by the validator **independently**, with its endpoint ambiguity also
recorded. Pinned by `test_the_flagged_redwood_edge_is_not_a_trusted_hop`.

---

## 5. Two defects found and fixed along the way

**Cues matched inside words.** `owns?` matched inside "d**own**time" and
`via` inside "tri**via**l", manufacturing support out of unrelated prose.
Cues are now whole-word anchored. Pinned by `test_a_cue_must_be_a_whole_word`.

**Chunk text stores literal `\n`.** Measured on one chunk: 8 literal
backslash-n sequences, 0 real newlines. The sentence splitter at
[`content_retrieval.py:76`](../scripts/content_retrieval.py#L76) did not
split on them, so paragraphs merged into pseudo-sentences and a cue in one
paragraph could appear to relate entities named in another. This affected
the **live passage selector**, not only this evaluation. Fixed in the
canonical splitter; it removed one false `supported_by_evidence` verdict.
Pinned by `test_sentences_split_on_literal_escaped_newlines`.

---

## 6. Honest limitations

- **The grammatical subject is not identified.** `private-installer
  -DEPENDS_ON-> Origin-mapper` grades `supported_by_evidence` from
  *"private-installer/cmd/indexer: indexer changed to call origin-mapper"*,
  where the thing calling is `indexer`; `private-installer` only precedes
  the cue because it is part of a path. Resolving this needs parsing. The
  behaviour is pinned by
  `test_known_limitation_the_cue_subject_is_not_identified` so it stays
  visible rather than forgotten.
- **Short entity names match common nouns.** "Support" matches "support
  record". Case-insensitive whole-word matching cannot separate them.
- **Recall is traded for precision deliberately.** Evidence split across
  sentences grades as unestablished. Unusual phrasings are missed rather
  than guessed at.
- **A machine verdict is not a review.** `supported_by_evidence` means one
  sentence lexically states the relationship. It does not promote any edge
  to `source_supported`.
- **The cue lists are hand-built** from this corpus and are not validated
  against an independent adjudicated set.

### One transient test failure, reported

On one full integration run, `test_ordering_is_deterministic[hybrid]`
failed; it passed on two subsequent full runs and in isolation. The likely
mechanism is a single embedding call failing, which by the documented Phase F
policy degrades `hybrid` to lexical rather than abstaining — changing the
ordering the test pins. The test asserts determinism over a mode whose
behaviour depends on an external service. Not fixed; recorded here.

Separately, the Gemini embedding free-tier quota that blocked vector
retrieval earlier has reset, so all 26 vector tests now run and pass.

---

## 7. Test and graph state

| | Before Phase G | After |
|---|---|---|
| Unit | 304 passed | **348 passed** |
| Integration (`--require-graph`) | 176 passed, 1 skipped | **188 passed, 0 skipped** |

The previously skipped test ("no chunk appeared in both candidate lists")
now runs, a side effect of correct sentence splitting.

Both graphs are byte-for-byte unchanged:

```
CompanyBrainSmokeTest: nodes=9 edges=12 docs=1 entities=6 relates=5
CompanyBrainBenchmark: nodes=573 edges=1752 docs=30 entities=319 relates=186
```

---

## 8. Recommended next priority

**Extraction, specifically evidence capture — not entity resolution, not
chunking.**

The reasoning is the measurement in §1: 0/186 facts are verbatim and
134/186 spans point at the wrong text. Entity resolution and chunking both
operate on top of relationships whose evidence was never recorded, so
improving them cannot raise the ceiling. Sentence-level evidence is the
right *shape* of fix, but it has to be captured at extraction time, where
the sentence the model read is still known.

Concretely: implement a custom `ExtractionStrategy` that requires the model
to return the exact sentence it drew each relation from, reject relations
whose quoted sentence does not contain both endpoints, and persist that
sentence on the edge. That makes the Phase G validator a check on recorded
evidence rather than a reconstruction of it.

This requires re-ingestion and is therefore out of Phase G's scope. It
should be scoped as its own phase with a fresh graph name, leaving
`CompanyBrainBenchmark` intact for comparison.

---

## 9. Artifacts

| File | Contents |
|---|---|
| `reports/phase-g-pipeline-trace.json` | Stage-by-stage trace with measurements |
| `reports/phase-g-relationship-evaluation.json` | Summary across all 186 edges |
| `reports/phase-g-relationship-ledger.jsonl` | Append-only, one graded record per edge |
| `reports/phase-g-before-after.json` | Impact-path comparison, Phase F vs G |
| `reports/phase-g-test-results.txt` | Full test output and graph integrity check |
| `scripts/relationship_validator.py` | The validator |
| `scripts/evaluate_relationships.py` | Read-only evaluation harness |
| `tests/unit/test_relationship_validator.py` | 42 regression tests |
| `tests/integration/test_relationship_grading.py` | 11 live-graph tests |
