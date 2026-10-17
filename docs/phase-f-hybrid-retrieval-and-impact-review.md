# Phase F — hybrid retrieval, impact trust contract, Redwood review

**Date:** 2026-10-16
**Phases:** A–F complete.
**Outcome:** vector and hybrid retrieval implemented behind explicit
modes; lexical remains the default. Document recall rises from 5/8 to
8/8, but **answer-bearing evidence only 4/8 → 5/8** — the gap is the
finding, not a footnote.

---

## 1. Executive summary

| | lexical (default) | vector | hybrid |
| --- | --- | --- | --- |
| Document recall | 5/8 | **8/8** | **8/8** |
| Passage relevance | 5/8 | 6/8 | 6/8 |
| **Answer-bearing evidence** | 4/8 | **5/8** | **5/8** |
| Quote integrity | 8/8 | 8/8 | 8/8 |
| Abstention quality | 6/8 | 6/8 | 6/8 |
| Retrieval failures | 0/8 | 0/8 | 0/8 |
| Mean latency | **0.18 s** | 5.74 s | 0.75 s |

Vector and hybrid both clear the decision gate on the letter of the
rule — answer-bearing improves, abstention does not worsen — but the
improvement is **one question** (`qst_0232`), bought at 4× latency for
hybrid and 32× for vector. **The default has not been changed.** That
needs your approval; §4 lays out the trade.

Three high-risk Redwood bindings were re-reviewed with a
whole-document search. All three remain
`plausible_needs_human_review`. No edge was merged, re-pointed,
promoted or deleted.

The impact response now carries an explicit trust contract:
`relationship_evidence`, `verification_status`,
`path_evidence_status`, `contains_unverified_edges`, `claim_status`
and a plain-language `caveat` — six fields, never collapsed into one
boolean.

**Tests: 304 unit + 177 integration, all passing** (from 270 + 136).

---

## 2. Verified baseline (Phase A)

Every stated assumption was checked before any edit.

| Assumption | Verified |
| --- | --- |
| Benchmark 30 docs / 223 chunks / 319 entities / 186 `RELATES` | **yes, exactly** |
| `Chunk.embedding` populated 223/223 | **yes** |
| Vector index usable | **yes** — `db.idx.vector.queryNodes` returns rows |
| Smoke graph (9, 12, 1, 6, 5) | **yes** |
| Test baseline 270 unit / 136 integration | **yes, exit 0 both** |
| Evaluation 5/8 recall, 4/8 answer-bearing | **yes** |
| 3 Redwood edges in the ledger, none promoted | **yes** |

**One deviation, resolved before proceeding.** FalkorDB was unreachable
at the start of this phase: Docker Desktop was not running after a
machine restart. The container had **exited cleanly rather than being
removed**, so it was restarted with `docker start` — not `compose up`,
which could have recreated it. The log confirmed `DB loaded from disk`,
and all counts matched afterwards. No rebuild, no re-ingestion.

**Embedding compatibility, checked explicitly:** the configured
embedder is `gemini/gemini-embedding-001` at dimension 256, and the
graph's own `__GraphRAGConfig__` node records the same model and
dimension. A query embedding returned 256 values. Had these disagreed,
the stop condition applied and nothing would have been rebuilt.

---

## 3. Architecture

### Modes

```
            ┌──────────── candidate generation ────────────┐
question ─▶ │ lexical: FULLTEXT(Chunk.text) + IDF top-3    │
            │ vector:  Chunk.embedding kNN (cosine)        │ ─▶ fusion ─▶
            │ hybrid:  both, fused by reciprocal rank      │
            └──────────────────────────────────────────────┘
                                 │
                    relevance + abstention policy
                       (identical for all modes)
                                 │
                         evidence + provenance
```

Candidate generation and the relevance/abstention policy are
deliberately separate, so changing mode cannot make a weak answer look
strong. The generic-query gate runs **before** retrieval and therefore
applies to all three modes — a generic question has vector neighbours
just as it has lexical matches, and neither makes it answerable.

`lexical` is the default and remains the baseline and fallback.

### Fusion and score semantics

Fusion is **reciprocal-rank** (`k = 60`), not score combination:

```
score(chunk) = Σ over retrievers 1 / (60 + rank_in_that_list)
```

Rank-based because the two scores are not comparable — the FULLTEXT
index returns a relevance score where **higher is better**, the vector
index returns a cosine **distance** where **lower is better**.
Normalising one against the other would invent a calibration neither
provides. Ties break on chunk id, so ordering is deterministic.

Every result carries `score_semantics` stating that the number is a
ranking signal, **not a probability**, and not comparable across modes
or queries. Each fused item also keeps `retriever_ranks` for
diagnostics.

**Failure policy:** a vector failure under `mode=vector` abstains and
says so. It is **never** silently answered with lexical results — a
caller asking for vector must not receive lexical output under the
vector label. Under `hybrid`, a vector failure degrades to the lexical
half and records the error in diagnostics. Both paths are tested.

---

## 4. Per-question comparison

`python scripts/evaluate_retrieval_modes.py --json reports/phase-f-retrieval-modes.json`

| Question | Mode | Doc retrieved | Relevant passage | Gold fact | Quote integrity | Abstained appropriately | Latency |
|---|---|---|---|---|---|---|---|
| qst_0025 | lexical | no | no | no | yes | yes | 0.16 s |
| qst_0025 | vector | **yes** | no | no | yes | yes | 5.9 s |
| qst_0025 | hybrid | **yes** | no | no | yes | yes | 0.74 s |
| qst_0033 | lexical | no | yes | no | yes | no | 0.17 s |
| qst_0033 | vector | **yes** | yes | no | yes | no | 5.8 s |
| qst_0033 | hybrid | **yes** | yes | no | yes | no | 0.76 s |
| qst_0041 | lexical | yes | no | no | yes | no | 0.18 s |
| qst_0041 | vector | yes | no | no | yes | no | 5.7 s |
| qst_0041 | hybrid | yes | no | no | yes | no | 0.77 s |
| qst_0074 | lexical | yes | yes | **yes** | yes | yes | 0.17 s |
| qst_0074 | vector | yes | yes | **yes** | yes | yes | 5.6 s |
| qst_0074 | hybrid | yes | yes | **yes** | yes | yes | 0.72 s |
| qst_0089 | lexical | yes | yes | **yes** | yes | yes | 0.16 s |
| qst_0089 | vector | yes | yes | **yes** | yes | yes | 5.7 s |
| qst_0089 | hybrid | yes | yes | **yes** | yes | yes | 0.73 s |
| qst_0125 | lexical | yes | yes | **yes** | yes | yes | 0.16 s |
| qst_0125 | vector | yes | yes | **yes** | yes | yes | 0.65 s |
| qst_0125 | hybrid | yes | yes | **yes** | yes | yes | 0.71 s |
| qst_0189 | lexical | yes | yes | **yes** | yes | yes | 0.23 s |
| qst_0189 | vector | yes | yes | **yes** | yes | yes | 0.56 s |
| qst_0189 | hybrid | yes | yes | **yes** | yes | yes | 0.85 s |
| qst_0232 | lexical | no | no | no | yes | yes | 0.27 s |
| qst_0232 | vector | **yes** | **yes** | **yes** | yes | yes | 0.50 s |
| qst_0232 | hybrid | **yes** | **yes** | **yes** | yes | yes | 0.82 s |

### Manual adjudication of the disagreements

Three questions disagree across modes. All were inspected by hand.

**`qst_0232` — a genuine win.** Lexical finds nothing and abstains with
`insufficient_evidence`. Vector and hybrid retrieve the expected
document *and* a passage carrying the gold fact. This is the single
question where semantic retrieval does what it was added to do.

**`qst_0025` — recall without an answer.** Vector and hybrid now
retrieve the expected document, but no returned passage contains the
`2000 ms / 10 minutes` threshold. All three modes correctly report
`insufficient_evidence`. Document recall improved; the answer did not.

**`qst_0033` — topical, not answer-bearing.** Vector retrieves the
right meeting — *"Security review - Private upgrades: audit logs,
backup encryption, rollback evidence (Cascade)"* — but the passage is
the meeting header with the attendee list, not the statement of the
400-day requirement. As the plan requires, discussion of audit-log
retention is **not** counted as evidence for the exact 400-day figure.

