# Company Brain — Phase F Implementation Plan
## Hybrid Retrieval, Evidence Evaluation, and High-Risk Relationship Review

**Goal:** Improve answer-bearing retrieval while keeping impact-analysis claims honest. This phase builds on the completed P0 evidence-integrity work. Retrieval success and endpoint co-occurrence are not proof that a graph relationship is semantically correct.

**Scope:** Implement and evaluate vector/hybrid content retrieval using the existing FalkorDB `Chunk.embedding` index, manually review the three high-risk Redwood entity bindings, and make impact-response trust semantics explicit. Do not build a frontend or ingest more documents in this phase.

**Starting assumptions from the latest report — verify before editing**
- Benchmark graph: 30 documents, 223 chunks, 319 entities, 186 `RELATES` edges.
- `Chunk.embedding` is populated for 223/223 chunks and its vector index is usable.
- P0 test baseline: 270 unit tests and 136 integration tests.
- Eight-question evaluation: document recall 5/8, answer-bearing evidence 4/8.
- Conservative endpoint-binding filtering reduces measured paths from 17 to 5, but endpoint co-occurrence does not prove predicate or direction.
- Frozen smoke graph: 9 nodes, 12 edges, 1 document, 6 entities, 5 triples.
- Three high-risk edges are recorded in `reports/entity_binding_reviews.jsonl`; no edge has been promoted, deleted or rewritten.

Verify these assumptions against the current repository and live graph. If they differ, stop and explain before proceeding.

## 1. Non-negotiable rules

1. Do not mutate `CompanyBrainSmokeTest`.
2. Do not re-ingest the corpus or run broad graph reset/delete commands.
3. Do not merge, re-point, delete or promote a relationship automatically.
4. Do not call an edge `source_supported` solely because both endpoint names appear in a sentence.
5. Do not treat vector similarity as a probability or proof that a passage answers the question.
6. Keep retrieval evaluation separate from impact-edge verification.
7. Preserve the lexical retriever as a baseline and fallback.
8. Use parameterized, allowlisted graph queries only; never accept arbitrary Cypher.
9. Never expose secrets in logs, reports, prompts or tracked files. Keep `.env` ignored.
10. Keep API behavior backward-compatible unless a response change is necessary and documented.
11. Separate measured facts, inferences and human-review decisions.
12. No frontend, new connectors, bulk ingestion or unrelated refactoring.

## 2. Phase A — Establish the baseline

Before changes:
- Capture `git status --short`, branch, latest commits and diff.
- Confirm active benchmark graph and paired ontology graph.
- Verify graph counts, `Chunk.embedding` population, vector index availability and retrieval endpoints.
- Confirm the smoke graph matches `(9, 12, 1, 6, 5)`.
- Run:
  - `python -m pytest tests\unit -q`
  - `python -m pytest tests\integration --require-graph -q`
  - `python scripts\evaluate_evidence_integrity.py --json reports\evidence-integrity-evaluation.json`
- Preserve existing outputs; write phase-specific baselines.
- Review `reports/entity_binding_reviews.jsonl`, the impact-policy comparison and the P0 report.

**Stop condition:** If the vector index is missing, unpopulated or incompatible with stored embeddings, do not silently rebuild the graph. Diagnose and report options first.

## 3. Phase B — Implement vector retrieval behind an explicit mode

Inspect `scripts/content_retrieval.py`, graph query wrappers, config and index definitions.

### B1. Preserve lexical retrieval
- Keep existing lexical behavior accessible as `lexical`.
- Add validated modes such as `lexical`, `vector`, and `hybrid`.
- Keep `lexical` as the default until evaluation supports changing it and that change is approved.
- Validate query text, result limits and mode values at the API/service boundary.
- Never allow caller-supplied Cypher or index names.

### B2. Vector query
- Use the existing `Chunk.embedding` vector index through a named, parameterized query.
- Generate the query embedding with the same configured model and dimensionality as stored chunk embeddings; verify compatibility.
- Bound and validate top-k.
- Return stable evidence fields: chunk ID, document ID/title when available, exact passage, source locator and explicit score semantics.
- Ensure excerpts are exact substrings of the cited chunk.
- Surface failures or use an explicitly documented and tested fallback; do not silently label lexical results as vector results.
- Never treat similarity as calibrated confidence.

