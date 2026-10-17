# Company Brain — Next Implementation Phase
## Evidence Integrity and Impact Correctness (P0)

**Purpose:** Make current impact-analysis outputs honest and auditable before adding UI, ingesting more sources, or expanding features.

**Project state this plan assumes**
- FalkorDB graph and FastAPI retrieval API are implemented.
- The benchmark graph was reported as 30 documents, 223 chunks, and 319 entities. Verify live counts before relying on them.
- The reported test baseline is 243 unit tests and 123 integration tests.
- The audit found that an impact edge can cite a passage mentioning only one endpoint, and distinct edges can share an evidence ID.
- Of 45 dependency-predicate edges, 12 pass the current sentence-level endpoint-binding check and 33 remain flagged. Passing this check is **not** proof that the predicate, direction, or entity identity is correct.
- The flagship two-hop impact path relies on a flagged `Redwood API → Redwood Inference` edge.
- `Redwood Inference` has multiple entity-type candidates. Do not silently choose one or merge types without source evidence.
- `CompanyBrainSmokeTest` is a frozen regression fixture and must remain unchanged.

**Operating mode:** Inspect before editing. Make small, narrow changes, run tests after each step, and report evidence rather than assuming success.

---

## 1. Non-negotiable rules

1. Do not modify the frozen smoke graph or run broad reset/delete operations.
2. Do not ingest more documents in this phase.
3. Do not build a frontend in this phase.
4. Do not automatically promote extracted relationships to `source_supported`.
5. Do not label an edge verified merely because both names appear in a sentence. Predicate, direction, and entity identity still require validation.
6. Preserve unverified relationships unless a specific change is justified by source evidence and approved. No mass deletion or rewriting.
7. Never put secrets in logs, reports, prompts, or tracked files. Keep `.env` ignored.
8. Use parameterized, allowlisted graph queries only. Do not expose arbitrary Cypher.
9. Keep API changes backward-compatible unless a breaking change is explicitly approved.
10. Separate **observed fact**, **inference**, and **human-review-required** conclusions.

## 2. Phase A — Establish a baseline

Before editing:
- Check `git status`, branch, latest commits, and tracked files.
- Confirm the configured benchmark graph and paired ontology graph.
- Record live graph counts, relevant indexes, and the count of dependency-predicate edges.
- Verify `CompanyBrainSmokeTest` matches its documented baseline: 9 nodes, 12 edges, 1 document, 6 entities, 5 triples.
- Run:
  - `python -m pytest tests\\unit -q`
  - `python -m pytest tests\\integration --require-graph -q`
  - `python scripts\\evaluate_day4.py --json reports\\day4-evaluation.json`
- Save outputs to a new timestamped report or baseline file. Do not overwrite prior Day 4 evidence.
- Confirm any working-tree changes are understood.

**Stop condition:** If live graph or test state differs materially from the audit, explain and investigate before changing behavior.

## 3. Phase B — Fix impact-edge evidence attachment

### B1. Inspect the current behavior
Inspect `scripts/investigation.py`, especially `_edge_passage`, evidence-ID generation, and the response schema. Trace an edge from graph retrieval to the API response.

### B2. Evidence must not overclaim

Current defect: a verbatim passage can mention only one endpoint while the API labels it as support for `A -[PRED]-> B`.

Implement safe, explicit semantics:
- A passage may be labelled **relationship evidence** only when the selection rule establishes support for that specific edge, not merely because the text is non-empty.
- At minimum, an endpoint-binding candidate must locate both endpoint names or accepted aliases in the same relevant sentence/source unit. Reuse existing sentence/bullet handling where possible.
- If both endpoints cannot be located in the same relevant unit, do not present the excerpt as proving the relationship.
- Prefer explicit fields such as:
  - `evidence_status: "insufficient_for_relationship"`
  - `shows_relationship: false`
  - `context_passage: "<verbatim context, if useful>"`
- Even if both endpoints occur in one sentence, label the relationship extracted/unverified unless predicate, direction, and entity identity have also been reviewed.
- Preserve exact source text; never paraphrase a passage and call it a quote.
- Absence of a name in one chunk is not proof that the edge is false; supporting text may exist in another chunk or structured source section.
- If no adequate evidence is available, return an honest insufficient-evidence state.

Avoid a broad schema redesign. Preserve existing fields where practical and document any response changes.

