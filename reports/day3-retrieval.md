# Company Brain — Day 3: evidence-graded retrieval

**Date:** 2026-10-15
**Scope:** Git, entity merges, evidence policy, retrieval layer, FastAPI,
evaluation.
**Outcome:** All nine definition-of-done items met. The API works and is
honest about what it does not know. The evaluation found a real limitation
in what the graph can answer — reported in full in §7.

---

## 1. Summary

| | |
| --- | --- |
| Git | initialized, 2 commits, 52 files tracked, no secrets |
| Entity merges | 2 applied, idempotent, provenance widened |
| Known failing test | **now passes for the right reason** |
| Evidence levels | 4, enforced in code and tested |
| API endpoints | 3, on the real `CompanyBrainBenchmark` graph |
| Tests | **207 unit + 83 integration, all passing**, both exit 0 |
| Evaluation | 6/6 behaviour cases; **document recall 2/8** |
| Day 1 smoke graph | **byte-identical**, untouched |

---

## 2. Step 0 — repository and baseline

### Baseline recorded before any change

```text
python -m pytest tests/unit -q                      126 passed      exit 0
python -m pytest tests/integration --require-graph   38 passed,
                                                      1 failed      exit 1
  FAILED test_benchmark_graph.py::test_no_unresolved_duplicate_entities
```

The known failure was carried forward deliberately, not hidden.

### Git initialized safely

Not a repository at the start. `.gitignore` was reviewed first, then
`git add -A --dry-run` was inspected before anything was staged, and the
exclusions were checked individually:

| Path | `git check-ignore` |
| --- | --- |
| `.env` | IGNORED |
| `.venv/Scripts/python.exe` | IGNORED |
| `data/benchmark/cache/documents/…json` | IGNORED |

39 files in the first commit, none over 1 MB, `.env` untracked — verified
with `git ls-files --error-unmatch .env` after committing. Two commits now
exist; nothing was reset or overwritten.

### Schema re-verified, not assumed

Confirmed against the live graph before writing any query:

```text
(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
(:__Entity__)-[:RELATES]->(:__Entity__)
```

`PART_OF` runs document → chunk. Semantic types live in `RELATES.rel_type`;
no `:DEPENDS_ON` physical edge type exists. Graph sizes at start:
smoke 9 nodes / 1 document, benchmark 575 nodes / 30 documents / 321
entities / 186 `RELATES`.

---

## 3. Step 1 — entity merges

### Evidence inspected first

| Entity | id | docs | RELATES | spans |
| --- | --- | --- | --- | --- |
| `Hosted` (Service) | `hosted__service` | 3 | 8 | yes |
| `hosted service` (Service) | `hosted_service__service` | 1 | 0 | yes |
| `Tomas Rivera` (Person) | `tomas_rivera__person` | 1 | 0 | yes |
| `Tomás Rivera` (Person) | `tomás_rivera__person` | 2 | 0 | yes |

Both `Rivera` entities appear in the same document
(`dsid_9c63777c7`), which is direct evidence of one person written two
ways. `Hosted` also exists as a **Component**, which R3 keeps separate.

### The operation

[`scripts/merge_entities.py`](../scripts/merge_entities.py), dry-run by
default. Properties, all tested:

- **Scoped** — acts only on entity ids resolved from a `propose_merges()`
  group in one named graph. No `delete_all`, no re-ingestion, no
  label-wide statement.
- **Idempotent** — re-pointing uses `MERGE`, so no duplicate edge can be
  created; a second `--apply` reports "no merge groups" and exits 0.
- **Lossless** — every incoming and outgoing `RELATES` edge is re-pointed
  with its properties; `MENTIONED_IN` edges are re-pointed so provenance
  survives; `spans` and `source_chunk_ids` are unioned.
- **Rule-governed** — only `propose_merges()` output is eligible, so R1
  (groundedness), R3 (same type) and R5 (specificity) all apply.
- **Reversible in principle** — the duplicate's name is kept in `aliases`,
  so the old spelling still resolves.

### Result

```text
entities  321 -> 319
RELATES   186 -> 186   (unchanged; the duplicates had none)
mentions 1151 -> 1150  (one de-duplicated: both Rivera nodes shared a chunk)
```

| Survivor | Alias kept | Documents | RELATES |
| --- | --- | --- | --- |
| `Hosted` (Service) | `hosted service` | 3 → **4** | 8, all preserved |
| `Tomas Rivera` (Person) | `Tomás Rivera` | 1 → **2** | 0 |

Provenance **widened**, never narrowed. `Hosted` (Component) untouched.
A second `--apply` run is a clean no-op.

### Gate

```text
FAILED test_no_unresolved_duplicate_entities   ->   PASSED
```

