# Company Brain — reality-check audit

**Date:** 2026-10-16
**Type:** read-only investigation. No file was edited, no package installed,
no graph mutated, no ingestion re-run. One new file was created: this report.
**Auditor note:** every number below was produced by a command run during
this audit. Where I could not verify something, it says
**not independently verified**.

Throughout, I separate **FACT** (observed output), **INFERENCE** (my reading
of that output) and **RECOMMENDATION**.

---

## 1. Executive summary

The project is in better shape structurally than it is semantically. The
plumbing is real and well tested; the *meaning* of what the plumbing returns
is weaker than the Day 4 report implies.

**What held up under audit**

- Repository is clean, 6 commits, 69 tracked files, no uncommitted work.
- 243 unit + 123 integration tests pass, executed during this audit, exit 0.
- Unit tests are genuinely isolated — all 243 pass with the database pointed
  at a dead port.
- `--require-graph` genuinely fails (exit 1, 115 errors) when the graph is
  missing or the database is down.
- `CompanyBrainSmokeTest` is byte-identical to its documented baseline.
- The 33-edge ledger has perfect referential integrity: 33 unique records,
  every one maps to a live edge, the complement is exactly the 12 that passed.
- Provenance is complete: 0 entities without a document, 0 chunks without a
  document, 0 `RELATES` without a fact or `rel_type`.

**Three findings that change the picture**

1. **Edge "evidence" often does not show the relationship.** 6 of 15 edge
   passages sampled contain only *one* of the two endpoint names. The API
   labels each `"supports": "A -[PRED]-> B"`. That label overstates what the
   passage demonstrates. §8.
2. **Answer-bearing retrieval is 4/8, not 5/8.** Document recall of 5/8
   reproduces exactly, but on `qst_0041` the retrieved passage is the
   document's title block, not the sentence answering the question. Requiring
   *both* the right document *and* the gold fact in its passage gives 4/8. §7.
3. **The system never abstained on a benchmark question.** All 8 returned
   `partial`, including the two where nothing relevant was retrieved. §7.

**One pleasant surprise:** the `Chunk.embedding` vector index is not merely
declared — it is populated (223/223) and `db.idx.vector.queryNodes` returns
rows. The hybrid-retrieval option is real and immediately available. §3.

---

## 2. Verified repository and Git state

**FACT.** `git status --short` → empty. `git log --oneline`:

```
2e86d30 docs: add consolidated project status report
b4a06ad feat: Day 4 content retrieval and the 33-edge dependency audit
a8d320a feat: acceptance criteria 8-11
c04877a docs: add Day 3 retrieval report
6f56114 feat: evidence-graded retrieval API and entity merges
812d9c1 chore: initialize repository with Day 1-2 work
```

Branch `master`, 69 tracked files, **0 uncommitted or untracked changes**.

| Area | Files |
| --- | --- |
| `scripts/` | 22 |
| `tests/unit/` + `tests/integration/` | 16 + `conftest.py` |
| `reports/` | 11 |
| `docs/` | 3 |

**FACT.** Configuration reads from `.env` through
`scripts/app_config.py::load_config`, which renders secrets as `SET` /
`MISSING` only. Observed: `GEMINI_API_KEY = SET`, model
`gemini/gemini-3.5-flash-lite`, embeddings `gemini/gemini-embedding-001`
at dimension 256. No secret value was displayed at any point in this audit.

### Entry points

| Entry point | File |
| --- | --- |
| HTTP API | `scripts/api.py` (FastAPI `app`) |
| Shared service | `scripts/investigation.py::InvestigationService.investigate` |
| Graph + content retrieval | `scripts/retrieval.py::GraphRetriever` |
| Evidence grading | `scripts/evidence.py::classify`, `supports_impact` |
| Ingestion | `scripts/ingest_benchmark.py`, `scripts/ingest_smoke_document.py` |
| Audit | `scripts/audit_dependency_bindings.py` |
| Evaluation | `scripts/evaluate_day4.py`, `scripts/evaluate_questions.py` |

### Reports versus code — contradictions found

| Claim | Source | Audit result |
| --- | --- | --- |
| "evidence on every edge" | `docs/day4-implementation-report.md` §7 | **Misleading.** Verified true that an `evidence_id` is attached to every edge; verified false that the passage shows the relationship. §8 |
| "document recall 5/8" | Day 4 report, `reports/project-status.md` | **Reproduces exactly.** But it is retrieval, not answer-bearing retrieval, which is 4/8. §7 |
| "`Chunk.embedding` … currently unused" | Day 4 report §10 | **Confirmed**, and additionally verified *usable* |
| 33 flagged edges | Day 4 report §6 | **Confirmed**, 33 unique, integrity clean |
| Smoke graph 9/12/1/6/5 | Days 1–4 | **Confirmed live** |
| 243 unit / 123 integration | Day 4 report §8 | **Confirmed by execution** |