### B3. Make evidence IDs edge-specific
Current defect: an evidence ID derived only from a passage window can collide across distinct edges.
- Include stable edge identity (source entity ID, semantic predicate, target entity ID, and stable source/evidence locator when available).
- Different edges must not share an ID merely because they use the same passage window.
- The same edge and evidence source must produce a deterministic ID across repeated calls.
- Do not include secrets or unstable memory addresses.

### B4. Regression tests
Cover at least:
1. Both endpoints in one relevant sentence/unit.
2. Source endpoint only.
3. Target endpoint only.
4. Neither endpoint present.
5. Names ambiguous across entity types.
6. Alias-based matches, if aliases are supported by the evidence policy.
7. Two distinct edges share a passage but get different evidence IDs.
8. Same edge and source produce the same evidence ID.
9. A verbatim quote can still be insufficient relationship evidence.
10. Existing endpoints and response consumers remain compatible.

Do not weaken tests to pass. Assert semantics, not just that a non-empty string exists.

**Acceptance criteria**
- No response labels a passage as proving an edge when it fails the documented rule.
- Every edge-evidence item has a stable, edge-specific ID.
- Verbatim passage integrity remains tested.
- API behavior remains compatible or response changes are documented.
- New regression tests reproduce the old defects and pass after the fix.

## 4. Phase C — Measure impact traversal under a conservative policy

The 12 edges that pass endpoint sentence-binding are a **candidate subset**, not a verified truth set. The check does not establish predicate, direction, or entity type.

Implement a **measurement mode first**, without deleting or rewriting graph edges:
1. Run the existing impact questions under the current policy.
2. Run the same questions under a conservative policy that traverses only edges meeting the current endpoint-binding criterion.
3. Keep a separate category for edges with explicit human-reviewed predicate, direction, and entity identity. Do not claim such a set exists until reviews are recorded.
4. Compare path counts, chain-shaped paths, paths using flagged edges, evidence quality per hop, and whether each path answers the question.
5. Report loss of coverage as well as improvement in evidence quality.

If adding a feature flag or policy parameter, make it explicit and validated. Do not silently change the meaning of existing results.

### Redwood-specific checks
Review these edges against original source passages:
- `Hosted (Service) → Redwood Inference (Team)`
- `Dedicated (Service) → Redwood Inference (Team)`
- `Redwood API (Service) → Redwood Inference (Team)`

For each, record the exact source locator and quote, intended entity identity, predicate/direction assessment, reviewer decision, and unresolved doubt. Do not merge cross-type entities solely because names match. Do not mark an edge `source_supported` without an explicit recorded review and a defined verification rule.

**Acceptance criteria**
- Current and conservative results can be compared reproducibly.
- Each returned path states whether it contains unverified edges.
- Documentation says endpoint co-occurrence is not semantic verification.
- No edge is automatically promoted or deleted.
- Human-reviewed decisions are recorded in a durable ledger with source references and rationale.

## 5. Phase D — Correct abstention for irrelevant retrieval results

Inspect `InvestigationService.investigate` and content-retrieval status logic.

Current problem: lexical matches can cause `partial` even when passages are irrelevant.

Implement conservative behavior:
- No matching passages → abstain.
- Matches that fail a documented relevance/evidence check → abstain or return `insufficient_evidence`; do not imply the source answers the question.
- Relevant verbatim passage → return it with its locator and state that retrieval alone does not guarantee a complete answer.
- Ambiguous entity → preserve ambiguity and do not assess impact against an arbitrary candidate.

Document status values. Avoid a brittle rule that requires every correct answer to repeat the question's exact words. Add positive, negative, paraphrase, generic-term, and unanswerable tests.

**Acceptance criteria**
- Known irrelevant matches no longer imply that the source answers the question.
- Valid paraphrased evidence can still be returned.
- Abstention is deterministic for the same graph and input.
- Evaluation distinguishes `no_match`, `irrelevant_match`, `relevant_passage`, and `ambiguous_entity` (or documented equivalents).

## 6. Phase E — Re-evaluate before adding features

Run the same eight benchmark questions before and after changes. Keep the prior evaluation artifact unchanged; write a new report.

Measure separately:
1. **Document recall:** did the expected document appear?
2. **Passage relevance:** does the passage discuss the requested subject?
3. **Answer-bearing evidence:** does the passage support the gold fact, allowing reasonable paraphrase?
4. **Citation integrity:** is the quote a verbatim substring of its cited chunk?
5. **Relationship evidence:** does each edge's evidence support the edge as described?
6. **Abstention quality:** did the system abstain when evidence was insufficient or irrelevant?
7. **Impact quality:** are paths supported hop by hop, with correct endpoint resolution?
8. **Latency and determinism:** are runs stable enough to reproduce?