Green because the duplicates are genuinely gone, not because the test was
weakened. 16 new regression tests in
[`tests/integration/test_entity_merge.py`](../tests/integration/test_entity_merge.py)
cover the survivors, the aliases, widened provenance, preserved edges,
absence of dangling edges, R3 holding, and deterministic survivor choice.

### A correction to the Day 2 report

Day 2 described `Redwood Inference` as a Team/Service pair. It is in fact
**three-way**: Service (3 documents), Team (3), Customer (1). Day 2 missed
the Customer because it appears in only one document and the listing showed
only cross-document entities. Left unmerged, as instructed — nothing in the
source resolves it, and R3 forbids merging across types.

---

## 4. Step 2 — evidence policy

Full policy in [`docs/evidence-policy.md`](../docs/evidence-policy.md),
implemented in [`scripts/evidence.py`](../scripts/evidence.py).

### `RELATED_TO` investigated before any rule was written

All 85 `RELATED_TO` edges were read and matched against dependency
vocabulary (`depends on`, `requires`, `relies on`, `needed by`,
`prerequisite`, `breaks if`, `blocked by`, …).

**Zero matched.** What they contain instead:

| Family | Share | Example from the graph |
| --- | --- | --- |
| Someone speaking | 22% | "Diane Cho inquires about the feasibility of the demo" |
| Co-occurrence | 13% | "Console and billing can be part of a ticket that spans multiple systems" |
| Escalation | 6% | "SRE is looped in to assist Platform → Private Deployments" |
| Collaboration | 4% | "Finance Ops and CSM work together to review token consumption" |
| Contact channel | 1% | "Priya Patel can be reached on Slack via the handle @priya.cs" |

So `RELATED_TO` is not treated as dependency evidence — a measured
conclusion, not an assumption. The edges are **kept** and returned as
context, clearly marked.

### Levels

| Level | May support impact? |
| --- | --- |
| `source_supported` — reviewer confirmed source, predicate and target | yes |
| `extracted_not_verified` — fact and provenance, binding unchecked | yes, labelled |
| `weak_contextual` — generic predicate, or a fact describing collaboration/speech/co-occurrence | **no** |
| `unverifiable` — no fact, or no reachable document | **no** |

`source_supported` is never assigned automatically.

### Impact needs two things, not one

```python
DEPENDENCY_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
```

`OWNS` and `MEMBER_OF` describe responsibility; `INVOLVES` describes
presence. Neither says what breaks, so both are excluded. This is what
keeps the Day 2 mis-bound edge `(Oncall SRE) -[OWNS]-> (Redwood API)` out of
impact results — verified as a behaviour case in §7.

---

## 5. Step 3 — retrieval layer

[`scripts/retrieval.py`](../scripts/retrieval.py). Seven named queries; a
caller picks one by name and supplies values as parameters. **No
caller-supplied text ever reaches Cypher.**

| Cap | Value |
| --- | --- |
| hops | default 2, **hard cap 3** |
| results | default 25, max 100 |
| query text | 200 chars (2000 for entity linking) |
| traversable types | `DEPENDS_ON`, `PART_OF_SYSTEM`, `AFFECTS` only |

All five required capabilities are implemented: entity lookup, one-hop
relationships, bounded traversal, evidence lookup, and ambiguity reporting.

Tests assert that no named query contains `CREATE`, `DELETE`, `DETACH`,
`SET`, `MERGE`, `REMOVE` or `DROP`, that only `impact_paths` interpolates
anything (a `validate_hops()`-checked integer), and that an unknown query
name is refused.

### A correctness fix found while testing

The traversal is undirected, so a two-hop result can be two edges pointing
*into* the same middle node:

```text
(Redwood API)-[PART_OF_SYSTEM]->(Redwood Inference)
(Customer Success)-[PART_OF_SYSTEM]->(Redwood Inference)
```

That makes Redwood API and Customer Success **siblings under one system**,
not a dependency chain — but a naive traversal reports it as a two-hop
impact path. `_path_shape()` now classifies each path as `chain`,
`converging`, `diverging` or `mixed`, and only `chain` can support an
impact claim.

Effect on a real query (`Redwood API`, 2 hops): **12 paths found, 8
downgraded**, 4 genuine. Without this, two thirds of the reported "impact"
would have been false.

### Two FalkorDB specifics worth recording

- `startNode(r)` cannot appear as a node inside a `MATCH` pattern;
  endpoints must be bound in a `WITH` first.
- A named variable-length edge variable (`-[rels:RELATES*1..2]-`) fails
  with *"expected List but was Edge"*; `relationships(path)` works.

---

## 6. Step 4 — API