No outdated or contradictory report content was found beyond item 1, which
is an overclaim rather than a stale number.

---

## 3. Verified live graph state and schema

**FACT.** Graphs on the instance:
`CompanyBrainSmokeTest`, `CompanyBrainSmokeTest__ontology`,
`CompanyBrainBenchmark`, `CompanyBrainBenchmark__ontology`.

The application reads `CompanyBrainBenchmark` by default
(`AppConfig.falkordb_benchmark_graph_name`); `GET /health` confirms it.

### Smoke graph — unchanged

| Metric | Query | Value | Documented |
| --- | --- | --- | --- |
| nodes | `MATCH (n) RETURN count(n)` | 9 | 9 |
| edges | `MATCH ()-[r]->() RETURN count(r)` | 12 | 12 |
| documents | `MATCH (d:Document) RETURN count(d)` | 1 | 1 |
| entities | `MATCH (e:__Entity__) RETURN count(e)` | 6 | 6 |
| triples | `MATCH (:__Entity__)-[r:RELATES]->(:__Entity__) RETURN count(r)` | 5 | 5 |

**Verified correct.**

### Benchmark graph

| Metric | Value |
| --- | --- |
| documents | 30 |
| chunks | 223 |
| entities (`__Entity__`) | 319 |
| `RELATES` | 186 |
| `MENTIONED_IN` | 1,150 |
| `PART_OF` | 223 |
| `NEXT_CHUNK` | 193 |

Labels: `Person` 121, `Service` 52, `Team` 44, `Component` 34, `Incident` 24,
`Customer` 22, `Project` 14, `Decision` 7, `Unknown` 1, plus `Chunk` 223,
`Document` 30, `__GraphRAGConfig__` 1.

### Direction and predicate storage — verified

```
(Document)-[:PART_OF {index}]->(Chunk)
(:__Entity__)-[:MENTIONED_IN]->(Chunk)          no properties
(:__Entity__)-[:RELATES]->(:__Entity__)
   properties: rel_type, fact, description, source_chunk_ids,
               src_name, tgt_name, spans
```

The semantic predicate is `r.rel_type`. **There is no physical
`:DEPENDS_ON` edge type** — confirmed, and tests enforce it.

### Indexes — declared *and* usable

| Index | Declared | Usable |
| --- | --- | --- |
| `Chunk.text` FULLTEXT | yes | **yes** — `db.idx.fulltext.queryNodes` returned rows, top score 0.308 |
| `Chunk.embedding` VECTOR | yes | **yes** — `db.idx.vector.queryNodes` returned rows; **223/223 chunks populated** |
| `__Entity__.name` / `.description` FULLTEXT | yes | not exercised by this audit |
| `__Entity__.embedding`, `RELATES.embedding` VECTOR | yes | not exercised |

**INFERENCE.** The vector index is immediately available for hybrid
retrieval with no ingestion work. This is the cheapest significant
improvement open to the project.

### Provenance integrity — all clean

| Check | Result |
| --- | --- |
| entities with no `MENTIONED_IN` chunk | 0 |
| entities not reaching a `Document` | 0 |
| chunks with no `Document` | 0 |
| `RELATES` without `fact` | 0 |
| `RELATES` without `rel_type` | 0 |
| entities with NULL `name` | 0 |
| self-loop `RELATES` | 0 |
| entities with no `spans` (ungrounded) | **1** — `Cascade FG` |

---

## 4. Implemented versus documented

**Implemented and exercised in code**

Ingestion (adapter, SDK path, idempotency), entity resolution R1–R5, the
merge operation, evidence grading, allowlisted graph retrieval, chunk
content retrieval, the investigation service, six endpoints, the audit
ledger, two evaluation harnesses.

**Documentation-only / not implemented**

| Item | Status |
| --- | --- |
| Frontend | not implemented, explicitly out of scope |
| Semantic / hybrid retrieval | **not implemented**; the index exists and is unused |
| Change Impact Radar as a product feature | not implemented; only the impact endpoint exists |
| Jira / Linear / Slack ingestion | not implemented; 4 of 9 source types present |
| Promotion of any edge to `source_supported` | **never happens in practice** — no code path sets `verified=True` outside tests |

**Partially implemented**