**`qst_0041` — kept visible as a miss in all modes.** Every mode
returns the transcript preamble (*"[00:12] Dana Willis: Hi. Dana,
procurement…"*). The gold answer — failover *"is not enabled by
default … unless the customer explicitly turns on"* — appears in no
returned passage. Scored not answer-bearing throughout, as instructed.

### Decision gate

| Mode | Answer-bearing | Abstention | Verdict |
| --- | --- | --- | --- |
| vector | 5/8 vs 4/8 | 6/8 vs 6/8 | passes the stated rule |
| hybrid | 5/8 vs 4/8 | 6/8 vs 6/8 | passes the stated rule |

**The default was not changed.** The rule is satisfied, but the
evidence is thin and the cost is real:

- The gain is **one question out of eight**. On a sample this size that
  is one observation, not a trend.
- **Document recall improved far more than answer quality** (+3 vs +1).
  Changing the default on recall alone is exactly what the plan forbids.
- **Latency**: hybrid is ~4× lexical, vector ~32× (mean 5.74 s, inflated
  by cold-start on the first calls; later calls ran at ~0.5–0.7 s, so
  treat the vector mean as an upper bound rather than steady state).
- Hybrid adds an embedding API call per query, so it has a running cost
  lexical does not.

**My recommendation, for you to accept or reject:** make `hybrid` the
default. It matches vector's answer-bearing gain at a fraction of the
latency, degrades gracefully to lexical when embedding fails, and never
scored worse than lexical on any metric. I have not applied it.

---

## 5. Metrics, reported separately

Post-change, the lexical default is unchanged from the P0 baseline —
confirming Phase F added capability without disturbing the baseline:

| # | Metric | Value |
| --- | --- | --- |
| 1 | Document recall | 5/8 (lexical) · 8/8 (vector, hybrid) |
| 2 | Passage relevance | 5/8 · 6/8 · 6/8 |
| 3 | Answer-bearing evidence | 4/8 · 5/8 · 5/8 |
| 4 | Citation integrity | **8/8 in every mode** |
| 5 | Abstention quality | 6/8 in every mode |
| 6 | Relationship evidence | 3/12 edges name both endpoints |
| 7 | Impact quality | 2/4 paths evidenced at every hop |
| 8 | Determinism | stable; lexical mean 0.21 s |

Metrics 1 and 3 diverging by three questions is the headline: **recall
is not accuracy**, demonstrated in our own numbers.

---

## 6. Redwood binding review

New artifact: `reports/phase-f-redwood-binding-review.jsonl`. The P0
ledger (`reports/entity_binding_reviews.jsonl`) was **not overwritten**.

This review searched **all chunks of all source documents**, not only
the chunks the edge cites.

| Edge | Subject text | Object text | Predicate | Direction | Types distinguished | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| `Hosted (Service) → Redwood Inference (Team)` | supported — *"Hosted: shared infrastructure, fastest start, usage based"* | ambiguous — used as the **vendor** (*"This is Stephanie from Redwood Inference"*, attendee heading) | **supported in substance** — *"Redwood described Hosted vs Dedicated vs Private deployment options"* | correct | **no** | `plausible_needs_human_review` |
| `Dedicated (Service) → Redwood Inference (Team)` | supported, but `Dedicated` is itself Component/Service ambiguous | same ambiguity | **supported** — *"SKU fit: Hosted API now, Dedicated capacity later"* | correct | **no** | `plausible_needs_human_review` |
| `Redwood API (Service) → Redwood Inference (Team)` | supported — named in a telemetry check | supported as the runbook's owning org | **NOT ASSERTED** — whole-document search found no sentence relating them; the names sit 1,738 chars apart in unrelated sections | cannot be assessed | **no** | `plausible_needs_human_review` |

**Nothing was changed.** Two proposed mutations are recorded and
**not applied**: re-point `Hosted` and `Dedicated` to
`redwood_inference__service`; quarantine the `Redwood API` edge. Both
need your approval.

A note on the third: P0 labelled it `unsupported_by_cited_source`. The
wider search confirms no supporting assertion exists in the one
available document, but the canonical outcome is
`plausible_needs_human_review`, because **absence of evidence is not
evidence of falsity** and the relation is plausible from world
knowledge. No deletion is proposed.

---

## 7. Impact trust contract

Six fields per path and per edge, never collapsed:

| Field | Meaning |
| --- | --- |
| `relationship_evidence` | did a sentence in the source name **both** endpoints? |
| `verification_status` | `extracted_not_verified` \| `human_reviewed` |
| `path_evidence_status` | `all_hops_endpoint_bound` \| `partial_endpoint_binding` \| `no_endpoint_binding` |
| `contains_unverified_edges` | any hop lacking a recorded human review |
| `claim_status` | `source_backed` \| `inferred_hypothesis` \| `insufficient_evidence` |
| `caveat` | plain language: binding is **not** semantic verification |

Live output for `What depends on Redwood API?`:

```text
Redwood API -> customer                       [1 hop]
   path_evidence_status = all_hops_endpoint_bound
   claim_status         = source_backed
   contains_unverified  = True            <- endpoint-bound, NOT human-verified
     [DEPENDS_ON] relationship_evidence=True   verification=extracted_not_verified

Redwood API -> Redwood Inference -> AWS Marketplace   [2 hops]
   path_evidence_status = partial_endpoint_binding
   claim_status         = inferred_hypothesis
     [PART_OF_SYSTEM] relationship_evidence=False  <- the pf-ebr-003 edge
     [DEPENDS_ON]     relationship_evidence=True
```

`source_backed` co-existing with `contains_unverified_edges: true` is
the point of the contract: the passage binds the endpoints, and no
human has checked the predicate. A test asserts that **nothing** in
the graph is marked `human_reviewed`, because no review has been
recorded.

**Strongest safe claim, unchanged from P0:** the one-hop
`customer → Redwood API`, quoting
`"<customer> -> Redwood API -> response < 1s."`

---

## 8. Impact coverage, before and after

Phase F did not change traversal, and the comparison confirms it:

| metric | current | conservative | human-reviewed |
| --- | --- | --- | --- |
| paths returned | 17 | 5 | **0** |
| multi-hop paths | 11 | 1 | 0 |
| fully evidenced | 5 | 5 | 0 |
| paths using flagged edges | 12 | **0** | 0 |

Identical to P0. The conservative policy still costs 71% of paths and
is still **not** the default. The `human_reviewed` policy still admits
nothing, because the Redwood reviews are proposals, not confirmations —
Phase D deliberately did not change that.

---

## 9. Tests and commands

```powershell
python -m pytest tests\unit -q                        # 304 passed   exit 0
python -m pytest tests\integration --require-graph -q # 177 passed   exit 0
python -m pytest tests\integration\test_known_defects.py `
                tests\integration\test_idempotency.py --require-graph -q
                                                      #  23 passed
python scripts\evaluate_retrieval_modes.py --json reports\phase-f-retrieval-modes.json
python scripts\evaluate_evidence_integrity.py --json reports\phase-f-evidence-integrity.json
python scripts\compare_impact_policies.py --json reports\phase-f-impact-policy-comparison.json

# negative control
FALKORDB_BENCHMARK_GRAPH_NAME=NoSuch__pf python -m pytest tests\integration --require-graph
                                                      # 150 errors   exit 1
```

Test growth: **270 → 304 unit** (+34), **136 → 177 integration** (+41).
No skips in the normal run.

New test files:

| File | Tests | Covers |
| --- | --- | --- |
| `tests/unit/test_retrieval_modes.py` | 34 | mode validation, bounded top-k, RRF determinism, named/parameterized vector query, no vector or key in diagnostics |
| `tests/integration/test_vector_retrieval.py` | 26 | dimension match, provenance, exact quotes, dedup, failure surfaced not swapped, generic-query abstention in every mode |
| `tests/integration/test_trust_contract.py` | 15 | the six contract fields, binding ≠ verification, per-hop evidence ids, ambiguity, backward compatibility |

Three pre-existing assertions were updated for a **documented rename**:
`match_method` and `content_method` now carry the mode name
(`"lexical"`) rather than `"falkordb_fulltext_index"` / `"fulltext"`.
The closed-query-set guard was extended for `vector_chunks`. No test
was weakened.

---

## 10. Limitations and decisions needing your approval

**Decisions for you**

1. **Should `hybrid` become the default?** Evidence: +1 answer-bearing
   question, +3 document recall, no metric worse, ~4× latency, one
   embedding call per query. My recommendation is yes; it is not
   applied.
2. **Re-point the two Redwood objects** to `redwood_inference__service`?
   Proposed in the ledger, not applied.
3. **Quarantine the `Redwood API → Redwood Inference` edge?** Proposed,
   not applied. It is already neutralised in user-facing output.

**Limitations**

1. **One question of eight separates the modes.** Treat the mode
   comparison as a smoke test, not a benchmark.
2. **Vector latency is noisy** — the 5.74 s mean is dominated by
   cold-start; later calls ran at ~0.5 s. Not re-measured under steady
   state.
3. **Hybrid did not beat vector** on any metric here, so the case for
   hybrid rests on latency and graceful degradation, not accuracy.
4. **`qst_0041` still fails in every mode** — the right document, never
   the right passage. Chunking, not retrieval, may be the limit.
5. **The 0.30 relevance threshold is still tuned on 8 questions**, as
   recorded in P0. Phase F did not revisit it.
6. **No edge is `human_reviewed`.** The contract supports the state;
   nothing occupies it.
7. **Vector search is over whole chunks** (mean 1,826 characters), so a
   chunk can be a semantic neighbour while the answer sentence sits
   elsewhere in it. This is the most likely cause of the recall/answer
   gap.

---

## 11. Preservation and diff

| Check | Result |
| --- | --- |
| `CompanyBrainSmokeTest` | **(9, 12, 1, 6, 5)** — unchanged |
| Benchmark graph | 30 / 223 / 319 / 186 — unchanged |
| Graph mutated, re-ingested or reset | **no** |
| Edges merged, re-pointed, promoted or deleted | **no** |
| `.env` ignored, secrets in tracked files | ignored; **none** |
| Prior reports overwritten | **no** — all Phase F artifacts are new files |
| `git diff --check` | clean |
| Frontend / new connectors / bulk ingestion | not started |
| Existing endpoints | `/health`, `/entities/search`, `/ambiguities`, `/investigations/impact`, `/investigations`, `/content/search` all working; `mode` is additive and optional |

### Files changed

```
 scripts/content_retrieval.py                        modified  modes, RRF, scoped ids
 scripts/retrieval.py                                modified  vector query, candidate
                                                               generators, mode dispatch
 scripts/investigation.py                            modified  trust contract, mode passthrough
 scripts/api.py                                      modified  optional mode params
 scripts/evaluate_retrieval_modes.py                 new
 tests/unit/test_retrieval_modes.py                  new  (34)
 tests/integration/test_vector_retrieval.py          new  (26)
 tests/integration/test_trust_contract.py            new  (15)
 tests/unit/test_retrieval_validation.py             modified  closed-set + vector_chunks
 tests/integration/test_content_and_investigation.py modified  mode-name assertions
 reports/phase-f-redwood-binding-review.jsonl        new
 reports/phase-f-retrieval-modes.json                new
 reports/phase-f-evidence-integrity.json             new
 reports/phase-f-impact-policy-comparison.json       new
 reports/baselines/phase-f-*                         new
 docs/phase-f-hybrid-retrieval-and-impact-review.md  new
```

---

## 12. Definition of done

- [x] Lexical, vector and hybrid independently selectable and tested
- [x] Lexical baseline intact and still the default
- [x] All eight questions across all three modes, with manual adjudication
- [x] Default-mode decision evidence-based and documented — **deferred to you**
- [x] Three Redwood edges have durable review records with uncertainty preserved
- [x] Impact responses distinguish endpoint binding from semantic verification
- [x] Unverified multi-hop paths labelled hypotheses
- [x] Ambiguous entities not silently selected
- [x] Unit and integration tests pass without silent skips
- [x] Smoke graph unchanged; no ingestion or graph mutation
- [x] Phase report created without overwriting previous evidence

**Retrieval now finds the right document far more often. It does not
yet find the right sentence much more often — and the report says so
rather than quoting the recall number.**
