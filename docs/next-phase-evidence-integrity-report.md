# Evidence integrity and impact correctness (P0)

**Date:** 2026-10-16
**Phases completed:** A–E. Phase F (vector retrieval) deliberately not started.
**Outcome:** a narrower, more defensible system. Impact claims can no longer
imply support they do not have, and the honest coverage cost is measured
rather than hidden.

---

## 1. Executive summary

Two defects found by the audit are fixed, and both are now pinned by tests
that reproduce the original behaviour.

| | Before | After |
| --- | --- | --- |
| Edge passages naming both endpoints | mislabelled as `supports: A -[P]-> B` | `shows_relationship` true/false, measured **3 of 12** |
| Evidence ids | collided across distinct edges | **edge-scoped**, 10 items → 10 unique ids |
| Impact paths fully evidenced | not measured | **2 of 4** |
| Benchmark questions reporting `partial` | 8 of 8, including two with nothing relevant | **6 of 8**; two now `insufficient_evidence` |
| Tests | 243 unit / 123 integration | **270 unit / 136 integration**, all passing |

The headline consequence: the previous flagship two-hop answer
(`Redwood API → Redwood Inference → AWS Marketplace`) is now reported as an
**`inferred_hypothesis`**, because only one of its two hops cites a sentence
naming both endpoints. The strongest claim the system makes is the one-hop
`customer → Redwood API`, quoting
`"<customer> -> Redwood API -> response < 1s."`

Under a conservative traversal policy, **71% of impact paths disappear**
(17 → 5) and multi-hop paths drop from 11 to 1. That is reported, not
worked around.

**Observed fact / inference / human-review-required** are separated
throughout. No edge was promoted, deleted or rewritten.

---

## 2. Phase A — baseline

```
git status --short        2 untracked (the plan, and the prior audit report)
git log --oneline         2e86d30 docs: add consolidated project status report

python -m pytest tests/unit -q                       243 passed   exit 0
python -m pytest tests/integration --require-graph   123 passed   exit 0
python scripts/evaluate_day4.py --json reports/baselines/phase-a-evaluation.json
                                                     exit 0
```

Saved to `reports/baselines/phase-a-{unit,integration,eval}.txt` and
`phase-a-evaluation.json`. **`reports/day4-evaluation.json` was not
overwritten** — confirmed by `git status`.

Live graph at baseline:

| | |
| --- | --- |
| graphs | `CompanyBrainSmokeTest`, `CompanyBrainBenchmark`, + two `__ontology` |
| smoke fingerprint | **(9, 12, 1, 6, 5)** — matches the documented baseline |
| benchmark | 30 documents, 223 chunks, 319 entities, 186 `RELATES` |
| dependency-predicate edges | **45** |

No material difference from the audit, so no stop condition was triggered.

---

## 3. Root causes

### Defect 1 — a passage about one endpoint presented as proving an edge

`InvestigationService._edge_passage` collected match positions with

```python
positions = [lowered.find(n.casefold()) for n in names if n.casefold() in lowered]
if not positions:
    continue
```

`names` holds both endpoints, but the comprehension **filters out the
missing one** and proceeds as long as *either* matched. The returned object
then carried `"supports": "A -[PRED]-> B"`.

Measured consequence (audit): 6 of 15 sampled edge passages named only one
endpoint. The worst case,
`Redwood Inference -[DEPENDS_ON]-> AWS Marketplace`, cited a paragraph that
never mentions AWS Marketplace.

### Defect 2 — evidence ids collided across edges

```python
def evidence_id(chunk_id, start, end):
    return "ev_" + sha256(f"{chunk_id}:{start}:{end}").hexdigest()[:16]
```

No edge identity. Two edges resolving to the same window received the same
id — observed as `ev_40b3a93af9ed9433` serving both
`Redwood API -[PART_OF_SYSTEM]-> Redwood Inference` and
`customer -[DEPENDS_ON]-> Redwood API`.

### Defect 3 — `partial` on irrelevant matches

`investigate()` set status from `bool(content_result.evidence)`. Any lexical
hit counted. qst_0025 returned a passage about autoscaling variance and
qst_0033 one about P0/P1 severity; both reported `partial`, implying the
source addressed the question.

---

## 4. Files changed

| File | Change | Why |
| --- | --- | --- |
| `scripts/investigation.py` | `_edge_passage` rewritten as two passes; added `mentions()`, `find_mention()`, `_endpoint_names()`; `_impact_claims` grades by weakest hop; relevance gate and `RetrievalOutcome`; per-path `fully_evidenced` | defects 1 and 3 |
| `scripts/content_retrieval.py` | `evidence_id` gained a `scope` parameter | defect 2 |
| `scripts/compare_impact_policies.py` | **new** — measures current vs conservative traversal | Phase C |
| `scripts/evaluate_evidence_integrity.py` | **new** — eight separate metrics | Phase E |
| `tests/unit/test_edge_evidence.py` | **new**, 27 tests | Phase B4 |
| `tests/integration/test_abstention.py` | **new**, 13 tests | Phase D |
| `reports/entity_binding_reviews.jsonl` | **new** — durable review ledger | Phase C |

