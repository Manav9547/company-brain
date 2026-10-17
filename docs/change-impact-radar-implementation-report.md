# Change Impact Radar — implementation report

**Date:** 2026-10-17 · **Graph:** `CompanyBrainBenchmark` (read-only)
**Backend:** FastAPI + FalkorDB + GraphRAG SDK · **Frontend:** Vite + React + TypeScript
**`component_anchored` remains disabled and is imported by no production module.**

---

## 1. Status

| | |
|---|---|
| **Implemented** | Backend diagnostic fields; React UI; both demo cases working against the real API |
| **Verified** | 559 unit + 220 integration tests; three UI states live over HTTP; protected graphs unchanged |
| **Not verified** | That the system can distinguish a correct dependency from a lexically identical false one |
| **Blocked** | Nothing |
| **Next action** | Build a small dependency-rich benchmark; the corpus, not the code, is now the limit |

**The honest headline:** the API and UI are implemented and work end to end
on real data. The core product capability — *trustworthy* impact analysis —
is **demonstrated but not proven**, because two sibling edges in the only
good demo path are indistinguishable to the validator and one of them is
wrong. The UI surfaces that rather than hiding it.

---

## 2. Backend architecture as discovered

Six FastAPI endpoints. `POST /investigations` is the richest and the one
the UI uses.

**Request:** `question` (required), `mode`, `entity`, `max_results`,
`hops`, `retrieval_mode`.

**Response:** `question`, `mode_used`, `routing_reason`, `answer_status`,
`summary`, `content_evidence[]`, `impact_paths[]`, `edge_evidence[]`,
`context_relationships[]`, `resolved_entity`, `ambiguities[]`, `claims[]`,
`limitations[]`, `retrieval_metadata`.

**Response states** (`AnswerStatus`, already present — no new vocabulary
was added): `answered` · `partial` · `abstained` · `insufficient_evidence`.
Ambiguity is `resolved_entity: null` plus a populated `ambiguities[]`.
Graph failure raises **HTTP 503** `{"error": "graph_unavailable"}`.

**Safety properties confirmed by reading the code:** Cypher is a named
allowlist (`NAMED_QUERIES`); `_run()` refuses unknown names; user text is
bound as a parameter or used only for entity lookup, never interpolated.
`MAX_HOPS = 3`, limits validated server-side. The semantic predicate lives
in `r.rel_type`; the physical type is `RELATES`.

Full discovery detail: [`docs/implementation-audit.md`](implementation-audit.md).

---

## 3. Files changed and why

| File | Change | Why |
|---|---|---|
| `scripts/investigation.py` | **+80 lines, 0 deletions.** New `_attach_edge_diagnostics`; `_edge_passage` body split into `_build_edge_passage` so the helper can sit beside it | Attach real source text and a predicate check to each edge |
| `tests/integration/test_edge_diagnostics.py` | **new**, 15 tests | Cover the join, fail-closed paths, and that nothing else moved |
| `frontend/` | **new** Vite + React + TS app | No frontend existed (confirmed: no `package.json` outside `.venv`) |
| `docs/implementation-audit.md` | **new** | Workstream A discovery report |

Nothing was deleted or rewritten. No change to `claim_status`,
`supports_impact_claim`, eligibility, the predicate allowlist, traversal,
the type gate, or graph data.

### The five added fields

On each `impact_paths[].relationships[]`:

| Field | Source |
|---|---|
| `evidence_passage` | the `passage` from `edge_evidence`, joined on the edge's own `evidence_id` |
| `evidence_document_title` | first of `document_titles` |
| `evidence_chunk_id` | `chunk_id` |
| `predicate_verified` | `relationship_validator` run on the edge's sentence |
| `predicate_reason` | the validator's own reason string |

**Why they were needed.** The only text on a relationship was `fact` — the
model-generated string, of which Phase G measured **0 of 186** as verbatim
source. A UI rendering `fact` as a quotation would present generated text
as evidence. `fact` is not even declared in the frontend's TypeScript
types, so it cannot be rendered by accident.

**Fail-closed.** With no evidence, no matched id, or no usable sentence,
`predicate_verified` is `false` and the reason says why — explicitly
including *"This does not mean the relationship is false."*