| Item | What exists | What is missing |
| --- | --- | --- |
| Edge-level evidence | a verbatim passage is attached per edge | the passage frequently does not contain both endpoints (§8) |
| Abstention | works for zero lexical matches | does not trigger when matches are irrelevant (§7) |
| `source_supported` level | defined and tested | unreachable in production; everything is `extracted_not_verified` |
| Review ledger | complete and prioritised | no edge has actually been human-reviewed yet |

---

## 5. Ingestion and entity-resolution findings

**FACT — the pipeline.** `scripts/select_benchmark_subset.py` picks
ground-truth documents from `questions.expected_doc_ids`, round-robin by
source type, writing `data/benchmark/manifest.json` (30 documents:
confluence 10, fireflies 9, github 10, gmail 1).
`scripts/benchmark_adapter.py::normalize` namespaces ids as
`erb:{source_type}:{doc_id}` and records absent metadata as explicit `None`.
`scripts/ingest_benchmark.py` calls
`graph.update(text=…, document_id=…, if_missing="ingest")` then `finalize()`.

**Deterministic:** selection, id namespacing, content hashing, chunk
boundaries (`SentenceTokenCapChunking`), the content-hash short-circuit.
**Model-dependent:** entity extraction, relationship extraction, predicate
choice, entity naming, embeddings.

**FACT — re-ingestion is safe.** `tests/integration/test_idempotency.py`
(5 tests) passed during this audit. The content hash short-circuits an
unchanged document. `--reset` calls `delete_all()`, which is scoped to the
configured graph and its paired `__ontology` graph.

**FACT — entity resolution.** `scripts/entity_resolution.py` implements R1
groundedness, R2 type-suffix canonicalisation, R3 same-type requirement, R4
identical canonical key, R5 non-specific references. Two merges were applied
on Day 3 (`Hosted`/`hosted service`, `Tomas`/`Tomás Rivera`) with the
duplicate name retained in `aliases`.

### Known defects, verified live

| Defect | Live state |
| --- | --- |
| Ungrounded entity | `Cascade FG` present, `spans = None` |
| Wrong-target edge | `(Oncall SRE)-[OWNS]->(Redwood API)` still present |
| Cross-type ambiguity | **15 names**, e.g. `Redwood` = Customer/Project/Service/Team |
| Non-determinism | documented in `docs/extraction-non-determinism.md`; tests assert invariants, enforced by `test_test_suite_contains_no_brittle_entity_count_assertions` |

**Protected by tests:** groundedness blocking impact, wrong-target
exclusion, provenance completeness, duplicate documents/chunks/edges,
ambiguity preservation, ontology reserved-name collision.

**Assumption, not tested:** that the *predicate* chosen by the model is
semantically right. Nothing tests that, and §6 shows it is often doubtful.

---

## 6. The 33-edge audit

### Record integrity — verified correct

| Question | Answer |
| --- | --- |
| Exactly 33 unique flagged edges? | **Yes.** 33 records, 33 unique `edge_id` |
| Every record maps to a real graph edge? | **Yes.** 0 ledger edges absent from the graph |
| Complement correct? | **Yes.** 45 live dependency edges − 33 = 12 that passed |
| Document, chunk, passage present? | **Yes.** 0 records with an empty passage, missing `chunk_id` or missing `document_ids` |
| Outcomes | 33 × `plausible_needs_human_review`; 0 in the other three categories |
| Priority split | high 12, low 21 |
| Both entities in one paragraph | 31 of 33 |

### Does the verifier match the Day 3 definition?

**Yes — verified.** `audit_dependency_bindings.py` reproduces
`GraphRetriever.verify_claim` by passing **both** endpoints' chunk texts to
`verify_binding`. The script documents the reconciliation inline: 9 pass on
the source side alone, 3 more once the target's chunks are included (= 12),
33 remain.

### What `verify_binding()` proves, and does not

**Proves:** both entity names occur in one sentence of a cited chunk.

**Does not prove:**
- that the *predicate* is correct — it never inspects `rel_type`;
- that the direction is correct;
- that the mention refers to the *same* entity, where the name is
  cross-type ambiguous;
- anything at all on failure. Measured on this graph, **33 of 45 fail, and
  some failures are correct relations** — `(Sales)-[PART_OF_SYSTEM]->(Redwood
  Inference)` is right, but the supporting sentence lists the teams without
  repeating the company name.

Alias handling: `aliases` are consulted in entity *resolution*
(`Q_SEARCH_ENTITIES`) but **not** in `verify_binding`, which matches raw
names only. Headings and bullets end a sentence unit via `_SENTENCE_SPLIT`,
which is why list-structured documents fail the check so often.

### Are any ledger outcomes too confident?

**No — if anything they are too cautious in one direction and not cautious
enough in another.**

