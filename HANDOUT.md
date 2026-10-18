# Company Brain — session handout

**Written for:** the next session picking this project up cold.
**Last verified:** 2026-10-18 · **Commit:** `e5a8178` · working tree clean
**Test baseline:** 955 passing, 1 skipped (`tests/unit tests/integration --require-graph`)

> **Sections 8 and 9 predate 2026-10-18.** Everything shipped that day —
> the agent, `POST /ask` and `/ask/stream`, the React Ask view, graph
> exports — is described in `README.md` and in the four reports listed
> under §11. The architecture, constraints, policy constants and known
> defects below are all still accurate.

Read §1 and §2 before touching anything. §3 is the map. §9 is what to do next.

---

## 1. What this is, in one paragraph

Company Brain answers *"what could break if we change X?"* over a corpus of
internal company documents, by building a knowledge graph and **refusing to
answer unless it can cite the source sentence**. It was built for the
FalkorDB Graph Hacks hackathon (Track 3). The engineering is in good shape.
The honest problem is that the benchmark corpus barely contains the
relationships the product is designed to find, so the central capability is
**demonstrated but not proven**.

Most of the work since Phase G has been about one question: *when the system
says a dependency exists, can you check it?* The answer is now "usually, and
you can see exactly when not".

---

## 2. Non-negotiable constraints

These have held across every phase. Breaking one silently is the worst
failure mode available here.

| Constraint | Why |
|---|---|
| **Never write to `CompanyBrainSmokeTest` or `CompanyBrainBenchmark`** | Protected baselines: 9/12 and 573/1752. Verify before and after any work |
| **Never restart, rebuild or recreate the Docker container** | It has **no mounted volume**. Data survived one outage by luck of the writable layer; a recreate destroys everything |
| **Never run full-corpus ingestion** | Gemini free tier; the last 7-document run lost 21 of 86 chunks to 429s |
| **Never fabricate an edge, quote, metric or test result** | The whole project is an argument about evidence |
| **Never treat a connection error as an empty result** | A 503 and "nothing depends on this" must never look alike |
| **Never render `fact` as a quotation** | It is model prose. 0 of 186 measured verbatim |
| **Never mark anything `human_reviewed` without a human** | Tests enforce this |
| **Never enable `component_anchored`** | Offline experiment; a test asserts no production module imports it |
| **Don't weaken or skip tests to get green** | Tightening an assertion is fine; loosening is not |
| **Secrets stay in `.env`** (git-ignored; `.env.example` has placeholders) | — |

---

## 3. Architecture

```
EnterpriseRAG-Bench subset (30 docs, cached under data/benchmark/cache/)
        │
        ▼  graphrag_sdk 1.4.0  (loader → chunker → extract → prune → resolve → write)
FalkorDB  localhost:6379   container "company-brain-falkordb"  NO VOLUME
        │
        ├── (Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
        └── (:__Entity__)-[:RELATES {rel_type, fact, spans, ...}]->(:__Entity__)
        │
        ▼  scripts/retrieval.py      14 named allowlisted Cypher queries, MAX_HOPS=3
           scripts/investigation.py  routing, evidence grading, trust contract
           scripts/api.py            FastAPI, 6 endpoints, port 8000
        │
        ▼  frontend/                 Vite 5 + React 18 + TS, port 5173, proxies /api
```

**Critical schema fact:** the physical edge type is always `RELATES`. The
semantic predicate lives in `r.rel_type`. **There is no `:DEPENDS_ON` edge
type.** Querying one returns nothing and looks like an empty result.

**Models:** `gemini/gemini-3.5-flash-lite` (LLM),
`gemini/gemini-embedding-001` dim 256 (embeddings), via LiteLLM.

---

## 4. The graphs

| Graph | Nodes | `RELATES` | What it is |
|---|---|---|---|
| **`CompanyBrainSmokeTest`** | 9 | 5 | **PROTECTED.** Day-1 fixture, 1 doc / 6 entities |
| **`CompanyBrainBenchmark`** | 573 | 186 | **PROTECTED.** 30 docs / 319 entities. The production graph the API reads |
| `CompanyBrainPhaseG2` | 9 | 0 | G2 deterministic fixtures |
| `CompanyBrainPhaseG2Live/2/3` | 147–279 | 2–82 | G2.2 live pilots; `Live3` is the good one |
| `CompanyBrainG23Pilot` / `Baseline` | 137 / 134 | 66 / 28 | Phase C, 5 documents, quote-first vs SDK default |
| `…Part2` | 219 / 248 | 89 / 54 | Phase D run 1 — **discarded**, 41% chunk loss |
| `…Part3` | 251 / 258 | 114 / 66 | Phase D run 2, the reported one |

Experiment graphs are disposable. The two protected ones are not.

---

## 5. Policy constants (where the rules actually live)

```python
# scripts/evidence.py
DEPENDENCY_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}   # impact-eligible

# scripts/relationship_evidence.py
PREDICATE_ALLOWLIST = {AFFECTS, CALLS, DEPENDS_ON, INVOLVES, MEMBER_OF,
                       OWNS, PART_OF_SYSTEM, PROCURED_VIA, RELATED_TO}

# scripts/retrieval.py
MAX_HOPS = 3 ·  MAX_RESULTS = 100 ·  14 named queries, allowlisted

# scripts/evidence_extraction_strategy.py
ENTITY_TYPES = 17 labels; PROMPT_VERSION = "g2.2-quote-first-2"
```

