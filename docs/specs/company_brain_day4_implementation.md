# Company Brain — Day 4 Implementation Plan

**Project:** Company Brain — FalkorDB Graph Hacks, Track 3  
**Date:** 2026-10-16  
**Goal:** Add auditable chunk-level text retrieval and combine it with conservative graph-native impact analysis.

## 1. Day 4 outcome

Day 3 established a conservative graph-retrieval API, entity-ambiguity reporting, provenance checks, and regression tests. Evaluation found only 2/8 expected benchmark documents, one possibly due to a generic `runtime` match. Day 4 should let the system answer both a technical-content question and a multi-hop impact question with auditable evidence through a stable backend contract.

Do not build a frontend today. Stabilize and test retrieval first.

## 2. Non-negotiable constraints

1. Inspect the repository, reports, test suite, and Git status before editing.
2. Preserve `CompanyBrainSmokeTest` byte-identically: 9 nodes, 12 edges, 1 document, 6 entities, 5 triples. Never rebuild, clear, or mutate it.
3. Use the actual schema: physical edges are `RELATES`; semantic predicate is `r.rel_type`. Provenance is `(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)`. Never query physical `:DEPENDS_ON`.
4. Use named, allowlisted, parameterized Cypher only. Never interpolate caller text into Cypher or accept arbitrary query text.
5. Treat `RELATED_TO`, same-chunk co-occurrence, and sentence co-occurrence as insufficient by themselves to prove dependency.
6. Do not bulk-delete or promote edges because a verifier failed. A failed heuristic is a review flag, not proof an edge is false.
7. Do not merge entities across types without source evidence; preserve `/ambiguities`.
8. Keep `.env` ignored and `.env.example` secret-free.
9. No Kafka, Redis, Kubernetes, multi-agent orchestration, live connectors, production SSO, or cloud deployment.
10. Do not report a test as passing unless it actually ran and passed. Keep `--require-graph` behavior.
11. Stop for review when the criteria below are met.

## 3. Day 3 baseline to verify

Treat these as reported values; rerun commands and record differences instead of hardcoding counts:
- 207 unit tests passed.
- 101 integration tests passed with `--require-graph`, no skips/failures reported.
- 6/6 behavior cases passed.
- Document recall 2/8; one hit may be a generic `runtime` match.
- Of 45 dependency-predicate edges audited, 12 passed `supports_binding` and 33 were flagged `entities_not_co_located`.
- 85 `RELATED_TO` edges were inspected; none matched dependency vocabulary.
- `/ambiguities` reported 15 cross-type ambiguous names.

Confirm actual paths before editing. Likely files include `scripts/retrieval.py`, `scripts/api.py`, tests under `tests/unit` and `tests/integration`, `docs/extraction-non-determinism.md`, and Day 3 reports.

## 4. Workstream A — chunk-level content retrieval

### A1. Inspect storage
- Confirm how `Chunk` nodes are represented, their stable IDs, whether text is stored on graph nodes, and how `Document` connects to `Chunk`.
- Inspect indexes and current query patterns.
- Do not assume `Document` contains loader metadata; Day 1 documents were reported to have only `id`, `path`, and `content_hash`.
- Document schema differences rather than guessing.

### A2. Implement the smallest viable retrieval mechanism
- Prefer an existing full-text index if available.
- Otherwise implement a bounded, parameterized lexical fallback over stored chunk text; do not fetch the whole graph into Python.
- Embedding retrieval is optional only if already configured and can be validated quickly.
- Return chunk ID, document ID/path, exact matched passage or faithful bounded excerpt, method, rank/score, and source locator where available.
- Define score/rank semantics clearly; do not call a relevance score a calibrated probability.
- Common terms such as `runtime`, `service`, `system`, `project`, and `team` must not be sufficient alone to establish relevance.
- Preserve negation and qualifiers such as “not”, “only”, “unless”, “proposed”, and “may”.
- Add tests for empty query, overlong query, no results, result caps, deterministic tie-breaking where practical, and parameterization.

### A3. Evidence schema
Each content evidence item should contain:
- `evidence_id`;
- `document_id` and document path/name;
- `chunk_id`;
- exact source passage or bounded excerpt;
- match method and rank/score semantics;
- source locator (heading/page/URL/line) if available;
- evidence status and limitations.

Never invent a quote. If the source passage cannot be recovered exactly, mark the evidence incomplete.

## 5. Workstream B — combine content retrieval with graph traversal

Keep the two retrieval paths separate and composable:
- **Content mode:** retrieve source passages first; a content answer does not require a graph path.
- **Impact mode:** resolve the target entity, traverse allowed semantic predicates, and fetch the source passage for every edge.
- **Auto/mixed mode:** use a deterministic, explainable router and combine evidence without losing provenance.

Allowed strong-impact semantic types remain `DEPENDS_ON`, `PART_OF_SYSTEM`, and `AFFECTS`, stored on physical `RELATES` edges in `r.rel_type`. `OWNS`, `MEMBER_OF`, `INVOLVES`, and `RELATED_TO` are not dependency proof.

Preserve Day 3 path-shape classification: only chain-shaped paths may be described as linear impact chains. Sibling/converging/diverging/mixed paths must not be narrated as a chain. Keep default depth 2, max 3; default results 25, max 100 unless tests demonstrate a justified change.

Each atomic claim must cite one or more evidence IDs. Claims without direct evidence must be labelled as inference/hypothesis or omitted. Use explicit statuses such as `source_supported`, `extracted_not_verified`, `weak_contextual`, `inferred_hypothesis`, and `abstained`.

## 6. Workstream C — investigate the 33 flagged dependency edges