- Too cautious: 21 low-priority edges with both entities in one paragraph are
  all recorded as needing human review, with no attempt to separate them.
- Not cautious enough: the ledger does not flag that **9 of the 12
  high-priority edges point at `Redwood Inference (Team)`** when the source
  sentence is about the *product*. That is a specific, actionable
  type-binding problem the ledger describes only as generic "cross-type
  ambiguity".

### The 12 high-priority edges — recommended inspection order

**FACT.** All 12 carry a cross-type ambiguity warning. Nine target
`Redwood Inference (Team)`.

**Inspect these three first** — a deployment tier or an API endpoint cannot
be *part of a Team*; the object is almost certainly bound to the wrong node
of an ambiguous name:

1. `Hosted (Service) -[PART_OF_SYSTEM]-> Redwood Inference (Team)`
   — source: "Hosted is an initial deployment SKU option for Redwood Inference"
2. `Dedicated (Service) -[PART_OF_SYSTEM]-> Redwood Inference (Team)`
3. `Redwood API (Service) -[PART_OF_SYSTEM]-> Redwood Inference (Team)`
   — **this edge is used by the project's flagship demo answer** (§8)

Then the four team-membership edges, where the relation is plausible but the
predicate is wrong (`MEMBER_OF` fits, `PART_OF_SYSTEM` does not):
`Customer Success`, `Product`, `SRE`, `Sales`, `Solutions Engineering`.

Then `Eng Infra` / `Eng Platform` / `Private Deployments -[DEPENDS_ON]->
Redwood`, where the source says only "Execution routing — Dedicated: route to
Eng Infra". Routing is not dependency, and the object `Redwood` is a
four-way ambiguous name.

### Can any edge be confirmed false?

**No — insufficient source evidence, in every case.** Three deterministic
checks that *could* have produced `confirmed_false_or_misbound` (inverted
fact triple, endpoint absent from all cited text, no recoverable text) fired
on **zero** edges. The remaining doubt is semantic, and the sources do not
contradict the claims; they merely fail to assert them.

**Classification of the 33:** 0 verified correct, 0 verified incorrect,
31 plausible but unverified, 2 insufficient source evidence (the two without
same-paragraph proximity: `Eng Infra` and `Eng Platform → Redwood`).

---

## 7. Content retrieval and per-question findings

### Mechanism — verified by reading the code

- `content_retrieval.py::parse_query` splits terms into **specific** and
  **generic** (`GENERIC_TOKENS` includes `runtime`, `service`, `system`,
  `project`, `team`). A generic-only query abstains.
- `GraphRetriever.term_weights` computes IDF as
  `log(1 + total_chunks / (1 + df))` in **one** bounded query.
- `_select_search_terms` takes the **top 3** terms by IDF, excluding terms
  with `df = 0`, and sanitises them for the index syntax.
- The query is `CALL db.idx.fulltext.queryNodes('Chunk', $search)` with
  terms joined by `|` (OR). The string is a **bound parameter**.
- `_rerank_by_idf` re-orders a pool of `4 × limit` candidates; generic terms
  contribute at 5% weight. Tie-break is index score then `chunk_id`, so
  ordering is deterministic — verified by
  `test_content_search_is_deterministic`.
- `select_passage` returns **whole sentences**, preserving negation.
  Every passage is checked with `passage in chunk_text`; a failure yields
  `status: incomplete` and an empty passage.
- Score semantics are stated on every item and explicitly disclaim being a
  probability.
- **The vector index is not used anywhere.** Verified by inspection.

### Per-question results — executed during this audit

"Key fact" = a distinctive token from the benchmark's own `gold_answer`
(e.g. `2000`/`10 minutes` for qst_0025, `400` for qst_0033, `422` for
qst_0074).

| Question | Expected doc retrieved | Key fact in any top-5 passage | Status |
| --- | --- | --- | --- |
| qst_0025 latency escalation threshold | **MISS** | no | partial |
| qst_0033 minimum audit log retention | **MISS** | no | partial |
| qst_0041 cross-region failover default | HIT | **no** | partial |
| qst_0074 invalid tool schema / HTTP status | HIT | yes | partial |
| qst_0089 three precision modes | HIT | yes | partial |
| qst_0125 autoscaling formula | HIT | yes | partial |
| qst_0189 installer provenance | HIT | yes | partial |
| qst_0232 deterministic JSON merging | **MISS** | yes* | partial |

\* `qst_0232` matched the generic token "merge" in a non-expected document.
Counting it as evidence would be generous.

**Document recall 5/8** — reproduces the reported figure exactly.
**Answer-bearing retrieval: 4/8** — requiring the expected document *and*
the gold fact inside that document's passage gives
`qst_0074`, `qst_0089`, `qst_0125`, `qst_0189`.

