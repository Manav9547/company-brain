# Claude Code Prompt — Day 4 Company Brain + 33-Edge Dependency Audit

You are working in the existing Company Brain repository for the FalkorDB Graph Hacks hackathon. Implement Day 4 carefully, especially the audit of the 33 dependency-predicate edges that failed the sentence-level binding verifier.

## 1. Inspect before editing
- Run `git status --short`, inspect recent commits, current reports, source, and tests.
- Read the Day 3 retrieval report and addendum, including the verifier behavior and extraction non-determinism notes.
- Confirm the actual graph schema and current API contracts.
- Run existing unit and integration tests before changes; save baseline output.
- If expected files are missing, search the repo and report the actual paths. Do not invent paths or silently skip work.

## 2. Critical constraints
- Physical relationship type is `RELATES`; semantic predicate is `r.rel_type`.
- Provenance pattern: `(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)`.
- Never query physical `:DEPENDS_ON`.
- Use named, allowlisted, parameterized Cypher only. Never interpolate user text into query strings.
- Preserve endpoints: `GET /health`, `GET /entities/search`, `POST /investigations/impact`, and `GET /ambiguities`.
- Strong impact predicates are only `DEPENDS_ON`, `PART_OF_SYSTEM`, and `AFFECTS`; `OWNS`, `MEMBER_OF`, `INVOLVES`, and `RELATED_TO` are not dependency proof.
- Never merge entities across types without source evidence.
- Never bulk-delete or promote edges because a verifier failed.
- Keep `.env` ignored and `.env.example` secret-free.
- Do not mutate, rebuild, clear, or alter `CompanyBrainSmokeTest`. Preserve its baseline: 9 nodes, 12 edges, 1 document, 6 entities, 5 triples.
- No frontend, Kafka, Redis, Kubernetes, live connectors, multi-agent orchestration, or cloud deployment.
- If graph access is unavailable, do not claim graph integration tests passed. Use `--require-graph` and report the blocker.

## 3. Part A — audit all 33 flagged dependency edges

Day 3 reported 45 dependency-predicate edges checked: 12 passed `supports_binding`; 33 were flagged `entities_not_co_located`. This is a heuristic failure, not proof the edge is false. The objective is to classify the 33 honestly and correct only errors demonstrated by source evidence.

### Create a complete machine-readable review ledger
Use the repository's existing convention if present; otherwise create `reports/dependency_binding_review.jsonl`. Include exactly one record for each of the 33 flagged edges, with:
- stable edge identity, source and target entity IDs;
- subject/object display names and types;
- semantic predicate and direction;
- document ID/path and chunk ID;
- exact source passage or faithful bounded excerpt;
- source locator if available;
- aliases/type-ambiguity warnings considered;
- verifier outcome;
- manual-review outcome;
- rationale, proposed action, and whether human review remains required.

Allowed outcomes:
- `confirmed_source_supported`
- `confirmed_false_or_misbound`
- `plausible_needs_human_review`
- `unverifiable_missing_source`

Never manufacture source text. If original evidence cannot be recovered, use `unverifiable_missing_source`.

### Review each relation semantically
For each edge, determine:
- Does the source assert this exact subject–predicate–object relationship?
- Is direction correct?
- Are names aliases, or distinct entities/types?
- Did extraction confuse separate bullets, clauses, headings, or entities in the same chunk?
- Does a pronoun/alias in adjacent sentences create a defensible explicit relation?
- Does the source contradict the edge?
- Is the predicate truly impact-relevant?

Same-sentence co-location can support confidence but is not proof by itself. Same-chunk co-occurrence is not proof. A verifier pass must not automatically promote an edge to `source_supported`.

### Correct only confirmed errors
- If the source proves an edge is false/misbound, make the smallest reversible correction supported by the current model, preferably quarantine/inactive status if already supported.
- Preserve the original extraction record and provenance.
- If the schema cannot safely represent quarantine, record the proposed correction and required migration; do not silently invent schema.
- Improve the verifier only for deterministic, tested patterns that do not introduce false positives.
- Otherwise leave the edge flagged for human review.
- Re-run wrong-target, `Cascade FG` groundedness, `supports_impact()`, provenance, and impact-exclusion tests.