### B3. Hybrid retrieval
Implement a deterministic, documented fusion of lexical and vector candidate lists. Prefer rank-based fusion (e.g. reciprocal-rank fusion) over combining incomparable raw scores.

Requirements:
- Deduplicate by stable chunk ID.
- Preserve each retriever's rank/score for diagnostics.
- Use stable tie-breaking and bounded candidate/result counts.
- Do not let generic terms alone establish relevance.
- Expose retrieval mode and score semantics in diagnostics.
- Keep relevance/abstention policy separate from candidate generation/ranking.

### B4. Tests
Cover:
1. Query embedding dimension matches configured/stored dimension.
2. Invalid modes are rejected.
3. Vector query uses a parameterized named query.
4. Top-k/result limits are bounded.
5. Vector results preserve provenance.
6. Excerpts are exact source substrings.
7. Duplicate chunks across lexical/vector lists are fused once.
8. Fusion ordering is deterministic, including ties.
9. Lexical mode remains compatible with baseline.
10. Vector failure is surfaced or falls back only per explicit tested policy.
11. Generic-only queries do not become answer-bearing merely because they return vector neighbors.
12. Secrets and embeddings are not logged.

**Acceptance criteria:** lexical baseline remains available; vector/hybrid modes are explicitly selectable; embedding dimensions match; provenance and exact-quote guarantees remain; scores are not probabilities; no graph rebuild or ingestion is needed.

## 4. Phase C — Evaluate retrieval honestly

Run all three modes on these same eight questions:
- `qst_0025`
- `qst_0033`
- `qst_0041`
- `qst_0074`
- `qst_0089`
- `qst_0125`
- `qst_0189`
- `qst_0232`

Write new phase-specific artifacts; do not overwrite Day 4 or P0 reports.

Required table:

| Question | Mode | Expected doc retrieved | Relevant passage | Gold fact supported | Quote integrity | Appropriate abstention | Latency | Notes |
|---|---|---|---|---|---|---|---|---|

Measure separately: document recall, passage relevance, answer-bearing evidence, quote integrity, abstention quality, latency, deterministic ordering and per-mode failure rate.

Manually inspect disagreements between lexical and vector/hybrid modes. Do not rely only on lexical gold-answer token matching; it can miss paraphrases. Topical relevance without the requested fact is not answer-bearing. Keep `qst_0041` visible unless the passage genuinely contains the failover answer. For `qst_0033`, distinguish discussion of audit-log retention from evidence for the exact 400-day requirement.

**Decision gate:** Do not change the default based on document recall alone. Consider hybrid as default only if answer-bearing evidence improves without worsening false positives or abstention. If inconclusive, keep lexical as default and document uncertainty.

## 5. Phase D — Review the three high-risk Redwood bindings

Review original source documents and ledger entries for:
1. `Hosted (Service) → Redwood Inference (Team)`
2. `Dedicated (Service) → Redwood Inference (Team)`
3. `Redwood API (Service) → Redwood Inference (Team)`

For each edge, separately assess:
- exact source text supporting the source entity;
- exact text supporting the target entity;
- whether the source means a product, team, customer or another same-name entity;
- whether the source asserts the predicate;
- whether direction is correct;
- whether evidence distinguishes the intended entity from other types;
- reviewer outcome and remaining uncertainty.

Use explicit outcomes such as:
- `confirmed_source_supported` — only if predicate, direction and entity identities are directly supported under a documented review policy;
- `plausible_needs_human_review`;
- `confirmed_false_or_misbound` — only when source evidence justifies it;
- `unverifiable_missing_source`.

Do not infer an edge is false merely because one cited chunk lacks a name. Search the original document and related chunks first. Do not merge cross-type entities based only on matching names. Do not re-point edges silently. If a review suggests changing graph topology, record a proposal and request approval before applying it. Preserve source quote, locator, rationale and review status. Do not fabricate a human reviewer; label AI-assisted analysis as pending human confirmation.

**Acceptance criteria:** all three edges have structured review records; predicate, direction and entity identity are assessed independently; no automatic graph mutation occurs; proposed mutations are not applied without approval.