### Specific findings

- **qst_0041 is a false positive for the reported metric.** The expected
  document ranks 1, but the passage returned is the transcript header block
  (`"# Marketplace security review … Date: 2026-02-03 … Duration"`). The
  answer — "not enabled by default … unless the customer explicitly" — is
  not in it. Retrieval succeeded; evidence did not.
- **qst_0025 and qst_0033 return actively misleading passages.** qst_0025's
  top passage is about autoscaling variance controllers; qst_0033's is about
  P0/P1 incident severity. Neither relates to the question.
- **Nothing abstains.** All 8 report `partial`. `answer_status` is
  `abstained` only when zero chunks match lexically
  (`InvestigationService.investigate`), never when matches are irrelevant.
  The two complete misses therefore emit `source_supported` content claims
  saying the document "contains a passage matching this question".

**INFERENCE.** The metric in `reports/day4-evaluation.json` measures what it
says — document recall — but the surrounding narrative invites it to be read
as answer quality. It should not be.

---

## 8. Impact analysis: correctness and safety

### The path through the code — verified

`POST /investigations` → `InvestigationService.investigate` → `route()`
(deterministic cue lookup) → `_impact()` → `GraphRetriever.resolve` (exact
normalised match on name or alias; several matches ⇒ ambiguity, no choice) →
falls back to `link_entities` (closed vocabulary) → `impact_paths()` →
`_path_shape()` → `evidence.supports_impact()` → `_edge_passage()`.

Controls verified in code and by test:

| Control | Value |
| --- | --- |
| Traversable predicates | `DEPENDS_ON`, `PART_OF_SYSTEM`, `AFFECTS` only |
| Depth | default 2, hard cap 3 (`validate_hops`) |
| Results | default 25, max 100 |
| Path shapes eligible | `chain` only; `converging`/`diverging`/`mixed` downgraded |
| Ungrounded endpoint | blocks impact regardless of predicate |
| Cypher | 10 named queries; only `impact_paths` interpolates, and only a validated integer |

### Verified defect — edge evidence does not show the relationship

**FACT.** Across four impact questions, 15 edge-evidence items were examined:

| Passage contains | Count |
| --- | --- |
| **both** endpoint names | 9 |
| only **one** endpoint name | **6** |
| neither | 0 |

The six that show only one endpoint:

```
Redwood API       -[PART_OF_SYSTEM]-> Redwood Inference
SRE               -[PART_OF_SYSTEM]-> Redwood Inference
Dedicated         -[PART_OF_SYSTEM]-> Redwood Inference
Private           -[PART_OF_SYSTEM]-> Redwood Inference
Hosted            -[PART_OF_SYSTEM]-> Redwood Inference
Redwood Inference -[DEPENDS_ON]----> AWS Marketplace
```

**Cause.** `InvestigationService._edge_passage` builds
`positions = [lowered.find(n) for n in names if n.casefold() in lowered]` —
it proceeds when *any* one name is found, then returns a window around it.
The response then labels that window
`"supports": "A -[PRED]-> B"`.

Example: `Redwood Inference -[DEPENDS_ON]-> AWS Marketplace` cites the
document's *Summary* paragraph, which never mentions AWS Marketplace.

**INFERENCE.** This is the same class of error the whole evidence policy was
built to prevent — a plausible-looking citation that does not support the
claim — reintroduced at the presentation layer. The Day 4 test
`test_every_impact_edge_has_a_verbatim_source_passage` asserts the passage is
non-empty and verbatim; it does not assert relevance, so it passed.

### Second defect — evidence ids are not edge-specific

`ev_40b3a93af9ed9433` is attached to **two different edges**
(`Redwood API -[PART_OF_SYSTEM]-> Redwood Inference` and
`customer -[DEPENDS_ON]-> Redwood API`). The id is derived from
`(chunk_id, start, end)`, so two edges resolving to the same window collide.
For one of those two edges the passage is genuinely supporting; for the
other it is not.

### The flagship demo answer depends on a flagged edge

**FACT.** `What depends on Redwood API?` returns 3 distinct impact edges.
**1 of the 3 is in the flagged ledger** —
`Redwood API -[PART_OF_SYSTEM]-> Redwood Inference`, high priority, and the
hop on which the only 2-hop chain
(`Redwood API → Redwood Inference → AWS Marketplace`) depends.

### Known regressions still hold

`tests/integration/test_known_defects.py` — 18 tests, all passed during this
audit. `Cascade FG` remains ungrounded and cannot anchor impact;
`(Oncall SRE)-[OWNS]->(Redwood API)` remains excluded (OWNS is not a
dependency predicate); `Redwood Inference` does not resolve to a single
entity and `/ambiguities` reports 15 names.

