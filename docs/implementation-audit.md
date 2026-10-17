# Change Impact Radar — Workstream A audit

**Date:** 2026-10-17 · **Read-only.** No file was edited and no graph was written during this audit.
**Graph:** `CompanyBrainBenchmark` · **Health:** `200 ok`, reachable, 319 entities / 30 documents / 186 `RELATES`

---

## 1. The actual API contract

`scripts/api.py` exposes six endpoints. Two are relevant.

### `POST /investigations/impact` → `ImpactResponse`

| Request field | Type | Default |
|---|---|---|
| `entity_id` | `str \| None` | — (preferred over `question`) |
| `question` | `str \| None` | — resolved through entity lookup only, never translated into Cypher |
| `entity_type` | `str \| None` | optional filter |
| `hops` | `int` | `DEFAULT_HOPS`, bounded `1..MAX_HOPS` |
| `limit` | `int` | `DEFAULT_RESULTS`, bounded `1..MAX_RESULTS` |
| `include_context` | `bool` | `True` |

Response: `query`, `resolved_entity`, `ambiguities[]`, `impact_candidates[]`,
`context_relationships[]`, `supporting_documents[]`, `summary`, `limitations[]`.

### `POST /investigations` → `InvestigationResponse` — **the richer one, and the one to build on**

Request adds `mode` (`content|impact|auto`), `entity`, `max_results`,
`hops`, `retrieval_mode` (`lexical|vector|hybrid`).

Response: `question`, `mode_used`, `routing_reason`, **`answer_status`**,
`summary`, `content_evidence[]`, **`impact_paths[]`**, **`edge_evidence[]`**,
`context_relationships[]`, `resolved_entity`, `ambiguities[]`, `claims[]`,
`limitations[]`, `retrieval_metadata`.

### Response states already implemented

`AnswerStatus` (`scripts/investigation.py:165`) is
`answered` · `partial` · `abstained` · `insufficient_evidence`.
These map onto the plan's required states; **no new vocabulary is needed**.
Ambiguity is signalled by `resolved_entity: null` plus a populated
`ambiguities[]`. Graph failure raises **HTTP 503**
`{"error": "graph_unavailable"}` — it is *not* converted into an empty
success. Invalid input raises 400.

### The evidence join — important for the UI

`impact_paths[].relationships[]` carries:
`source`, `target`, `rel_type`, `physical_type`, `evidence_id`,
`evidence_level`, `evidence_reasons`, `evidence_shows_relationship`,
`relationship_evidence`, `verification_status`, `source_grounded`,
`target_grounded`, `supports_impact_claim`, `provenance`, `fact`.

**There is no `evidence_text` on the relationship.** The only text on the
edge is `fact`, which is the **LLM-generated string**, e.g.

> `(indexer, DEPENDS_ON, Origin-mapper): The indexer service calls the origin-mapper service to persist origins into the index JSON.`

Phase G measured **0 of 186** such facts as verbatim source text. A UI that
renders `fact` as a quotation would be presenting model prose as evidence.

The real evidence lives in the sibling array `edge_evidence[]`, joined by
`evidence_id`, carrying `chunk_id`, `document_ids`, `document_titles`,
`source_types` and `passage` (actual source text).

**Contract rule for the UI: join on `evidence_id` and render `passage`.
Never render `fact`.**

Path-level trust fields are already present: `path_evidence_status`,
`claim_status` (`source_backed | inferred_hypothesis | insufficient_evidence`),
`contains_unverified_edges`, `edges_with_relationship_evidence`, `caveat`.

### Safety properties confirmed by reading the code

- Cypher is a **named allowlist** (`NAMED_QUERIES`, 14 entries); `_run()`
  refuses an unknown name. User text is never interpolated — it is bound
  as a parameter or used only for entity lookup.
- Depth and limits are validated server-side (`validate_hops`,
  `validate_limit`); `MAX_HOPS = 3`.
- The semantic predicate is read from `r.rel_type`; the physical type is
  `RELATES`. No query uses a physical `:DEPENDS_ON`.
- `impact_type_gate` is **not imported by any production module** — a test
  asserts this. It remains disabled.

**Gate A is met.** The contract is understood and no change to it is
required for the UI.

---

## 2. Workstream B1 — does the corpus support a real demo?

This is where the audit changes the plan's assumptions.

### The plan's premise is too pessimistic

The plan states the seven-document run found zero composed
strong-impact-eligible relationships, and warns the corpus may not
demonstrate the feature. That finding was about the **experiment graphs**
under the strict gold-set evidence model. On the **production endpoint
against `CompanyBrainBenchmark`**, supported paths do exist:

| Question | `answer_status` | supported paths | `source_backed` |
|---|---|---|---|
| What could break if we change Redwood API? | `partial` | 4 | 2 |
| What depends on Origin-mapper? | `partial` | 2 | 2 |
| What could break if we change Authentication? | `abstained` | 0 | 0 |

So the endpoint works and returns paths. **The question is whether those
paths survive manual inspection.** I inspected every edge.

### The flagship question does not survive inspection