**Validation input is the sentence, not the chunk.** `relationship_sentence`
is preferred over `passage`: grading a whole chunk lets a name occurring
anywhere in it bind.

---

## 4. Demo 1 — Origin-mapper (the real path, with its real flaw)

**Request:** `{"question": "What depends on Origin-mapper?", "hops": 2}`
**Result:** `answer_status: partial`, resolved to `Origin-mapper`, two
supported one-hop paths, both `claim_status: source_backed`.

### Edge A — genuinely supported

```
indexer -DEPENDS_ON-> Origin-mapper
  predicate_verified : true
  verification_status: extracted_not_verified
  document           : "aggregate artifact origins into release index for private-installer"
```

Supporting source text: *"private-installer/cmd/indexer: indexer changed to
call origin-mapper and persist origins into index JSON"*. Manually
inspected and correct.

### Edge B — the known false positive, still reported as verified

```
private-installer -DEPENDS_ON-> Origin-mapper
  predicate_verified : true     ← and this is WRONG
  verification_status: extracted_not_verified
```

The caller is the **indexer**. `private-installer` is a path prefix in one
sentence and a compound modifier in another — *"Modifies the
private-installer indexer job to query multiple artifact registries"* —
where the grammatical subject is the *indexer job*.

**I tested whether a bounded fix catches it. It does not:**

| Grading input | `indexer → Origin-mapper` | `private-installer → Origin-mapper` |
|---|---|---|
| whole chunk | eligible | eligible |
| best sentence | eligible | **still eligible** |

The G2.2 path-fragment rule catches `/`-delimited mentions. It cannot
identify a grammatical subject; that needs parsing, which Phase G
explicitly declined as out of scope.

**So the two sibling edges are lexically indistinguishable. One is right,
one is wrong, and the system cannot tell.** The UI shows both with their
passages and reasons so a reader can judge. A test pins this behaviour:
if a future parser-based check starts rejecting it, that test fails and
the improvement is recorded rather than passing silently.

### The distinction the UI has to carry

Both paths read `claim_status: source_backed` while every edge reads
`verification_status: extracted_not_verified`. Both are accurate under
their own definitions — `source_backed` means every hop had both endpoints
in one sentence — but a reader will not infer that. The UI states it
explicitly above the results and shows an "N of M edges predicate-verified"
chip on every path.

---

## 5. Demo 2 — Authentication (honest abstention)

**Request:** `{"question": "What could break if we change Authentication?"}`

```
answer_status : abstained
resolved_entity: null
ambiguities   : 0
impact_paths  : 0
summary       : "Nothing in the ingested corpus supports an answer to this question."
```

No entity named Authentication exists in the corpus. The system declines
rather than guessing. The UI renders this as a distinct state, worded so it
cannot be read as "nothing depends on it".

## 5b. Third state — ambiguous target

`{"question": "Redwood Inference", "mode": "impact"}` returns
`resolved_entity: null` and three candidates — Team, Service, Customer —
and the UI asks which was meant instead of silently choosing.

---

## 6. Frontend

`frontend/`, Vite 5 + React 18 + TypeScript 5, five source files, no
state-management library, no CSS framework. Dev proxy sends `/api/*` to
`127.0.0.1:8000`, so no host or secret is in client code.

Implemented: query input with examples, loading state, path display with
predicate labels, per-edge evidence panel rendering **only**
`evidence_passage` plus document title and chunk id, separate chips for
path-level claim status and per-edge predicate verification, ambiguity
chooser, honest abstained/insufficient states, and a visible error panel
that states a failure is *not* an empty result.

Accessibility: labelled input, keyboard-operable controls, `role="status"`
on loading, `role="alert"` on errors, visible focus rings, dark-mode
support, 16px gutters.

```
npm run typecheck   → clean
npm run build       → ✓ built in 728ms (149 kB js, 4.2 kB css)
```

No path or quotation is hardcoded anywhere in the UI.

---

## 7. Tests and exact results

| Suite | Command | Result |
|---|---|---|
| Unit | `python -m pytest tests/unit -q` | **559 passed** |
| Integration | `python -m pytest tests/integration --require-graph -q` | **220 passed** (was 205; +15 new) |
| Frontend typecheck | `npm run typecheck` | **clean** |
| Frontend build | `npm run build` | **success** |