[`scripts/api.py`](../scripts/api.py). FastAPI 0.143.2.

```powershell
python -m uvicorn scripts.api:app --port 8000
```

| Endpoint | Behaviour |
| --- | --- |
| `GET /health` | Reachability and counts. Tested to contain no credential-shaped string. |
| `GET /entities/search?q=&type=&limit=` | Candidates with aliases and document counts. |
| `POST /investigations/impact` | Resolve → bounded retrieve → graded result. |

### Example

Request:

```json
{"question": "Redwood API", "hops": 2}
```

Response (abridged):

```json
{
  "resolved_entity": {"id": "redwood_api__service", "name": "Redwood API",
                      "type": "Service", "document_count": 1},
  "summary": "3 path(s) suggest Redwood API is connected to 3 entities worth
              reviewing: AWS Marketplace, Redwood Inference, customer. These
              are candidates for review, not confirmed breakages; each
              carries its supporting fact and source document.",
  "impact_candidates": [{
    "hops": 2, "path_shape": "chain", "evidence_level": "extracted_not_verified",
    "entities": [{"name": "Redwood API"}, {"name": "Redwood Inference"},
                 {"name": "AWS Marketplace"}],
    "relationships": [{
      "rel_type": "PART_OF_SYSTEM",
      "fact": "(Redwood API, PART_OF_SYSTEM, Redwood Inference): Redwood API
               is a core system endpoint evaluated during go-live.",
      "evidence_level": "extracted_not_verified",
      "supports_impact_claim": true,
      "provenance": {
        "document_ids": ["erb:confluence:dsid_9c8cb10d65324c03a8ededbd98c1b058"],
        "source_types": ["confluence"],
        "document_titles": ["Go-Live Protocols: Cross-Org Communications & Escalation"]
      }}]
  }],
  "context_relationships": [{
    "source": {"name": "Oncall SRE"}, "rel_type": "OWNS",
    "target": {"name": "Redwood API"},
    "evidence_level": "extracted_not_verified",
    "supports_impact_claim": false
  }],
  "limitations": ["...", "3 path(s) were found but excluded from impact: their
                   edges do not form a consistent direction..."]
}
```

Every response carries `limitations`. Error handling: 400 (no input, bad
type), 404 (unknown id), 422 (hops out of range, overlong query), 503
(graph unavailable). An ambiguous name returns candidates and assesses no
impact. A missing entity abstains and says so.

A test asserts no response contains "will break", "will fail",
"guaranteed", "certainly" or "proves".

---

## 7. Step 5 — evaluation

`python scripts/evaluate_questions.py --json reports/day3-evaluation.json`
→ [`reports/day3-evaluation.json`](day3-evaluation.json)

Eight benchmark questions linked to the 30 ingested documents, plus six
behaviour cases.

### Behaviour cases: 6/6 pass

| Case | Result |
| --- | --- |
| Direct relationship | 2 one-hop dependency relationships, all with facts |
| Multi-hop path | 2 direction-consistent 2-hop paths; 10 downgraded |
| Missing entity | no entity, no candidates, abstains |
| Ambiguous entity | 3 candidates returned, none chosen |
| `RELATED_TO` not a dependency | 22 edges examined, **0** impact-eligible |
| Known wrong-target edge | `(Oncall SRE)-[OWNS]->(Redwood API)` **excluded** from impact |

### Benchmark questions: document recall 2/8

| Question | Type | Linked entities | Recall |
| --- | --- | --- | --- |
| qst_0025 latency escalation threshold | basic | — | MISS |
| qst_0033 audit log retention | basic | Private | MISS |
| qst_0041 cross-region failover | basic | Hosted | **HIT** |
| qst_0074 invalid tool schemas | basic | — | MISS |
| qst_0089 runtime precision settings | basic | runtime | **HIT*** |
| qst_0125 autoscaling formula | basic | — | MISS |
| qst_0189 installer provenance | semantic | — | MISS |
| qst_0232 tool-result merge policy | semantic | — | MISS |

\* qst_0089 matched a generic `runtime` Service entity. The document was
reached, but by a coincidental lexical match rather than meaningful
retrieval. Counting it as a hit is generous.

**Evidence integrity was perfect where evidence existed:** 14 claims
inspected, **0 without a fact, 0 without provenance**. Five questions
abstained cleanly rather than guessing.

### Why recall is low — the real finding

The entity vocabulary does not cover what these questions ask about:

```text
Person 121 · Service 52 · Team 44 · Component 34 · Incident 24
Customer 22 · Project 14 · Decision 7 · Unknown 1
```