**"What could break if we change Redwood API?"**

`Redwood API → customer → Redwood` is reported `source_backed`,
`all_hops_endpoint_bound`. Its two edges:

- `customer -DEPENDS_ON-> Redwood API` — evidence is an arrow diagram in a
  telemetry checklist: `<customer> -> Redwood API -> response < 1s`. The
  G2.3 gold set labelled this exact construction `not_enough_context`: an
  arrow may denote a call or a sequence, and the document does not say.
- `Redwood -AFFECTS-> customer` — the cited passage is about audit-log
  export intake and **does not state that Redwood affects the customer**.

`Redwood API → Redwood Inference → AWS Marketplace` is
`inferred_hypothesis`, and its first hop is the edge Phase F recorded as
`pf-ebr-003`, where a whole-document search found **no supporting
assertion** at all.

**Conclusion: the flagship demo question produces paths that are not
auditable.** Presenting it as a success would be exactly the failure the
plan forbids.

### `Origin-mapper` is the defensible target, with one caveat

**"What depends on Origin-mapper?"** returns two one-hop paths:

| Edge | Verdict |
|---|---|
| `indexer -DEPENDS_ON-> Origin-mapper` | **Genuinely supported.** Source: *"private-installer/cmd/indexer: indexer changed to call origin-mapper and persist origins into index JSON"* |
| `private-installer -DEPENDS_ON-> Origin-mapper` | **Known false positive.** The caller is the *indexer*; `private-installer` is a path prefix |

### The false positive is not fixable by a bounded change — I tested

My first hypothesis was evidence granularity: the service grades against a
whole chunk, so a name appearing anywhere in it can bind. I tested
chunk-level versus sentence-level grading with the existing, tested
components:

| Edge | whole chunk | best sentence |
|---|---|---|
| `indexer → Origin-mapper` | eligible | eligible |
| `private-installer → Origin-mapper` | eligible | **still eligible** |

At sentence level it binds through a *different* sentence:

> *"Modifies the private-installer indexer job to query multiple artifact registries…"*

Here `private-installer` is a **compound modifier** and the real subject is
the *indexer job*. The G2.2 path-fragment fix catches `/`-delimited
mentions; it cannot catch this. Identifying the grammatical subject needs
parsing, which Phase G explicitly declined and which is not a bounded fix.

**So the two sibling edges are lexically indistinguishable. One is right,
one is wrong, and the validator cannot tell them apart.** That is the
honest state of the system and it must be visible in the demo, not hidden.

---

## 3. Demonstrated defects (not assumptions)

| # | Defect | Evidence | Severity |
|---|---|---|---|
| 1 | No verbatim quote on the relationship object; only the generated `fact` | `evidence_text` absent from relationship keys; Phase G measured 0/186 facts verbatim | **High for the UI** — mitigated by joining `edge_evidence` on `evidence_id` |
| 2 | A known false positive is reported `source_backed` | `private-installer -DEPENDS_ON-> Origin-mapper` | **High** — not bounded-fixable; must be surfaced as a caveat |
| 3 | `claim_status: source_backed` means endpoint-bound, not predicate-verified | Every edge above is `verification_status: extracted_not_verified` while its path reads `source_backed` | **Medium** — the wording invites over-reading |

Defect 3 is the most actionable. The path says `source_backed` while every
constituent edge says `extracted_not_verified`. Both are accurate under
their own definitions, but a reader will not infer that.

---

## 4. Proposed minimal patch — for review before I touch anything

**Backend (small, additive, no policy change):**

1. Add `evidence_passage`, `evidence_document_title` and `evidence_chunk_id`
   to each relationship by joining the `edge_evidence` the service already
   builds. Removes the temptation to render `fact`, and makes each edge
   self-contained. *No new Cypher, no graph write.*
2. Add a per-edge `predicate_verified: bool` plus `predicate_reason`, from
   the **existing tested** `relationship_validator`, run against the edge's
   own passage. This is additive: it does not change
   `supports_impact_claim` or any eligibility decision, so production
   policy is untouched. It lets the UI distinguish *endpoint-bound* from
   *predicate-verified* — the distinction defect 3 currently hides.

**I propose no change to `claim_status`, the predicate allowlist, traversal
or the gate.** `component_anchored` stays out of production.

**Frontend:** no app exists (no `package.json` anywhere outside `.venv`). I
would create the smallest Vite + React page: query form, path display with
predicate labels, evidence panel rendering `passage` + document title, and
explicit empty/ambiguous/error states.

**Demo target:** `Origin-mapper`, presented with both edges and an honest
label on the weak one — plus `Authentication` as the abstention case, which
already works correctly.

---

## 5. Verification performed

- `/health` → `200`, `graph_reachable: true`, `CompanyBrainBenchmark`,
  319 entities / 30 documents / 186 relationships — matches the protected
  baseline.
- Protected graphs read-only, unchanged: `CompanyBrainSmokeTest` 9/12,
  `CompanyBrainBenchmark` 573/1752.
- No file edited, no graph written, no container touched.

**Awaiting review of §4 before proceeding to Workstream B.**