### The strongest claim the system can safely make today

> *"`customer` depends on `Redwood API`. The source document
> `erb:confluence:dsid_9c8cb10d…` states: `Synthetic journey (happy path)
> passes end-to-end: <customer> -> Redwood API -> response < 1s.` This edge
> passed sentence-level binding verification. It has not been confirmed by a
> human reviewer."*

That is a **one-hop** claim, on one of the 12 verified edges, whose passage
contains both endpoints. **No multi-hop chain currently meets that bar**,
because every 2-hop chain available passes through
`Redwood API → Redwood Inference`, which is flagged and whose cited passage
does not mention `Redwood Inference`.

---

## 9. Tests — independently executed

All commands below were run during this audit.

| Command | Result | Exit |
| --- | --- | --- |
| `pytest tests/unit -q` | **243 passed** | 0 |
| `pytest tests/integration --require-graph -q` | **123 passed**, 0 skips | 0 |
| `pytest tests/integration/test_known_defects.py --require-graph -q` | 18 passed | 0 |
| `pytest tests/integration/test_idempotency.py --require-graph -q` | 5 passed | 0 |
| `FALKORDB_PORT=6399 pytest tests/unit -q` | **243 passed** → unit tests isolated | 0 |
| `FALKORDB_GRAPH_NAME=NoSuch… pytest tests/integration --require-graph` | 8 passed, **115 errors** | **1** |
| `FALKORDB_PORT=6399 pytest tests/integration --require-graph` | 7 passed, 1 failed, **115 errors** | **1** |

**Reconciles with the reports: yes**, 243 and 123 exactly.

**`--require-graph` is reliable: yes.** It converts absence into errors and
exit 1 rather than skips.

**Silent skips: none.** `-rs` reported 0 skipped in the normal run.

**Brittle count assertions: none.** Enforced by
`test_test_suite_contains_no_brittle_entity_count_assertions`, which scans
the integration suite for `assert … == <2+ digit literal>` outside HTTP
status checks.

**8 integration tests pass with no graph.** They are pure-logic or
graph-absence tests placed in integration files
(`test_health_reports_degraded_when_the_graph_is_missing`,
`test_survivor_selection_is_deterministic`,
`test_verifier_distinguishes_same_sentence_from_same_chunk`, and five
others). Not a defect; it does mean "123 integration tests" slightly
overstates graph-touching coverage.

**Day 4 end-to-end cases — real behaviour or helpers?** Three of the four go
through the HTTP layer with `TestClient`
(`test_impact_question_returns_a_chain_with_evidence_for_every_edge`,
`test_unanswerable_question_abstains`,
`test_ambiguous_entity_is_not_silently_resolved`). One calls the library
directly (`test_a_technical_content_question_returns_a_source_backed_passage`
uses `api.search_content`). So: **mostly real application behaviour**, with
one case one layer below the endpoint.

**Evaluation metrics** are computed from live retrieval output in
`scripts/evaluate_day4.py` — `check_evidence_integrity` re-queries each chunk
to confirm the passage is a substring. Nothing is hardcoded. But the metric
measures document recall, not answer correctness (§7).

---

## 10. Product-readiness matrix

| # | Capability | Classification | Evidence |
| --- | --- | --- | --- |
| 1 | Ingest a document | **Implemented and verified** | 30/30 ingested; idempotency tests pass; provenance 100% complete |
| 2 | Find a relevant source passage | **Implemented but weakly validated** | 5/8 document recall, but only 4/8 contain the answer; 2 of 8 return unrelated passages |
| 3 | Answer a technical question with evidence | **Partially implemented** | Returns passages with exact provenance; generates no answer, and does not check that the passage answers the question |
| 4 | Resolve an ambiguous entity safely | **Implemented and verified** | `Redwood Inference` returns 3 candidates and assesses no impact; 15 ambiguities reported; tested |
| 5 | Trace a multi-hop dependency path | **Implemented but weakly validated** | Chains are returned and shape-checked, but the only 2-hop chain routes through a flagged edge |
| 6 | Explain which source supports each relationship | **Partially implemented** | A verbatim passage is attached to every edge, but 6/15 do not mention both endpoints (§8) |
| 7 | Distinguish confirmed from unverified | **Implemented but weakly validated** | Four levels exist and are tested; in practice nothing reaches `source_supported` — every live claim is `extracted_not_verified` |
| 8 | Abstain when evidence is insufficient | **Partially implemented** | Abstains correctly on zero lexical matches and on ambiguity; never abstains on irrelevant matches — 8/8 benchmark questions returned `partial` |
| 9 | Produce a useful change-impact investigation | **Partially implemented** | Structure, caveats and limits are sound; the underlying edges are largely unverified |
| 10 | Demonstrate reliably in a demo | **Implemented but weakly validated** | Deterministic and fast, but the strongest honest claim is one hop (§8) |