## 6. Phase E — Define the impact-response trust contract

Before frontend work, make response semantics explicit. Each edge/path should distinguish:
- `relationship_evidence`: whether the passage meets the mechanical endpoint-binding rule;
- `verification_status`: e.g. `extracted_not_verified`, `human_reviewed`;
- `contains_unverified_edges`;
- `path_evidence_status`: whether every hop passes endpoint-binding checks;
- `claim_status`: e.g. `source_backed`, `inferred_hypothesis`, `insufficient_evidence`;
- `caveat`: plain-language explanation.

Do not collapse these into one boolean. A path may have endpoint-binding evidence while its predicate is semantically wrong.

### Proposed behavior to evaluate
- Default impact response returns source-backed one-hop evidence where available; paths with unverified edges are labelled `inferred_hypothesis`, never confirmed.
- Optional conservative diagnostic mode shows paths where every hop passes endpoint-binding checks, clearly noting this is not semantic verification.
- No eligible path → `insufficient_evidence`.
- Ambiguous entity → return candidates and request disambiguation; do not pick one silently.
- Every hop gets its own evidence ID, source locator, quote and verification state.
- Retain useful hypotheses but clearly separate them from source-backed findings.

If changing defaults would break existing behavior, implement behind an explicit validated policy setting and request approval before changing the default.

Tests: one-hop supported edge; multi-hop chain with one unverified edge; endpoint-bound but semantically questionable predicate; no eligible path; ambiguous entity; unique evidence ID per hop; conservative mode does not imply human verification; existing endpoint compatibility.

## 7. Phase F — Final regression and report

Run:
- `python -m pytest tests\unit -q`
- `python -m pytest tests\integration --require-graph -q`
- known-defect tests and idempotency tests;
- all eight questions in lexical, vector and hybrid modes;
- impact-policy comparison and ambiguity endpoint tests;
- smoke graph fingerprint check;
- `git diff --check` and `git status --short`.

Write `docs/phase-f-hybrid-retrieval-and-impact-review.md` with:
1. Executive summary and verified baseline.
2. Lexical/vector/hybrid architecture.
3. Fusion method and score semantics.
4. Per-question comparison for all modes.
5. Separate metrics for recall, relevant passages, answer-bearing evidence, citations and abstention.
6. Review records for all three Redwood edges.
7. Impact-response trust contract and examples.
8. Before/after impact results and coverage changes.
9. Tests, commands and exact pass/fail counts.
10. Limitations and decisions requiring owner approval.
11. Git diff summary and confirmation that no graph mutations, new ingestion, secret exposure or smoke-graph changes occurred.

Create new phase-specific artifacts; do not overwrite prior reports or tune metrics merely to look successful.

## 8. Stop conditions

Stop and report before proceeding if:
- Vector index or embeddings do not match configured model/dimension.
- Vector results have missing/malformed provenance.
- Hybrid improves recall but worsens answer-bearing evidence or abstention.
- Sources do not establish Redwood entity identity or predicate.
- A fix requires destructive graph mutation or full re-ingestion.
- A policy change would silently alter API semantics.
- Baseline graph, smoke graph or tests materially differ from the latest report.

## Definition of done

- [ ] Lexical, vector and hybrid retrieval are independently selectable and tested.
- [ ] Lexical baseline remains intact.
- [ ] All eight questions evaluated across all modes, with manual adjudication where needed.
- [ ] Default-mode decision is evidence-based and documented.
- [ ] Three Redwood edges have durable review records with uncertainty preserved.
- [ ] Impact responses distinguish endpoint-binding evidence from semantic verification.
- [ ] Unverified multi-hop paths are labelled as hypotheses.
- [ ] Ambiguous entities are not silently selected.
- [ ] Unit and integration tests pass without silent skips.
- [ ] Smoke graph unchanged; no bulk ingestion or graph mutation.
- [ ] Phase report created without overwriting previous evidence.

**Expected result:** retrieval that finds more genuinely answer-bearing passages, and impact answers that separate source-backed findings from hypotheses. Optimize for relevant evidence and defensible claims, not a larger result count.