The graph holds **organisational** entities — who owns what, which team
escalates to which. The questions ask about **technical content** inside
documents: "the three runtime precision settings", "the autoscaling
formula", "the minimum cache TTL". The Day 2 ontology never asked for those
as entities, so they do not exist as nodes.

**This is a scope mismatch, not a broken retriever.** These benchmark
questions test document QA; this layer does entity and dependency
retrieval. The honest conclusion is that the two measure different things,
and 2/8 should not be read as "the API is 25% accurate". Closing the gap
needs chunk-level text retrieval alongside the graph, which Day 3 did not
ask for and which is not built.

Eight questions is a smoke evaluation. No benchmark-wide accuracy is
claimed.

---

## 8. Test results, reported separately

```powershell
python -m pytest tests\unit -q
#   207 passed                                           exit 0

python -m pytest tests\integration --require-graph
#   83 integration tests RAN
#   83 passed                                            exit 0

python -m pytest -q
#   290 passed                                           exit 0
```

**No skips, no failures, no xfails.** The `--require-graph` run fails
rather than skipping when the graph is missing — verified separately in the
Day 2 follow-up and unchanged.

Test growth: 126 → 207 unit, 39 → 83 integration.

New test files: `test_evidence.py` (41), `test_retrieval_validation.py`
(40), `test_entity_merge.py` (16), `test_api.py` (28).

---

## 9. Files

### Added

| File | Purpose |
| --- | --- |
| `docs/evidence-policy.md` | The policy, with the measurements behind it |
| `scripts/merge_entities.py` | Scoped, idempotent R1–R5 merges |
| `scripts/evidence.py` | Evidence levels, impact eligibility |
| `scripts/retrieval.py` | Allowlisted parameterized Cypher |
| `scripts/api.py` | FastAPI endpoints |
| `scripts/evaluate_questions.py` | The evaluation harness |
| `reports/day3-evaluation.json` | Full evaluation output |
| 4 test files | 125 new tests |

### Changed

`scripts/entity_resolution.py` (unchanged logic; imported by new modules),
`requirements-day1.txt` (fastapi, uvicorn, httpx), `.gitignore` (verified).

### Untouched

Every Day 1 and Day 2 script still works. `CompanyBrainSmokeTest` is
**byte-identical** to its pre-Day-3 state: 9 nodes, 12 edges, 1 document,
6 entities, verified by snapshot diff.

---

## 10. Limitations and blockers

**No blockers.**

1. **The graph answers dependency questions, not content questions.**
   The largest finding of the day. §7 has the detail.
2. **186 relationships over 30 documents is thin.** `Redwood API` has 2
   one-hop dependency edges. Impact results are correspondingly small.
3. **`extracted_not_verified` spans a wide range** — from near-certain to
   mis-bound. Only review separates them, and only the edges audited so far
   carry `verified=True`.
4. **Weakness detection is lexical.** An unusually phrased fact may be
   classified wrongly in either direction. It helps a reader, it does not
   replace reading the source.
5. **Entity linking is substring matching** over a closed vocabulary. It
   misses paraphrases and can match generically, as `runtime` did.
6. **Undirected traversal** is corrected after the fact by `_path_shape()`
   rather than in the query. Correct, but it fetches paths it then discards.
7. **Four source types of nine.** No Jira, Linear or Slack.
8. **`Redwood Inference` is still three entities.** Needs a human decision.
9. **No authentication on the API.** Local prototype only, as scoped.

---

## 11. Definition of done

- [x] Verified duplicate pairs merged safely
- [x] Known integration test green for the correct reason
- [x] API retrieves bounded paths from the real `CompanyBrainBenchmark`
- [x] Every claim carries evidence or is marked uncertain/unverifiable
- [x] Generic `RELATED_TO` cannot produce an impact claim
- [x] Ambiguous names and empty results handled explicitly
- [x] 8 questions audited against their source documents
- [x] Unit and integration results reported separately and honestly
- [x] This report is complete

**Day 1 smoke graph confirmed untouched.**

### Suggested Day 4, for review

1. Add chunk-level text retrieval beside the graph — the gap in §7.
2. Review a sample of `extracted_not_verified` edges and promote the
   correct ones to `source_supported`.
3. Resolve the `Redwood Inference` three-way ambiguity.
4. Consider ingesting Jira/Linear (~500 MB) if work-item impact matters.

**Stopping here for review. No Day 4 work has begun.**

---

> **Addendum:** acceptance criteria 8-11 were added after this report
> was reviewed. See [day3-addendum-criteria-8-11.md](day3-addendum-criteria-8-11.md).
> Two were real gaps, and the follow-up revised two figures in this
> report: cross-type ambiguity affects **15 names**, not one, and only
> **12 of 45** dependency edges have sentence-level source support.