The 33 edges failed a same-sentence co-location heuristic. That does not prove they are false; valid relations can be missed due to aliases, pronouns, headings, or references across sentences.

For every flagged edge:
1. Export a stable review record with subject ID/name/type, semantic predicate, object ID/name/type, direction, source document, chunk, original passage, source locator, and current verifier status.
2. Check whether the source actually asserts that exact subject–predicate–object relation in the correct direction.
3. Check aliases and cross-type ambiguity; do not silently merge entities.
4. Check whether the extraction confused separate bullets, clauses, headings, or entities co-occurring in one chunk.
5. Assign exactly one outcome:
   - `confirmed_source_supported`
   - `confirmed_false_or_misbound`
   - `plausible_needs_human_review`
   - `unverifiable_missing_source`
6. Include rationale, exact supporting/contradicting passage, proposed action, and whether human review remains necessary.
7. Correct only source-proven errors, and make corrections reversible. Preserve the original extraction/provenance. If the schema cannot safely quarantine an edge, record a proposed correction rather than inventing a migration.
8. A verifier pass must not automatically promote an edge to source-supported. Improve the verifier only for deterministic, tested patterns that do not increase false positives.
9. Re-run wrong-target, `Cascade FG` groundedness, `supports_impact()`, provenance, and impact exclusion tests.

**The goal is not to make all 33 pass. The goal is to classify them honestly and correct only what evidence proves wrong.**

## 7. Workstream D — API contract

Preserve existing endpoints:
- `GET /health`
- `GET /entities/search?q=&type=&limit=`
- `POST /investigations/impact`
- `GET /ambiguities`

Prefer a shared internal investigation service. If compatible, add `POST /investigations` with:
- request: `question`, optional `mode` (`content`, `impact`, `auto`), optional `entity`, bounded `max_results`;
- response: `question`, `mode_used`, `answer_status` (`answered`, `partial`, `abstained`), `summary`, `content_evidence`, `impact_paths`, `claims`, `limitations`, and `retrieval_metadata`.

Every claim must cite evidence IDs. Do not break current clients to add a new endpoint; if needed, add a content endpoint and share the service internally. Validate inputs and response shape.

## 8. Workstream E — tests and evaluation

Add tests for:
- exact document/chunk provenance for every content result;
- a technical-content question retrieves a relevant passage rather than only a generic entity match;
- generic-only matches do not dominate;
- content answers work without graph paths;
- impact results use only allowlisted semantic types;
- every impact edge has source provenance;
- ungrounded endpoints (including `Cascade FG`) cannot support impact;
- wrong-target binding remains rejected;
- sibling paths are not described as chains;
- ambiguous cross-type entities are not merged;
- no-result questions abstain;
- input limits and parameterization;
- `CompanyBrainSmokeTest` remains unchanged;
- missing graph causes integration failure under `--require-graph`.

Avoid brittle exact entity/edge-count assertions; test invariants and behavior.

Evaluate the existing 8 benchmark questions plus at least one technical-content question, one multi-hop impact question, one deliberately unanswerable question, and one ambiguous-entity question. Record expected/retrieved docs and chunks where known, evidence completeness, support status, correct abstention, unsupported-claim count, and limitations.

Report separately:
- document recall;
- chunk/passage recall;
- behavior-test pass rate;
- evidence integrity;
- unsupported-claim count;
- correct-abstention rate.

Do not call behavior-test pass rate answer accuracy. Do not rely only on an LLM judge. Do not lower evidence standards just to improve recall.

## 9. Suggested implementation sequence

1. Inspect Git status, commits, reports, tests, schema, and API contracts.
2. Run baseline tests and save outputs.
3. Implement and test chunk retrieval with provenance.
4. Add generic-match filtering and retrieval edge-case tests.
5. Compose content retrieval and graph traversal in a shared service.
6. Add/extend API compatibly.
7. Create the 33-edge review ledger and classify only what source evidence supports.
8. Add end-to-end tests for a content question, impact question, abstention, wrong-target case, and ambiguous entity.
9. Run all tests and the existing evaluation.
10. Recheck smoke graph, idempotency, `.env`, Git, and query safety.
11. Update reports with actual numbers, examples, failures, and exact commands.
12. Stop for review.

## 10. Required deliverables

- `docs/day4-implementation-report.md` or the established report location, including changes, actual schema, exact commands/exit codes, test totals, audit outcomes, evaluation table, recall, evidence integrity, and limitations.
- Machine-readable ledger with one record per flagged edge, e.g. `reports/dependency_binding_review.jsonl`.
- Tests for retrieval, provenance, graph impact, abstention, and preserved regressions.
- Updated API request/response examples and evaluation output.
- No frontend unless separately approved.

## 11. Acceptance criteria

- [ ] All unit tests pass.
- [ ] All integration tests pass with `--require-graph`, no silent skips.
- [ ] At least one technical-content question returns a source-backed chunk passage.
- [ ] At least one multi-hop impact question returns a valid chain with evidence for every edge.
- [ ] At least one unanswerable question correctly abstains.
- [ ] No unsupported claim in tested cases.
- [ ] Every claim has evidence IDs and provenance, or is explicitly labelled as a hypothesis.
- [ ] Wrong-target and `Cascade FG` tests still pass.
- [ ] All 33 flagged edges have ledger entries; no automatic bulk promotion/deletion.
- [ ] Day 1 smoke graph remains byte-identical.
- [ ] `.env` ignored; no secrets tracked.
- [ ] Evaluation honestly reports failures and limitations.

**Definition of done:** one technical-content answer and one multi-hop impact answer are auditable end-to-end; unsupported questions abstain; the 33 flagged edges are transparently classified; only source-proven errors are corrected; uncertainty remains visible. Stop for review.