Do not equate document recall with answer accuracy. A lexical gold-fact check is a useful lower-bound signal but can miss paraphrases; manually adjudicate ambiguous cases.

Required evaluation table:

| Question ID | Expected document retrieved | Relevant passage | Gold fact supported | Citation valid | Abstained appropriately | Notes |
|---|---|---|---|---|---|---|
| qst_0025 | | | | | | |
| qst_0033 | | | | | | |
| qst_0041 | | | | | | |
| qst_0074 | | | | | | |
| qst_0089 | | | | | | |
| qst_0125 | | | | | | |
| qst_0189 | | | | | | |
| qst_0232 | | | | | | |

## 7. Phase F — Vector retrieval is a separate follow-up

The audit found `Chunk.embedding` populated for 223/223 chunks and the vector index queryable. This makes semantic/hybrid retrieval promising, but **do not mix it into the first evidence-integrity patch unless needed for compatibility**.

After Phases B–E pass:
- Prototype vector-only and hybrid lexical+vector retrieval behind an explicit option.
- Compare both against the same eight questions and lexical baseline.
- Use answer-bearing evidence and abstention quality as primary measures, not only document recall.
- Label scores as ranking scores, not probabilities.
- Avoid changes requiring a full graph rebuild unless justified by results.

## 8. Verification checklist

Use repository-equivalent commands if paths differ; report discrepancies rather than guessing.
- [ ] Capture `git status --short` before and after.
- [ ] Capture baseline graph counts and smoke-graph fingerprint.
- [ ] Unit tests pass.
- [ ] Integration tests pass with `--require-graph`.
- [ ] New evidence-passage regression tests pass.
- [ ] Evidence-ID uniqueness and determinism tests pass.
- [ ] Existing known-defect tests pass.
- [ ] Idempotency tests pass.
- [ ] Benchmark evaluation written to a new output file.
- [ ] Current vs conservative impact-policy comparison produced.
- [ ] `/ambiguities` remains safe.
- [ ] No secrets or `.env` values appear in tracked files/logs.
- [ ] No broad graph deletion, reset, or unapproved edge mutation occurred.
- [ ] `CompanyBrainSmokeTest` remains byte-identical.
- [ ] No frontend or new source ingestion started.

## 9. Required deliverables

Create `docs/next-phase-evidence-integrity-report.md` containing:
1. Executive summary.
2. Baseline facts and commands run.
3. Root cause of each fixed defect.
4. Files changed and rationale.
5. Tests added, including evidence that they reproduce the old defect.
6. Before/after examples, including one previously misleading case.
7. Current vs conservative impact-path comparison.
8. Redwood entity-binding review table.
9. Eight-question evaluation using the separate metrics above.
10. Known limitations and unresolved decisions.
11. Exact commands and test counts.
12. Git diff summary and confirmation that smoke graph, secrets, and existing data were preserved.

Update the project status report only after findings are verified. Do not rewrite previous reports to obscure history; add a dated follow-up.

## 10. Stop conditions

Stop and report instead of guessing if:
- Live graph state differs enough to invalidate assumptions.
- Required source passages cannot be recovered.
- The schema cannot distinguish relationship evidence from context without a larger API decision.
- A test would require destructive graph mutation.
- A proposed fix silently promotes or deletes relationships.
- Conservative traversal leaves no useful paths; report that result rather than automatically loosening the policy.

## Definition of done

- [ ] Impact evidence cannot falsely imply a passage proves an edge.
- [ ] Evidence IDs are unique per edge and deterministic.
- [ ] Conservative traversal behavior is measured and documented.
- [ ] The three highest-risk Redwood bindings have explicit review outcomes or remain clearly unresolved.
- [ ] Irrelevant retrieval matches can trigger honest abstention.
- [ ] Evaluation distinguishes document recall from answer-bearing evidence.
- [ ] Unit and integration tests pass without silent skips.
- [ ] Smoke graph is unchanged.
- [ ] No frontend, bulk ingestion, or unrelated feature work was added.

**Expected result:** a narrower but more trustworthy Company Brain. Optimize for whether every claim can be defended by its evidence, not for the number of paths returned.