**Response change, documented:** the edge-evidence object no longer has a
`supports` field. It gains `edge`, `shows_relationship`, `evidence_status`,
`relationship_sentence`, `endpoints_matched`, `context_passage`. All
pre-existing fields (`evidence_id`, `chunk_id`, `document_ids`,
`document_titles`, `source_types`, `passage`, `source_locator`, `status`,
`caveat`) are preserved and asserted by test. Impact paths gain
`edges_with_relationship_evidence`, `edge_count`, `fully_evidenced`.
Responses gain `retrieval_outcome` and `retrieved_but_irrelevant`.

A third change surfaced during testing: **matching now respects word
boundaries.** Naive substring matching let `SRE` match inside `SREs` and
`Platform` inside `PlatformOps` — different entities in this graph. Fixed in
`mentions()`.

---

## 5. Tests added, and proof they reproduce the defects

`tests/unit/test_edge_evidence.py` (27) covers all ten required cases: both
endpoints in one sentence; source only; target only; neither; endpoints in
separate sentences; alias matches; ambiguous names; two edges sharing a
passage; id determinism; verbatim-but-insufficient; field compatibility.

Executed proof that the old code failed these:

```text
Defect 2 - old evidence_id had no edge scope:
  edge A (a|DEPENDS_ON|b) -> ev_779ab23d2dd03142
  edge B (c|OWNS|d)       -> ev_779ab23d2dd03142
  COLLIDE under old rule  : True    <- the defect
  COLLIDE under new rule  : False   <- fixed

Defect 1 - old rule accepted a window around EITHER endpoint:
  old: positions found = [24] -> non-empty, so it returned a passage
       labelled  supports: Checkout -[DEPENDS_ON]-> Authentication
       even though "Authentication" is absent: False
  new: shows_relationship=False  status=insufficient_for_relationship
       field named "supports" present: False
```

`tests/integration/test_abstention.py` (13) covers positive, negative,
paraphrase, generic-term, unanswerable, ambiguous and determinism cases.

Two tests I wrote failed first and were corrected because **my expectation
was wrong, not the code**: `"the hosted service"` genuinely contains the
word `hosted`, so an alias test built on that pair proved nothing. Replaced
with a lexically distinct alias.

---

## 6. Before and after — a previously misleading case

`What depends on Redwood API?`, the edge
`Redwood API -[PART_OF_SYSTEM]-> Redwood Inference`:

**Before**

```json
{ "evidence_id": "ev_40b3a93af9ed9433",
  "supports": "Redwood API -[PART_OF_SYSTEM]-> Redwood Inference",
  "passage": "Telemetry sanity checks — must pass before proceeding:
              - Synthetic journey (happy path) passes end-to-end:
              <customer> -> Redwood API -> response < 1s. ...",
  "status": "exact_passage" }
```

The passage never mentions Redwood Inference. The same id was also attached
to `customer -[DEPENDS_ON]-> Redwood API`.

**After**

```json
{ "evidence_id": "ev_205503a95fd07d8e",
  "edge": "Redwood API -[PART_OF_SYSTEM]-> Redwood Inference",
  "shows_relationship": false,
  "evidence_status": "insufficient_for_relationship",
  "relationship_sentence": null,
  "endpoints_matched": ["Redwood API"],
  "caveat": "This passage is verbatim context only. It does not name both
             endpoints in one sentence, so it does not show the
             relationship. That is not evidence the edge is false —
             supporting text may exist elsewhere." }
```

And the claim built on it changed from an extraction-backed finding to:

```text
[inferred_hypothesis] Redwood Inference may be worth reviewing if Redwood
API changes. Only 0 of 1 edge(s) cite a sentence naming both endpoints.
```

Across the same answer: **10 edge-evidence items, 10 unique ids (was 9),
2 showing their relationship.**

---

## 7. Current vs conservative impact traversal

`python scripts/compare_impact_policies.py --json reports/impact-policy-comparison.json`

Five impact questions, depth 2. Measurement only — a post-filter over the
same traversal; no edge was modified.

| metric | current | conservative | human-reviewed |
| --- | --- | --- | --- |
| paths returned | 17 | **5** | 0 |
| multi-hop paths | 11 | **1** | 0 |
| chain-shaped paths | 17 | 5 | 0 |
| fully evidenced paths | 5 | **5** | 0 |
| paths using flagged edges | 12 | **0** | 0 |
| distinct edges used | 17 | 5 | 0 |