---

## 11. Uncertainties and decisions required

| # | Question | What evidence says | Unknown | Why it matters | How to verify | Priority |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Use the chunk vector index for hybrid retrieval? | Index exists, 223/223 populated, `queryNodes` works | Whether it fixes qst_0025/0033/0041 | Those are paraphrase misses lexical search cannot reach | Run both retrievers over the 8 questions, compare answer-bearing hits | **P0** |
| 2 | Should every extracted dependency edge be traversable? | 33 of 45 unverified; the only 2-hop chain uses a flagged edge | Whether restricting to the 12 verified leaves any useful path | Decides whether impact answers are trustworthy or merely plausible | Re-run impact with traversal limited to the 12 verified edges; count surviving paths | **P0** |
| 3 | What should `source_supported` require? | Currently needs a human flag nothing sets; `verify_binding` passing is not enough | Whether "both endpoints in one sentence + predicate reviewed" is the right bar | Nothing is ever promoted, so the level is decorative | Review 10 edges by hand against the proposed bar | **P1** |
| 4 | How to handle same-name different-type entities? | 15 ambiguous names; 9 of the 12 high-priority edges bind to the wrong type | Whether to merge, re-type, or keep separate with a canonical pointer | Causes mis-bound objects in real impact answers | Hand-review the `Redwood Inference` trio against source | **P0** |
| 5 | Is answer generation evidence-grounded? | No answers are generated; passages are returned | — | The product currently retrieves, it does not answer | n/a — a scope decision | **P1** |
| 6 | Is the 30-document subset representative? | 4 of 9 source types; Slack (56% of corpus) absent | Whether Slack's conversational shape extracts differently | Affects any generalisation claim | Ingest ~10 Slack documents and compare extraction quality | **P2** |
| 7 | What is needed before a frontend? | API is stable, typed and tested | Whether to show unverified edges at all, and how | A UI that renders unverified edges as facts would undo the evidence policy | Decide the display contract for `extracted_not_verified` first | **P1** |
| 8 | Which claims are demo-safe? | §8 gives one verified one-hop claim | Whether a 2-hop chain can be made safe in time | Overclaiming in a demo is the main reputational risk | Fix the edge-passage defect, then re-check | **P0** |

**Trade-offs, stated separately from recommendations.**

*Item 2.* Restricting traversal to verified edges makes every impact claim
defensible but may leave almost no multi-hop paths — the verified 12 are
sparse. The alternative, keeping all edges with clear labelling, preserves
usefulness at the cost of requiring the reader to trust the labels.

*Item 4.* Merging ambiguous entities across types violates R3 and risks
fusing genuinely different things. Re-typing is safer but needs human
judgement per name. Doing nothing leaves mis-bound objects in answers.

**My recommendation, for you to accept or reject:** fix the edge-passage
defect first (it is a small, contained bug with an outsized effect on
trustworthiness), then decide item 2, then try the vector index. I would not
build a frontend until item 7 is settled.

---

## 12. Prioritised next steps

**P0 — before any demo or further feature work**

1. **Fix `_edge_passage` to require both endpoints** in the window, or
   relabel the field honestly (e.g. `"context_passage"` with
   `shows_relationship: false`). Currently the API asserts support it does
   not have. `scripts/investigation.py`, ~line 300.
2. **Make evidence ids edge-specific** — include the edge identity in the
   hash so two edges cannot share one id.
3. **Decide traversal policy** (item 2 above) and measure what survives.
4. **Hand-review the 3 type-binding edges** named in §6.

**P1 — soon**

5. Add an abstention rule for *irrelevant* matches: require at least one
   specific query term in the top passage before `partial`.
6. Prototype hybrid retrieval using the existing vector index and compare
   answer-bearing hits, not document recall.
7. Define and implement a reachable `source_supported` bar.
8. Correct the Day 4 report's "evidence on every edge" wording.

**P2 — later**

9. Ingest a Slack sample to test representativeness.
10. Settle the frontend display contract for unverified edges.

---

## 13. Commands and files inspected

**Commands executed** (all read-only except the test runs, which do not
mutate the graph):