`RELATED_TO`, `OWNS`, `MEMBER_OF`, `INVOLVES`, `PROCURED_VIA` are **never**
technical dependencies. `CALLS` is allowlisted for extraction but is
deliberately *not* impact-eligible.

**Answer states** (`AnswerStatus` in `investigation.py`):
`answered` · `partial` · `abstained` · `insufficient_evidence`.
Ambiguity = `resolved_entity: null` + populated `ambiguities[]`.
Graph failure = **HTTP 503** `{"error": "graph_unavailable"}`.

---

## 6. The findings that shaped everything

Each was measured, not assumed. If you are tempted to redesign something,
check whether one of these already explains why it is the way it is.

**1. Extraction invents evidence.** `GraphExtraction` builds each edge's
`fact` from the model's own prose. **0 of 186 edge facts are verbatim
source text.** The `spans` property doesn't rescue it: resolving all 186
offsets, 10 quote both endpoints, 42 quote one, **134 quote neither**.
This is the root cause everything after Phase G responds to.

**2. A quote-first extractor fixes capture.** Asking the model for an exact
quote and checking it works: **100%** exactness on the G2.2 pilot, 93–97%
on later runs. The risk I predicted (models won't copy exactly) did not
materialise.

**3. Exactness is necessary, not sufficient.** Of 83 exact quotes, 26 named
only one endpoint and only 4 carried a predicate cue. A verbatim quote
routinely fails to state the relationship attached to it.

**4. The SDK's write counters lie.** `upsert_relationships` increments its
counter whether or not the endpoint `MATCH` found anything — it once
reported 99 relationships created while 2 existed. **Always read back.**

**5. Two SDK traps that cost whole runs.**
`GraphRAG(ontology=None)` installs `DEFAULT_ENTITY_TYPES` and `_prune`
silently drops every other label (55 occurrences → 10 nodes). And
`Document`/`Chunk` are reserved `_STRUCTURAL_LABELS` — an entity typed
`Document` is denied `__Entity__` and collides with provenance nodes.

**6. The corpus is now the limit.** Four samples have produced very few
assertable technical dependencies: predicate distributions run
`RELATED_TO 83 · MEMBER_OF 18 · … · DEPENDS_ON 0`. These are support
runbooks and sales transcripts. **This is the central blocker.**

---

## 7. Known defects — read before "fixing" them

### 7.1 The compound-modifier false positive (open, not bounded-fixable)

`private-installer -DEPENDS_ON-> Origin-mapper` reports
`predicate_verified: true` **and is wrong**. The caller is the *indexer*;
`private-installer` is a path prefix in one sentence and a compound
modifier in another (*"Modifies the private-installer indexer job to
query…"*).

Tested and confirmed unfixable lexically:

| grading input | `indexer → Origin-mapper` | `private-installer → Origin-mapper` |
|---|---|---|
| whole chunk | eligible | eligible |
| best sentence | eligible | **still eligible** |

The G2.2 path-fragment rule catches `/`-delimited mentions only.
Identifying a grammatical subject needs parsing or an LLM adjudication
step. A test pins current behaviour so a future fix gets *recorded*.

### 7.2 `source_backed` is weaker than it sounds
A path reads `claim_status: source_backed` while every edge reads
`verification_status: extracted_not_verified`. Both accurate —
`source_backed` only means every hop had both endpoints in one sentence —
but easily misread. The UI states this explicitly.

### 7.3 Passive voice is refused
*"the events are emitted by the Private control-plane components"* —
direction is read from cue position, so this valid relationship is
rejected. A recall cost in the safe direction.

### 7.4 Entity typing is unreliable
The extractor typed **"5–15 minutes" as `Data`**. Cosmetic today; decisive
if a type gate is ever enabled.

### 7.5 Two tests fail (not skip) without a database
`test_relationship_grading.py::test_the_smoke_fixture_is_untouched` and
`test_trust_contract.py::test_retrieval_mode_is_optional_on_the_unified_endpoint`
query the graph outside the `--require-graph` skip guard. Pre-existing;
both pass when the DB is up.

### 7.6 The flagship demo question doesn't work
*"What could break if we change Redwood API?"* returns paths whose edges
fail inspection — an arrow in a telemetry checklist, and a passage that
never states the relationship. **Don't demo it.** Use Origin-mapper.

---

## 8. What exists and works

### API — `POST /investigations` (the one to build on)

Request: `question` (required), `mode`, `entity`, `max_results`, `hops`,
`retrieval_mode`.

Response: `answer_status`, `summary`, `impact_paths[]`, `edge_evidence[]`,
`resolved_entity`, `ambiguities[]`, `claims[]`, `limitations[]`,
`retrieval_metadata`, `content_evidence[]`, `context_relationships[]`.

**The evidence join:** `impact_paths[].relationships[].evidence_id` →
`edge_evidence[].evidence_id` → `passage`, `chunk_id`, `document_titles`.
Each relationship now also carries `evidence_passage`,
`evidence_document_title`, `evidence_chunk_id`, `predicate_verified`,
`predicate_reason` directly.

### Three verified demo states

| Query | Result |
|---|---|
| `What depends on Origin-mapper?` | `partial`, 2 source-backed paths, real passages |
| `What could break if we change Authentication?` | `abstained` — *"Nothing in the ingested corpus supports an answer"* |
| `Redwood Inference` | ambiguous — 3 candidates (Team/Service/Customer), `resolved_entity: null` |

### Frontend

`frontend/` — Vite + React + TS, 5 source files. `npm run typecheck` and
`npm run build` both clean. `fact` is **not declared in the TS types**, so
it cannot be rendered by accident.

```bash
python -m uvicorn scripts.api:app --reload --port 8000
cd frontend && npm install && npm run dev     # :5173, proxies /api → :8000
```

### Gold set

`reports/phase-g2-3-gold-set-v2.jsonl` — 31 rows, **all human-reviewed and
resolved** by the project owner. Schema separates `source_support` from
`technical_impact_eligible` from `strong_impact_eligible`. Audit history
preserved on every row. `gold-v1` is frozen (`sha256 2b8716d5…`).

### The offline type gate

`scripts/impact_type_gate.py`, three variants. On the gold set,
`component_anchored` removes all 6 false admissions and keeps the 1 true
positive; `strict_allowlist` destroys the true positive. On 7 unseen
documents it changes nothing, because current policy admits nothing there.
**Still disabled.**

---

## 9. What to do next

In priority order. The first item is the one that matters.

**1. Build a small dependency-rich benchmark (the real blocker).**
10–15 documents of architecture notes, service READMEs or design docs that
actually state runtime dependencies between named components. Everything
else is downstream of this. Without it, no multi-hop demo can be honest
and the type gate cannot be evaluated.

**2. Adjudicate the compound-modifier class.** One LLM call per candidate
edge: *"which entity is the grammatical subject?"* Would likely separate
the indexer case from the private-installer case. Evaluate offline against
the gold set before trusting it.

**3. Decide the type gate.** `component_anchored` is the recommendation,
pending (1). Enable behind a flag, default off, recording the composed
decision per path.

**4. Smaller, cheap wins.** Fix the two tests in §7.5 to skip properly.
Add Vitest + Testing Library to the frontend. Human-confirm the 14
AI-backfilled entity types.

**Explicitly out of scope** unless asked: new infrastructure, connectors,
provider changes, ontology redesign, deployment.

---

## 10. Working agreements that have served well

- **Inspect before editing.** Several phases were saved by reading the SDK
  source rather than assuming its behaviour.
- **Verify every number before writing it in a report.** I have twice
  written metrics from memory that were wrong; both were caught by
  re-reading the artifact. Re-read it.
- **Distinguish "not established" from "false" everywhere.** Absence of
  evidence is not evidence of absence, and the reports say so in the
  places where it would be easy to blur.
- **Run dry-runs first.** Every destructive-ish script has `--dry-run`.
- **Back up before modifying review artifacts**, into `reports/backups/`.
- **New results go to new paths.** Frozen artifacts have overwrite guards;
  one was added after discovering the harness would clobber the Phase C
  report, which is also the file defining which documents are already done.

---

## 11. Document map

| Read this | For |
|---|---|
| `docs/change-impact-radar-implementation-report.md` | **Start here.** Current state, API contract, demos |
| `docs/implementation-audit.md` | How the API actually behaves, measured |
| `docs/phase-g-relationship-correctness.md` | The root-cause analysis everything responds to |
| `docs/phase-g2-feasibility-report.md` | SDK extension points and the write-path traps |
| `docs/phase-g2-gold-set-guidelines.md` | The labelling rubric |
| `docs/phase-g2-3-1-phase-d-generalization-report.md` | Latest evaluation, type gate, limitations |
| `docs/evidence-policy.md` | Evidence levels and their meaning |

42 report artifacts under `reports/`, 16 docs, 48 scripts, 31 test modules.

**Frozen — do not overwrite:**
`reports/phase-g2-gold-set.jsonl` (`2b8716d5…`) ·
`reports/phase-g2-dependency-pilot.json` (`2e4dbe7b…`)

---

## 12. Quick verification

Run this first in any new session. If the protected counts differ, **stop
and investigate** — do not rebuild or re-ingest.

```bash
python -m pytest tests/unit -q                         # expect 660 passed
python -m pytest tests/integration --require-graph -q  # expect 295 passed, 1 skipped
python -m uvicorn scripts.api:app --port 8000 &
curl -s localhost:8000/health
# expect: graph_reachable true, CompanyBrainBenchmark, 319 entities,
#         30 documents, 186 relationships
```

Protected baselines: `CompanyBrainSmokeTest` 9 nodes / 12 edges / 1 doc /
6 entities / 5 `RELATES`; `CompanyBrainBenchmark` 573 nodes / 1752 edges /
30 docs / 319 entities / 186 `RELATES`.