No test was skipped, weakened or removed.

`tests/integration/test_edge_diagnostics.py` (15) covers: the five fields
present on every edge; the join being by `evidence_id` and matching
`edge_evidence` exactly; an edge with no evidence failing closed; an
unmatched id failing closed; detail with no usable sentence failing closed;
the passage never equalling `fact` and never starting with the generated
`(subject, PREDICATE, …)` form; **the passage being verbatim in its chunk,
re-read from the graph**; a supported edge verifying; the `private-installer`
case carrying an auditable reason and passage; eligibility and claim status
unchanged; `predicate_verified` independent of `supports_impact_claim`;
path-level `source_backed` not implying per-edge verification; response
still serialising through the API; `/investigations/impact` still working;
and `impact_type_gate` still absent from production modules.

Existing 503 coverage retained: `test_api.py::test_search_returns_503_when_the_graph_is_missing`.

### Live HTTP verification

`uvicorn scripts.api:app --port 8000`, then:

- `GET /health` → `200`, `graph_reachable: true`, 319 entities / 30 documents / 186 relationships
- Demo 1, Demo 2 and the ambiguity case as reported in §4–5b

---

## 8. Protected graphs and frozen artifacts

| Graph | Expected | Verified |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | 9 / 12 / 1 doc / 6 entities / 5 `RELATES` ✅ |
| `CompanyBrainBenchmark` | 573 / 1752 | 573 / 1752 / 30 docs / 319 entities / 186 `RELATES` ✅ |

| Frozen artifact | sha256 (first 24) |
|---|---|
| `reports/phase-g2-gold-set.jsonl` | `2b8716d54c6b868b99d97565` |
| `reports/phase-g2-dependency-pilot.json` | `2e4dbe7b1516af4cf44e98f4` |

No graph was written. No container restarted, rebuilt or recreated. No
ingestion run.

---

## 9. Known limitations

1. **The compound-modifier false positive is unfixed and unfixable
   lexically.** `private-installer → Origin-mapper` reports
   `predicate_verified: true` and is wrong. Fixing it needs dependency
   parsing or an LLM adjudication step.
2. **`predicate_verified: false` can mean "not checkable".** It is a
   diagnostic, not a truth claim, and every reason string says so.
3. **The corpus is the binding constraint.** Across four samples the
   benchmark has yielded very few assertable technical dependencies; the
   only clean demo path is a single one-hop edge. A multi-hop demo cannot
   be shown honestly from this data.
4. **The flagship question does not work.** *"What could break if we change
   Redwood API?"* returns paths whose edges fail manual inspection — an
   arrow in a telemetry checklist, and a passage that never states the
   relationship. It is not used as a demo.
5. **Gemini free-tier quota** blocks further extraction: the last
   seven-document run lost 21 of 86 chunks to 429s.
6. **Validation is lexical.** No parsing, so passive voice and compound
   modifiers are misread.
7. **No automated frontend test runner.** Typecheck and build pass; UI
   behaviour was verified manually against the live API. Adding Vitest +
   Testing Library would be the next step.

---

## 10. Next blockers

**A small dependency-rich benchmark is the next milestone**, as the plan
anticipated. The code path from question to cited evidence now works; what
is missing is source material that states runtime dependencies between
named components. Ten to fifteen documents of architecture notes or
service READMEs would exercise multi-hop traversal and give the type gate
something to be evaluated against.

Second, and cheaper: **an adjudication step for the compound-modifier
class**. A single LLM call per candidate edge asking "which entity is the
grammatical subject?" would likely separate the indexer case from the
private-installer case. It should be evaluated offline against the gold
set before being trusted.

---

## 11. Reproduction

```bash
# backend
python -m uvicorn scripts.api:app --reload --port 8000
python -m pytest tests/unit -q
python -m pytest tests/integration --require-graph -q

# frontend
cd frontend && npm install
npm run typecheck && npm run build
npm run dev          # http://localhost:5173, proxies /api to :8000
```

Credentials come from the git-ignored `.env`. No key appears in any
artifact, log or client bundle.
