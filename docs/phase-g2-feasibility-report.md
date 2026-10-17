# Phase G2 — Feasibility review: evidence-preserving relationship extraction

**Date:** 2026-10-16 · **SDK:** graphrag_sdk 1.4.0 · **DB:** FalkorDB 4.22.1
**Experimental graph:** `CompanyBrainPhaseG2` (new) · **Commit at start:** `54063f8`
**Protected:** `CompanyBrainBenchmark`, `CompanyBrainSmokeTest` — verified unchanged

**Recommendation: keep the SDK, add one narrow custom evidence writer.**
Extraction is extensible through a supported hook. Persistence is not —
the SDK's writer destroys per-occurrence evidence by design.

---

## 1. Executive answer

| # | Question | Answer |
|---|---|---|
| 1 | Exact source quote per relationship? | **Yes** — via `ExtractedRelation.attributes`, which the SDK propagates verbatim |
| 2 | Quote tied to the right chunk and document? | **Yes** — the extractor receives `TextChunk.uid` and text together |
| 3 | Multiple evidence records per logical relationship? | **No, not on the edge** — measured: the second write destroys the first |
| 4 | Distinguish extracted from validated evidence? | **Yes** — our own fields; the SDK neither reads nor overwrites them |
| 5 | Supported extension points, or custom stage? | **Both** — supported hook for extraction, custom stage required for persistence |
| 6 | Risk of modifying SDK internals? | **Avoided entirely** — no patching, no forking, no subclassing of internals |
| 7 | What of Microsoft GraphRAG is useful? | The claim/occurrence model and text-unit provenance. Not its storage, pipeline, or search |

---

## 2. What was verified, and how

Everything in this section was executed against the installed SDK, not
inferred from documentation. The write-path claims were checked by
writing to a throwaway graph (`CompanyBrainG2Probe`, deleted afterwards)
through the SDK's own `GraphStore`.

### 2.1 The extraction hook exists and is injectable

`ExtractionStrategy` is an ABC with a single abstract method
(`extraction_strategies/base.py:30`):

```python
async def extract(self, chunks: TextChunks, ontology: Ontology,
                  ctx: Context) -> GraphData
```

It is injected by constructor on `IngestionPipeline`
(`ingestion/pipeline.py:86`) **and** accepted per call on the public
facade: `GraphRAG.ingest(...)` and `GraphRAG.update(...)` both take
`extractor: ExtractionStrategy | None = None` (`api/main.py:1959` for
`update`), resolved at `api/main.py:1590` as
`extractor=extractor or self._default_extractor()`.

This matters because our ingestion already calls
`update(..., if_missing="ingest")` ([ingest_benchmark.py](../scripts/ingest_benchmark.py)).
A custom extractor is a keyword argument away. **No monkey-patching.**

### 2.2 The extractor receives stable chunk identity

`TextChunk` (`core/models.py:81`) carries `text`, `index`, `metadata`
and `uid` (a UUID default). The strategy therefore has the exact text it
must quote from and the id to cite, in the same object. Question 2 is
satisfied structurally, not by convention.

### 2.3 Custom fields survive into the graph

`ExtractedRelation` (`core/models.py:577`) declares
`attributes: dict[str, Any]` (`core/models.py:587`), and
`GraphExtraction._relations_to_relationships` merges it into the edge
properties verbatim (`graph_extraction.py:943`):

```python
if rel.attributes:
    props.update(rel.attributes)
```

Additionally every SDK model sets `extra = "allow"`
(`core/models.py:19-32`), so unknown fields are not rejected. Nothing is
dropped for being unrecognised.

Property coercion (`graph_store.py:1341`) is lossless for our purposes:
strings keep everything except control characters other than tab,
newline and carriage return (`_sanitize_string`, `graph_store.py:1331`).
**Measured: an exact quote round-trips byte-for-byte.**

