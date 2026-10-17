# Company Brain — project status

**As of:** 2026-10-16, end of Day 4
**Visual version with architecture diagrams:** https://claude.ai/artifact/PstMWg9SHLdWB8ZfjBrmq8

Every figure below was produced by running the code on the date above.

---

## 1. Where we are

| | |
| --- | --- |
| Tests | **366 passing** — 243 unit, 123 integration, exit 0 both |
| Repository | 5 commits, 68 files tracked, working tree clean |
| Code | ~6,700 lines of scripts, ~3,500 lines of tests |
| Benchmark graph | 573 nodes, 1,752 edges, 30 documents, 223 chunks, 319 entities |
| Smoke graph | 9 nodes, 12 edges, 1 document, 6 entities — frozen, byte-identical |
| Document recall | **5/8**, all at rank 1 (was 2/8 on Day 3) |
| Dependency edges with sentence-level support | **12 of 45**; the other 33 are classified and queued |

Day 1 proved the stack works. Day 2 filled the graph with real benchmark
data. Day 3 built an evidence-graded API. Day 4 added content retrieval
and audited the flagged edges. Nothing is mocked and no test is skipped.

---

## 2. Architecture

```text
EnterpriseRAG-Bench (511,962 docs, MIT)
  read by HTTP range — footer + 2 id columns only, corpus never downloaded
        |
        v
  select_benchmark_subset  ->  manifest.json (30 docs, 4 source types)
        |
        v
  benchmark_adapter  ->  GraphRAG SDK 1.4.0  <->  Gemini 3.5-flash-lite
    namespaces ids         update(if_missing)      + embedding-001 (dim 256)
    erb:{source}:{id}      + finalize()            external, billable
        |
        v
  FalkorDB 4.22.1 · localhost:6379 · FULLTEXT index on Chunk.text
    ├── CompanyBrainSmokeTest    frozen regression fixture, never mutated
    └── CompanyBrainBenchmark    the working graph
         (Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
         (:__Entity__)-[:RELATES]->(:__Entity__)
         semantic predicate in r.rel_type — no physical :DEPENDS_ON exists
        |
        v
  content_retrieval      graph retrieval         evidence policy
  FULLTEXT + IDF         10 named queries        4 levels, groundedness,
  top-3 terms            hops<=3, results<=100   path shape, predicate allowlist
  verbatim passages      no caller text in Cypher
        |                       |                       |
        +-----------------------+-----------------------+
                                v
                      investigation service
                  content · impact · auto (deterministic router)
          every claim cites evidence ids, or is labelled a hypothesis
                                v
   GET /health   GET /entities/search   GET /ambiguities   GET /content/search
   POST /investigations/impact          POST /investigations
```

### Semantic relationship distribution

`RELATED_TO` 85 · `PART_OF_SYSTEM` 29 · `INVOLVES` 26 · `MEMBER_OF` 23 ·
`DEPENDS_ON` 11 · `OWNS` 7 · `AFFECTS` 5

Only `DEPENDS_ON`, `PART_OF_SYSTEM` and `AFFECTS` may support an impact
claim.

---

## 3. How an edge earns the right to be called impact

Seven gates. Failing any one routes the edge to a weaker status; none
removes it from the graph.

| # | Gate | Failure outcome |
| --- | --- | --- |
| 1 | carries a `fact` string | `unverifiable` |
| 2 | reaches a source `Document` | `unverifiable` |
| 3 | predicate is not `RELATED_TO` | `weak_contextual` |
| 4 | fact is not mere collaboration/speech/co-occurrence | `weak_contextual` |
| 5 | predicate is `DEPENDS_ON`, `PART_OF_SYSTEM` or `AFFECTS` | context only |
| 6 | both endpoint entities are grounded | context only |
| 7 | path shape is a `chain`, not siblings | context only |
| — | all seven pass | **impact candidate**, `extracted_not_verified` |

`source_supported` is never granted automatically. Only a human reviewer
sets it.

Where the gates came from:

- **3 and 4** — all 85 `RELATED_TO` facts were read and matched against
  dependency vocabulary. None matched. They describe collaboration
  ("work together"), speech ("inquires about") or co-occurrence ("can be
  part of a ticket").
- **6** — closed a latent bug. An entity the model invented
  (`Cascade FG`) could otherwise have anchored an impact claim; it was
  harmless only because its edges happened to be `MEMBER_OF`.
- **7** — undirected traversal reported siblings under a shared parent
  as dependency chains. On one real query it discarded 8 of 12 false
  positives.

---

## 4. Per-day outcomes

| Day | Result | What it cost |
| --- | --- | --- |
| 1 | End-to-end proof passed | 7 blockers, including a source-only `hnswlib` needing an MSVC toolchain, and an ontology attribute named `name` that silently deleted every entity |
| 2 | 30/30 documents, 100% entity→document traceability | Guessed ontology patterns silently pruned all but 6 of several hundred relationships |
| 3 | Merges applied, evidence policy, 4 endpoints | Document recall only 2/8 — the graph holds organisational entities, not document content |
| 4 | Recall 5/8 at rank 1, ledger complete, 4/4 required cases | 3 remaining misses are paraphrase failures |

---

## 5. Commands

```powershell
# Tests
python -m pytest tests\unit -q                        # 243 passed, exit 0
python -m pytest tests\integration --require-graph    # 123 passed, exit 0

# Evaluation
python scripts\evaluate_day4.py --json reports\day4-evaluation.json
python scripts\evaluate_questions.py                  # Day 3 behaviour cases

# Audit
python scripts\audit_dependency_bindings.py           # 33 ledger records

# Inspection (read-only)
python scripts\show_schema.py
python scripts\inspect_benchmark_graph.py --paths
python scripts\entity_resolution.py

# API
python -m uvicorn scripts.api:app --port 8000
```

Ingestion is idempotent: a re-run without `--reset` short-circuits on the
stored content hash and changes nothing.

---

## 6. Known problems, stated plainly

1. **Only 12 of 45 dependency edges have sentence-level source support.**
   The other 33 are in `reports/dependency_binding_review.jsonl`, each
   with a passage, a rationale and a review priority. None was promoted
   or deleted. Mitigating detail: **31 of the 33 have both entities in
   the same paragraph**, so the sentence rule is stricter than the
   evidence warrants and the headline overstates the damage.
2. **Three benchmark questions still miss**, all paraphrase failures.
   One asks for "minimum audit log retention" where the source says
   "need audit logs retained for 400 days".
3. **Relationship objects are sometimes mis-bound.** A Day 2 audit found
   1 of 3 sampled edges pointing at the wrong target while carrying a
   plausible sentence. That finding is the reason the evidence policy
   exists.
4. **15 entity names are cross-type ambiguous.** `Redwood` alone is a
   Customer, Project, Service and Team. Preserved deliberately.
5. **Four source types of nine.** No Jira, Linear or Slack; Slack alone
   is 56% of the corpus.
6. **Nothing judges whether a retrieved passage answers the question.**
   Recall measures retrieval, not correctness. No LLM judge is used.
7. **Extraction is non-deterministic**, so tests assert invariants and
   never exact counts. See `docs/extraction-non-determinism.md`.

---

## 7. The next decision

FalkorDB already holds a **vector index on `Chunk.embedding`**, populated
during ingestion and currently unused. Semantic retrieval over it would
likely close the three paraphrase misses and needs no new
infrastructure — the vectors are already in the database.

Alternatives, in rough order of value:

1. Review the 12 high-priority flagged edges.
2. Resolve the `Redwood Inference` three-way ambiguity by hand.
3. Ingest Jira and Linear (~500 MB sequential transfer) if work-item
   impact matters.
4. Frontend — explicitly out of scope so far.

---

## 8. Report index

| Report | Covers |
| --- | --- |
| `reports/day1-smoke-test.md` | Day 1 end-to-end proof, 7 blockers |
| `reports/day1-follow-up.md` | Ontology guard, schema correction |
| `reports/day2-dataset-graph.md` | Dataset inspection, adapter, 30-document pilot |
| `reports/day3-retrieval.md` | Merges, evidence policy, API, evaluation |
| `reports/day3-addendum-criteria-8-11.md` | Binding verification, groundedness, ambiguity |
| `docs/day4-implementation-report.md` | Content retrieval, the 33-edge audit |
| `docs/evidence-policy.md` | The policy itself |
| `docs/extraction-non-determinism.md` | What varies, and how tests cope |
| `reports/dependency_binding_review.jsonl` | One record per flagged edge |