```
git status --short ; git log --oneline ; git ls-files
python -m pytest tests/unit -q
python -m pytest tests/integration --require-graph -q
python -m pytest tests/integration/test_known_defects.py --require-graph -q
python -m pytest tests/integration/test_idempotency.py --require-graph -q
FALKORDB_PORT=6399 python -m pytest tests/unit -q
FALKORDB_GRAPH_NAME=NoSuchGraph__audit … python -m pytest tests/integration --require-graph
FALKORDB_PORT=6399 python -m pytest tests/integration --require-graph
```

Read-only Cypher issued through `GraphRetriever`/`falkordb` for: graph list,
node and edge counts, label counts, `CALL db.indexes()`,
`CALL db.idx.fulltext.queryNodes`, `CALL db.idx.vector.queryNodes`,
provenance completeness, direction probes, dependency-edge enumeration.

Python entry points exercised: `InvestigationService.investigate`,
`GraphRetriever.search_content`, `.resolve`, `.impact_paths`, `.one_hop`,
`.ambiguities`, `.verify_claim`, `evidence.supports_impact`.

**Files inspected:** `scripts/api.py`, `investigation.py`, `retrieval.py`,
`content_retrieval.py`, `evidence.py`, `entity_resolution.py`,
`audit_dependency_bindings.py`, `benchmark_adapter.py`, `app_config.py`,
`evaluate_day4.py`; `tests/conftest.py` and all 16 test modules;
`reports/dependency_binding_review.jsonl`, `reports/day4-evaluation.json`,
`reports/day1-smoke-test.md`, `day1-follow-up.md`, `day2-dataset-graph.md`,
`day3-retrieval.md`, `day3-addendum-criteria-8-11.md`,
`project-status.md`; `docs/day4-implementation-report.md`,
`evidence-policy.md`, `extraction-non-determinism.md`; `pytest.ini`,
`requirements-day1.txt`, `docker-compose.yml`, `.gitignore`.

---

## 14. Limitations of this audit

1. **Sampling.** Edge-evidence specificity was measured on 15 items from 4
   impact questions, not all 186 edges. The 6/15 figure is indicative, not a
   population rate.
2. **"Key fact" matching is lexical.** A passage could answer a question in
   different words and be scored as a miss by my own check — the same
   weakness I am criticising. The 4/8 figure is a lower bound.
3. **I did not hand-read all 33 flagged edges**, only the 12 high-priority
   ones and a sample of the others.
4. **Untested index paths.** `__Entity__.name`/`.description` FULLTEXT and
   the `__Entity__`/`RELATES` vector indexes were observed to exist but not
   exercised.
5. **One moment in time.** Extraction is non-deterministic; a rebuild would
   produce different entities and edges, and some specific findings here
   (e.g. which 12 edges are high-priority) would change.
6. **No judgement of gold-answer correctness.** I compared retrieved
   passages against the benchmark's `gold_answer`; I did not verify that the
   gold answers themselves are right.
7. **Not independently verified:** nothing in this report is marked so —
   every claim above was produced by a command run during this audit, or is
   labelled INFERENCE.

---

## What we have genuinely achieved, what we can trust, what is uncertain, and what to do next

**Genuinely achieved.** A reproducible ingestion pipeline with complete
provenance — every one of 319 entities traces to a document, every
relationship carries a sentence. A retrieval API with real safety
properties: no arbitrary Cypher, bounded traversal, ambiguity that refuses
to resolve itself, and an evidence policy that keeps 85 generic edges out of
impact claims. 366 tests that genuinely run, with unit tests provably
isolated and `--require-graph` provably failing. An honest 33-edge ledger
that classifies rather than flatters.

**What we can trust today.** The infrastructure and the guardrails. The
smoke graph is byte-identical. Provenance is complete and machine-checked.
Ambiguity handling, abstention-on-no-match, and the known-defect regressions
all behave as documented. Content retrieval reliably finds the right
document for roughly half the benchmark questions and never fabricates a
quote.

**What remains uncertain.** Whether the relationships mean what they say.
Only 12 of 45 dependency edges have sentence-level support; 9 of the 12
high-priority flagged edges appear to bind their object to the wrong node of
an ambiguous name; and 6 of 15 sampled edge passages do not mention both
endpoints, so the citation attached to an impact claim frequently does not
demonstrate it. Document recall of 5/8 drops to 4/8 once you require the
passage to contain the answer, and the system never abstains on an
irrelevant match.

**What to do next.** Fix the edge-passage defect — it is small, contained,
and it is the one place where the system currently asserts support it does
not have. Then decide whether impact traversal should be restricted to
verified edges, and hand-review the three type-binding edges. Only after
that is the vector index worth trying, and only after that is a frontend
worth starting. For a demo tomorrow, the safe claim is the one-hop
`customer → Redwood API` dependency with its quoted source line — not the
two-hop chain.