Report counts across all four outcomes, with example edge IDs and concise rationale. Separate confirmed corrections, verified but conservative cases, unresolved cases, and missing-source cases. Do not force all 33 to pass.

## 4. Part B — add chunk-level content retrieval

Day 3 evaluation reported 2/8 expected documents retrieved, one possibly due to generic `runtime`. Inspect chunk schema/storage first. Then:
- Prefer an existing full-text index if present; otherwise add a bounded parameterized lexical fallback over stored chunk text.
- Do not fetch the whole graph into Python or add a new vector database.
- Return exact chunk/document provenance, passage, method, rank/score semantics, and locator where available.
- Prevent generic tokens like `runtime`, `service`, `system`, `project`, and `team` from alone making a result appear relevant.
- Preserve negation and qualifiers.
- Test empty/long queries, no results, limits, parameterization, provenance, and generic-only matches.
- Abstain rather than invent an answer without supporting text.

## 5. Part C — compose text and graph retrieval

Build on current retrieval/API code rather than duplicating it:
- Content questions use chunk retrieval first and can answer without graph paths.
- Impact questions use entity resolution, allowlisted graph traversal, and source passages for each edge.
- Mixed questions may use both through a simple deterministic, explainable router—not a multi-agent system.
- Preserve path-shape logic: only valid chain-shaped paths may be narrated as linear chains.
- Keep default traversal depth 2, max 3; default result count 25, max 100 unless tests justify a change.
- Every atomic claim must reference evidence IDs. Uncited claims must be labelled as hypotheses or omitted.
- Keep evidence levels explicit: source-supported, extracted-not-verified, weak-contextual, inferred/hypothesis, abstained.
- Preserve existing endpoints; add a shared service and optional unified endpoint only if backward-compatible.

## 6. Part D — tests and evaluation

Use the existing 8 benchmark questions plus at least one technical-content question, one multi-hop impact question, one unanswerable question, and one ambiguous-entity question.

Record expected/retrieved docs and chunks where known, evidence completeness, support status, correct abstention, unsupported-claim count, and limitations. Report document recall, chunk/passage recall, behavior-test pass rate, evidence integrity, unsupported-claim count, and correct-abstention rate separately. Do not call behavior-test pass rate answer accuracy and do not rely solely on an LLM judge.

Required end-to-end cases:
1. A technical-content question returns a source-backed chunk.
2. An impact question returns a valid chain with provenance for every edge.
3. An unsupported question abstains.
4. The known wrong-target edge is rejected.
5. `Cascade FG` cannot support impact even if a hypothetical `DEPENDS_ON` predicate is used.
6. Cross-type ambiguity is not silently merged.

Avoid brittle exact graph-count assertions. Test invariants and behavior.

## 7. Completion checks

Run and report actual output and exit code for:
- `python -m pytest tests\unit -q`
- `python -m pytest tests\integration --require-graph`
- the existing evaluation command (discover it; do not invent it)
- new focused tests.

Then verify:
- `CompanyBrainSmokeTest` remains byte-identical;
- re-ingestion/idempotency tests pass;
- `.env` remains ignored and no secrets are tracked;
- no physical `:DEPENDS_ON` query was added;
- no arbitrary Cypher execution path exists;
- no bulk deletion or automatic promotion of the 33 edges occurred.

Update the Day 4 report with actual changes, exact commands, test totals, audit outcome counts, evidence-backed examples, evaluation results, failures, and remaining risks. Fix stale Day 3 counts only when verified; never guess.

## 8. Stop and report
Do not start a frontend or Day 5 work. Summarize:
1. files changed;
2. outcomes for all 33 edges;
3. confirmed corrections and their source evidence;
4. cases requiring human review;
5. content and impact evaluation results;
6. exact tests and results;
7. smoke graph, secrets, and idempotency checks;
8. limitations and next decision required.

If time is limited, prioritize an honest review ledger and one tested content plus one tested impact path over broad refactoring. Do not conceal incomplete work.