**71% of paths are lost** (12 of 17). Every surviving path is evidenced at
every hop. The `human_reviewed` policy admits nothing because no edge has a
recorded review — a fact about the backlog, not the graph.

The five survivors:

```
[1h] customer -[DEPENDS_ON]-> Redwood API
       "<customer> -> Redwood API -> response < 1s."
[1h] Support -[DEPENDS_ON]-> Jira
[1h] Support -[DEPENDS_ON]-> Slack
       "These cases frequently arrive via Slack, email, or Jira..."
[1h] Redwood Inference -[DEPENDS_ON]-> AWS Marketplace
       "Northpeak Analytics wants to purchase Redwood Inference through
        AWS Marketplace (preferably via private offer)..."
[2h] Redwood API -> customer -> Redwood
```

**INFERENCE, and important:** even the conservative set contains
semantically doubtful edges. `Redwood Inference DEPENDS_ON AWS Marketplace`
rests on a sentence about a customer *purchasing through* a marketplace —
a procurement channel, not a system dependency. The surviving two-hop
path's second hop (`Redwood -[AFFECTS]-> customer`) is supported only by
`"A customer asks to export Redwood audit logs..."`. This demonstrates the
plan's own warning: **endpoint co-occurrence is not semantic verification.**

---

## 8. Redwood entity-binding review

Recorded durably in `reports/entity_binding_reviews.jsonl`. These are
**analyst findings awaiting human confirmation**, not promotions. Nothing
was merged, re-pointed or deleted.

| Edge | Source quote | Relation | Entity identity | Outcome |
| --- | --- | --- | --- | --- |
| `Hosted (Service) → Redwood Inference (Team)` | *"[15:11] Markus Klein: Hosted: shared infrastructure, fastest start, usage based. Dedicated: reserved GPU pool… Private: control plane in your network…"* | **supported in substance** — Hosted is one of three deployment SKUs | **object likely mis-bound**: the source means the product; the edge points at the Team node | `plausible_relation_misbound_object` |
| `Dedicated (Service) → Redwood Inference (Team)` | same passage | supported in substance | same mis-binding; `Dedicated` is itself Component/Service ambiguous | `plausible_relation_misbound_object` |
| `Redwood API (Service) → Redwood Inference (Team)` | *"Telemetry sanity checks — must pass before proceeding: - Synthetic journey (happy path) passes end-to-end: `<customer> -> Redwood API -> response < 1s.`"* | **not supported by the cited text** — the quote places Redwood API in a latency check and never names Redwood Inference | object mis-bound *and* the relation unasserted | `unsupported_by_cited_source` |

The third is the weakest and was the hop the previous flagship demo relied
on. Recommended action is quarantine pending review — **not** deletion.
Absence of supporting text in these chunks is not proof the relation is
false.

`Redwood Inference` remains three nodes (Customer, Service, Team). No merge
was performed. `/ambiguities` still returns 15 names, HTTP 200.

---

## 9. Eight-question evaluation

`python scripts/evaluate_evidence_integrity.py --json reports/evidence-integrity-evaluation.json`

| Question ID | Expected doc retrieved | Relevant passage | Gold fact supported | Citation valid | Abstained appropriately | Notes |
|---|---|---|---|---|---|---|
| qst_0025 | no | no | no | yes | **yes** | now `insufficient_evidence`; previously returned an autoscaling-variance passage as `partial` |
| qst_0033 | no | yes | no | yes | no | passage is about the right subject (audit logs) but not the 400-day figure; still `partial` |
| qst_0041 | **yes** | no | no | yes | no | document rank 1, but the passage is the transcript header block, not the failover sentence |
| qst_0074 | yes | yes | **yes** | yes | yes | HTTP 422 behaviour present |
| qst_0089 | yes | yes | **yes** | yes | yes | strict / balanced modes present |
| qst_0125 | yes | yes | **yes** | yes | yes | alpha / sqrt formula present |
| qst_0189 | yes | yes | **yes** | yes | yes | `origins` block present |
| qst_0232 | no | no | no | yes | **yes** | now `insufficient_evidence` |

| # | Metric | Result |
| --- | --- | --- |
| 1 | Document recall | **5/8** |
| 2 | Passage relevance | **5/8** |
| 3 | Answer-bearing evidence | **4/8** |
| 4 | Citation integrity | **8/8** |
| 5 | Abstention quality | **6/8** |
| 6 | Relationship evidence | **3/12** edge passages name both endpoints |
| 7 | Impact quality | **2/4** paths evidenced at every hop |
| 8 | Determinism / latency | stable; mean **0.16 s** per question |

Metrics 1, 2 and 3 disagree, which is the point of reporting them apart.
Document recall is unchanged at 5/8; answer-bearing evidence is 4/8.