Two coercions to design around, both measured:
- a `dict` becomes a **JSON string** (this is why Phase G's `spans` is a string);
- an **empty list is dropped entirely** — the property simply does not exist.

### 2.4 The blocker: the writer destroys per-occurrence evidence

`GraphStore.upsert_relationships` (`graph_store.py:150`) MERGEs on the
endpoint pair and then overwrites (`graph_store.py:224`):

```cypher
MERGE (a)-[r:RELATES]->(b)
SET r += item.properties
SET r.source_chunk_ids = old + [c IN contrib WHERE NOT c IN old]
```

Exactly one key, `source_chunk_ids`, is special-cased to union. The SDK's
own comment (`graph_store.py:208-214`) explains why that one was fixed —
and in doing so documents the general hazard it leaves in place for
every other property.

**Measured.** Writing the same logical relationship twice with different
quotes:

```
physical edges after 2 writes : 1
surviving source_quote        : 'Origin Mapper is invoked by the Indexer during release.'
first quote still present?    : False
source_chunk_ids accumulated  : ['chunk_1', 'chunk_2']
```

The first occurrence's quote is gone. **Evidence cannot live on a
`RELATES` edge.** This is the single finding that decides the architecture.

### 2.5 Evidence nodes cannot go through the SDK writer either

The obvious workaround — emit evidence as nodes in `GraphData` — fails
for two independent reasons:

1. **Label pollution.** `upsert_nodes` treats every label that is not
   `Chunk` or `Document` as an entity (`_STRUCTURAL_LABELS`,
   `graph_store.py:55`; `is_entity`, `graph_store.py:86`) and adds
   `__Entity__`. **Measured:** the evidence node came back as
   `['__Entity__', 'RelationshipEvidence']`. That would corrupt every
   `:__Entity__` count and query in [retrieval.py](../scripts/retrieval.py).
2. **Ontology pruning.** `IngestionPipeline._prune` (`pipeline.py:387`)
   drops nodes whose label is not declared once `ontology.entities` is
   populated, and filters relationships on
   `r.properties.get("rel_type", r.type)`. Evidence types would have to
   be declared as ontology entities — misrepresenting the domain model
   to satisfy a storage detail.

Hence **Path B** for persistence: our own parameterized writer.

---

## 3. Architecture

```
  SDK owns (unchanged)                    G2 adds (new, isolated)
  ─────────────────────                   ───────────────────────
  load → chunk → Document/Chunk
       → extract  ◄── custom ExtractionStrategy (Path A, supported hook)
       → prune → resolve
       → write entities + RELATES edges
                                          EvidenceStore (Path B)
                                          parameterized Cypher
                                          (:RelationshipEvidence) nodes
```

One evidence record per **occurrence**, never one property per edge:

```
(subject:__Entity__)-[:SUBJECT_OF]->(e:RelationshipEvidence)-[:OBJECT_OF]->(object:__Entity__)
                                     (e)-[:EVIDENCED_IN]->(c:Chunk)<-[:PART_OF]-(d:Document)
```

`PART_OF` direction matches the verified existing schema
(Document→Chunk). The `RELATES` edges the SDK writes are left untouched,
so current retrieval and impact behaviour is unaffected.

Implemented in [relationship_evidence.py](../scripts/relationship_evidence.py)
(pure logic) and [relationship_evidence_store.py](../scripts/relationship_evidence_store.py)
(persistence). The store refuses to construct against any protected
graph name.

### Status model

Six dimensions are recorded separately — collapsing them into one
boolean is the defect Phase G found:

`quote_status` · `endpoint_binding_status` · `predicate_support_status` ·
`direction_status` · `entity_identity_status` · `verification_status`

`verification_status` ∈ `source_backed`, `extracted_not_verified`,
`insufficient_evidence`, `ambiguous`, `contradicted`, `quarantined`,
`human_reviewed`. The last is never set by code.

`strong_impact_eligible` fails closed: it requires an impact predicate
(`DEPENDS_ON`, `PART_OF_SYSTEM`, `AFFECTS`) **and** a valid exact quote
**and** both endpoints bound in that quote **and** predicate support
**and** correct direction **and** unambiguous identity.

`evidence_id` is `sha256(chunk_id | subject_id | predicate | object_id |
start:end)` — keyed on resolved ids and quote offsets, never display
names, so repeated identical extraction is idempotent while a genuinely
different occurrence gets its own record.

---

## 4. Proof-of-concept results

Deterministic fixtures, not live LLM extraction — this measures the
evidence model and store, not extraction quality.

**12 of 12 cases matched expectation. 0 of 10 unsupported cases were
admitted to strong impact.**

| Case | Status | Eligible |
|---|---|---|
| explicit dependency | `source_backed` | yes |
| second occurrence, different chunk | `source_backed` | yes |
| path-prefix subject (`private-installer`) | `extracted_not_verified` | no |
| reversed direction | `extracted_not_verified` | no |
| negation | `contradicted` | no |
| hypothetical ("may depend") | `extracted_not_verified` | no |
| procurement as `PROCURED_VIA` | `ambiguous` | no |
| procurement relabelled `DEPENDS_ON` | `ambiguous` | no |
| unrelated co-occurrence | `extracted_not_verified` | no |
| quote not in chunk | `insufficient_evidence` | no |
| missing quote | `insufficient_evidence` | no |
| unknown predicate | `quarantined` | no |

Against the mandatory acceptance criteria:

| Criterion | Result |
|---|---|
| Protected graphs unchanged | ✅ smoke 9/12, benchmark 573/1752/186 before and after |
| Every record resolves to chunk and document | ✅ 12/12 complete provenance |
| Every quote marked valid is an exact substring | ✅ `claimed_valid_but_not_in_chunk: 0` |
| Multiple occurrences remain distinct | ✅ 5 distinct records for the Indexer→Origin Mapper pair |
| Evidence survives reload | ⚠️ partial — see §6 |
| Identical repeated ingestion is idempotent | ✅ 12 → 12 records after rewriting all |
| private-installer false positive not eligible | ✅ **fixed** |
| Negated/hypothetical/ambiguous/procurement not strong | ✅ all four |
| Unverified cannot drive strong impact | ✅ 0 false strongs |
| Tests pass without silent skips | ✅ 374 unit, 205 integration |

### The Phase G false positive is now actually fixed

Phase G documented this as unfixable without parsing. It was fixable: an
endpoint named only inside a path (`private-installer/cmd/indexer`) is
not a sentence-level mention. `is_path_fragment` in
[relationship_validator.py](../scripts/relationship_validator.py) rejects
it, while a name that also appears in prose still counts.

Re-running the Phase G evaluation with this fix changes its numbers:

| | Phase G artifact (dated, unchanged on disk) | Re-run with the G2 fix |
|---|---|---|
| `supported_by_evidence` | 3 | **2** |
| dependency edges supported | 2 | **1** |

The removed edge is exactly the documented false positive. Phase G's
artifacts were **not** overwritten; they remain the dated record.

---

## 5. Tests

| Suite | Count | Result |
|---|---|---|
| `tests/unit` (all) | 374 | all pass |
| └ `test_relationship_evidence.py` | 25 | all pass |
| `tests/integration --require-graph` (all) | 205 | all pass |
| └ `test_evidence_persistence.py` | 17 | all pass |

Baseline before G2 was 348 unit / 188 integration. No test was weakened
or removed. One Phase G test changed meaning: the test that pinned the
false positive as a *known limitation* now asserts it is rejected, plus
a new test confirming a legitimate prose mention alongside a path is
still accepted.

---

## 6. Limitations and remaining risks

**No container restart was performed.** `docker inspect` reports
`Mounts: []` — the FalkorDB container has **no volume**. Recreating it
would destroy both protected graphs. Instead: an RDB save was forced and
confirmed (`lastsave` advanced), and all 12 records were re-read
**from a separate OS process** with identical ids and quotes. That proves
server-side persistence and serialisation integrity, not survival of a
container rebuild. Full durability remains **unverified**, and the
missing volume is an infrastructure risk independent of G2.

**The PoC used fixtures, not live extraction.** No custom
`ExtractionStrategy` was run against the LLM. The hook's existence and
signature are verified; that a model will reliably return exact quotes
is **an assumption**, and the main risk to the full phase.

**Lexical validation remains lexical.** Direction is read from cue
position between endpoints. Passive voice and inversion are not parsed —
they should yield `direction_unclear`, but constructions that defeat
positional reading will be misread rather than flagged. The grammatical
subject is still not identified in general; the path-fragment fix
addresses one specific, measured cause, not the class.

**Short names still collide with common nouns** ("Support" matches
"support record"). Unchanged from Phase G.

**Predicate cue lists are hand-built** from this corpus and are not
validated against an independent adjudicated set. There is no gold set,
so "valid relationship retention" was not measured.

**Scale is untested.** One evidence node per occurrence will outnumber
edges substantially. 12 records says nothing about write throughput or
query cost at corpus scale.

**SDK upgrade risk is low but not zero.** We depend on four public
behaviours: the `ExtractionStrategy` signature, the `extractor` kwarg,
`attributes` propagation, and property coercion. None is a private
symbol, but `props.update(rel.attributes)` is an implementation detail
that a minor release could alter. Pin the version and keep a test that
asserts a custom attribute reaches the graph.

---

## 7. Microsoft GraphRAG: what to borrow

**Useful, and adopted:** the claim/occurrence as the unit of record
rather than the edge; provenance anchored to a text unit; separating the
model's description from the source text.

**Useful, needs our own implementation:** claim extraction prompting
with explicit quote requirements; status vocabulary (ours is adapted to
the existing `evidence.py` levels).

**Not useful here:** its storage layer, Parquet artifacts, pipeline
orchestration, community detection, and search. Importing those would
mean migrating off FalkorDB, which is explicitly out of scope and
unnecessary — the gap is evidence capture, not graph storage.

---

## 8. Verified vs assumed

**Verified by execution:**
- `ExtractionStrategy.extract` signature, and `extractor` injectable on `IngestionPipeline`, `ingest()` and `update()`
- `ExtractedRelation.attributes` reaches `GraphRelationship.properties`
- Exact quotes round-trip through write and read unchanged
- Dicts become JSON strings; empty lists are dropped
- A second write to the same logical edge **destroys** the first quote; only `source_chunk_ids` unions
- Any non-structural label gains `__Entity__`
- Evidence nodes written by our store carry no `__Entity__`
- 12/12 PoC cases, 0 false strongs, idempotent rewrite, cross-process re-read identical
- Protected graphs unchanged before and after
- The path-fragment fix removes exactly the Phase G false positive

**Assumed, not verified:**
- That an LLM will reliably return exact contiguous quotes under the Section 6.2 prompt — **the main risk**
- That evidence survives a container rebuild (prevented by the missing volume)
- That this approach holds at corpus scale
- That the cue lists generalise beyond this corpus
- That `props.update(rel.attributes)` remains stable across SDK releases

---

## 9. Recommendation

**Proceed to G2.2 with a narrow custom component. Do not fork the SDK,
do not migrate off FalkorDB, do not re-ingest the benchmark.**

Boundary: the SDK keeps loading, chunking, document/chunk provenance,
entity resolution, entity writes and `RELATES` edges. We own exactly two
things — a custom `ExtractionStrategy` that demands an exact quote per
relationship, and the evidence store that persists occurrences.

Next step, in order:
1. Implement the custom `ExtractionStrategy` and run it on 3–5 documents
   into `CompanyBrainPhaseG2`, measuring **what fraction of returned
   quotes are exact**. That single number decides whether the design works.
2. If exactness is low, keep the SDK extractor and derive quotes
   locally by matching the extracted relation back to chunk sentences —
   weaker, but it does not depend on model compliance.
3. Build a small human-adjudicated gold set before claiming any accuracy
   or retention figure.

Do not change production retrieval or impact policy until a gold set
exists. The experimental eligibility function stays in G2 code only.

---

## 10. Artifacts

| File | Contents |
|---|---|
| `scripts/relationship_evidence.py` | Evidence record, stable ids, quote validation, status mapping |
| `scripts/relationship_evidence_store.py` | Parameterized writer, protected-graph guard, snapshots |
| `scripts/evaluate_g2_evidence.py` | Pilot harness |
| `tests/unit/test_relationship_evidence.py` | 25 tests incl. every negative case |
| `tests/integration/test_evidence_persistence.py` | 17 tests: isolation, provenance, multiplicity, idempotency, reload |
| `reports/phase-g2-evaluation.json` | Pilot metrics |
| `reports/phase-g2-evidence-ledger.jsonl` | 12 graded occurrences |
| `reports/baselines/phase-g2-pilot.txt` | Pilot run output |