**Manual adjudication of the two abstention misses.** qst_0033 and qst_0041
are scored "not abstained appropriately" because each returns a passage
without the gold fact. For qst_0041 that is a genuine miss — the right
document, the wrong passage. For qst_0033 the shown passage *is* about audit
log retention, so a human might accept it as partial progress; the lexical
gold-fact check cannot see that. Counted strictly, as a lower bound.

---

## 10. Limitations and unresolved decisions

1. **The relevance threshold is tuned, not derived.** `0.30` term coverage
   was chosen after measuring eight questions. It keeps all four
   answer-bearing cases and rejects three of four others; qst_0033 (0.36)
   still passes. Eight observations with a known misclassification is weak
   evidence for any cutoff. Documented inline in `investigation.py`.
2. **Endpoint co-occurrence is still not verification.** §7 shows the
   conservative set admitting procurement language as a dependency.
3. **No edge has a human review.** The `human_reviewed` policy is empty by
   construction.
4. **Conservative traversal costs 71% of paths** and leaves one multi-hop
   path. Whether that trade is acceptable is a product decision, not a
   technical one — it is **not** enabled by default; the comparison is a
   measurement tool.
5. **qst_0041 remains a false positive** for document recall: right
   document, passage without the answer.
6. **Word-boundary matching may be too strict** for inflected forms
   (`SREs`), as it is for genuinely different entities. No evidence either
   way at this corpus size.
7. **Phase F not started.** The chunk vector index remains populated
   (223/223) and unused.

**Decisions I am not taking on your behalf:** whether to make the
conservative policy the default; whether to re-point the two mis-bound
Redwood objects; whether `source_supported` should require predicate review
as well as endpoint binding.

---

## 11. Commands and test counts

```powershell
# Phase A baseline (saved, Day 4 artifacts untouched)
python -m pytest tests\unit -q                        # 243 passed  exit 0
python -m pytest tests\integration --require-graph -q # 123 passed  exit 0
python scripts\evaluate_day4.py --json reports\baselines\phase-a-evaluation.json

# After Phases B-D
python -m pytest tests\unit -q                        # 270 passed  exit 0
python -m pytest tests\integration --require-graph -q # 136 passed  exit 0
python -m pytest tests\unit\test_edge_evidence.py -q  #  27 passed
python -m pytest tests\integration\test_abstention.py --require-graph -q
                                                      #  13 passed

# Phase C and E
python scripts\compare_impact_policies.py --json reports\impact-policy-comparison.json
python scripts\evaluate_evidence_integrity.py --json reports\evidence-integrity-evaluation.json

# Negative control
FALKORDB_BENCHMARK_GRAPH_NAME=NoSuch__x python -m pytest tests\integration --require-graph
                                                      # 110 errors  exit 1
```

Test growth: **243 → 270 unit** (+27), **123 → 136 integration** (+13).
No skips in the normal run.

---

## 12. Preservation checks

| Check | Result |
| --- | --- |
| `CompanyBrainSmokeTest` | **(9, 12, 1, 6, 5)** — byte-identical |
| Benchmark graph | 30 documents, 319 entities, 186 `RELATES` — unchanged |
| Edges deleted, promoted or rewritten | **none** |
| Documents ingested | **none** |
| `.env` ignored, key in tracked files | ignored; **no tracked file contains it** |
| `/ambiguities` | HTTP 200, 15 names, unchanged |
| `--require-graph` fails without a graph | yes, exit 1 |
| Existing endpoints | `/health`, `/entities/search`, `/ambiguities`, `/investigations/impact` all unchanged |
| Frontend / new sources | not started |
| Prior reports | unmodified; this is a new dated document |

### Git diff summary

```
 scripts/investigation.py                      modified
 scripts/content_retrieval.py                  modified
 scripts/compare_impact_policies.py            new
 scripts/evaluate_evidence_integrity.py        new
 tests/unit/test_edge_evidence.py              new
 tests/integration/test_abstention.py          new
 reports/entity_binding_reviews.jsonl          new
 reports/impact-policy-comparison.json         new
 reports/evidence-integrity-evaluation.json    new
 reports/baselines/phase-a-*                   new
 docs/next-phase-evidence-integrity-report.md  new
```

---

## 13. Definition of done

- [x] Impact evidence cannot falsely imply a passage proves an edge
- [x] Evidence ids are unique per edge and deterministic
- [x] Conservative traversal behaviour measured and documented (71% loss)
- [x] The three Redwood bindings have explicit recorded review outcomes
- [x] Irrelevant retrieval matches trigger honest abstention
- [x] Evaluation distinguishes document recall from answer-bearing evidence
- [x] Unit and integration tests pass without silent skips
- [x] Smoke graph unchanged
- [x] No frontend, bulk ingestion or unrelated feature work

**The system now returns less and defends more of it.** The next decision is
yours: whether the 71% coverage loss is worth taking by default, and whether
to act on the two mis-bound Redwood objects.
