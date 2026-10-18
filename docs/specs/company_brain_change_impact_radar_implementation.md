# Company Brain — End-to-End Change Impact Radar Implementation Plan

**Purpose:** Turn the existing Company Brain backend into a credible, working Change Impact Radar demonstration by completing and validating one end-to-end investigation, then building the smallest React UI around the verified API.

**Priority:** End-to-end correctness first; UI second.  
**Target deadline:** EOD October 18, 2026.  
**Implementation mode:** Use Claude Code incrementally, inspecting before editing and preserving the current repository.

---

## 0. Current state and non-negotiable constraints

### Current state

- FalkorDB and the GraphRAG SDK are already integrated.
- Dataset ingestion, entity extraction, graph construction, evidence persistence, relationship validation, and offline impact-gate experiments exist.
- The API already has endpoints including `/health`, `/entities/search`, `/investigations/impact`, `/ambiguities`, `/investigations`, and `/content/search`.
- The physical graph relationship type is `RELATES`; the semantic predicate is stored in `r.rel_type`. Do not query physical types such as `:DEPENDS_ON` unless the actual schema proves they exist.
- Provenance follows the existing graph schema, including `(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)`.
- The `component_anchored` impact type gate is an offline candidate only. It must remain disabled in production during this implementation.
- The latest seven-document generalization run found zero composed strong-impact-eligible relationships. That does **not** prove the API is broken; it means the current corpus has not demonstrated the intended impact use case.
- The latest reported run lost 21 of 86 chunks to Gemini API quota limits. Do not repeat full-corpus ingestion or spend the deadline on broad extraction retries.
- At last verification, 559 unit tests and 205 integration tests passed; rerun the relevant tests after changes.
- Protected graphs:
  - `CompanyBrainSmokeTest`: 9 nodes / 12 edges; 1 document, 6 entities, 5 `RELATES` edges.
  - `CompanyBrainBenchmark`: 573 nodes / 1752 edges; 30 documents, 319 entities, 186 `RELATES` edges.
- The Phase C artifact and gold-v1 are frozen and hash-verified. Do not overwrite them.

### Hard constraints

1. **Inspect before changing.** Read the current endpoint implementation, schema helpers, frontend structure, tests, and configuration first.
2. Preserve existing work. Make small, scoped changes; no broad rewrites.
3. Do not run full-corpus ingestion or repeat expensive extraction experiments.
4. Do not restart, rebuild, recreate, reset, or delete Docker/FalkorDB resources as part of this task.
5. Do not write to protected graphs. Use an existing isolated experiment graph or a clearly named disposable test graph only if a graph write is essential and the current graph setup makes that safe.
6. Do not enable `component_anchored` in production.
7. Never fabricate an edge, quote, source, metric, or successful test. If a synthetic fixture is needed, label it clearly as demo/test data and keep it separate from real corpus results.
8. Keep secrets in environment variables; never print or commit API keys. Do not assume a consumer Gemini subscription provides API quota.
9. Never treat an API/database connection error as an empty graph or as “no relationships found.” Fail loudly and report the cause.
10. Do not weaken, delete, or silently skip tests to get a green suite.

---

## 1. Deliverable

Complete one verifiable user journey:

> A user asks: **“What could break if we change [a real, supported technical component]?”**

Company Brain should:

1. accept the investigation query;
2. identify and disambiguate the target entity, or ask the user to choose if ambiguous;
3. retrieve a bounded, policy-filtered impact path using FalkorDB-native Cypher;
4. attach source-backed evidence to every displayed relationship;
5. distinguish supported, uncertain, and rejected/unsupported claims;
6. explain when evidence is insufficient instead of inventing an impact path;
7. return a stable response through FastAPI; and
8. render the result in a minimal React interface with a readable path and evidence panel.

A successful demo is not simply a graph visualization. It must demonstrate that the path is technically meaningful and that each edge can be audited back to source evidence.

---

## 2. Workstream A — Audit the existing backend before editing

### A1. Inspect the current implementation

Locate and read:

- the FastAPI app and route for `/investigations/impact`;
- the investigation service/retrieval implementation;
- all Cypher used by impact retrieval;
- evidence lookup and source/citation assembly;
- entity search and ambiguity handling;
- response schemas/models;
- relevant unit and integration tests;
- graph connection/configuration code; and
- existing frontend app, package manager, routes, and API client, if any.

Do not assume filenames or endpoint response shapes. Discover them in the repository.

### A2. Write down the actual contract

Record:

- request fields and defaults;
- response fields;
- graph name used by each path;
- how the target entity is resolved;
- how depth and result limits are bounded;
- which semantic predicates are considered for impact;
- how each relationship is checked;
- how evidence is attached;
- what happens for ambiguous targets, no evidence, and database/API errors.

Keep the audit concise. Save it as `docs/implementation-audit.md` only if a comparable current document does not already exist.

### A3. Verify health without modifying graph state

- Call `/health`.
- Verify FalkorDB connectivity independently.
- Run read-only checks against the intended graph.
- Confirm the protected graph counts above, where available.
- Do not interpret connection failures as empty results.
- Do not create or mutate data merely to make a smoke test pass.

**Gate A:** Do not start frontend integration until the real API request and response contract is understood.

---

## 3. Workstream B — Make one investigation trustworthy

### B1. Use real evidence first

Choose a target only if the current graph contains it and source evidence supports meaningful technical relationships.

- Search existing entities and content.
- Inspect the source chunks for candidate relationships.
- Confirm the subject, predicate, object, direction, modality, and entity identity.
- Prefer a small, auditable path over a broad path with weak edges.
- Do not promote `RELATED_TO`, `MEMBER_OF`, `OWNS`, `INVOLVES`, or `PROCURED_VIA` to technical dependency merely because they connect two nodes.
- The existing strong-impact predicate set is `DEPENDS_ON`, `PART_OF_SYSTEM`, and `AFFECTS`; preserve the current production policy unless a separately reviewed, tested change is essential.

If the current corpus has no valid impact path, **do not invent one**. Return a clear insufficient-evidence result and record that the corpus cannot yet demonstrate the central feature. If a synthetic demonstration is needed, create a separate, explicitly labelled test fixture and never mix its results with benchmark or real-corpus claims.

### B2. Inspect and repair only demonstrated defects

If the existing endpoint fails the contract, fix the smallest root cause. Examples of issues to check—not assumptions that they exist:

- a semantic predicate queried as a physical edge label;
- unbounded or caller-controlled Cypher;
- relationship traversal without checking evidence eligibility;
- evidence attached to the wrong endpoint pair;
- direction lost between graph storage and response;
- ambiguous entity resolution silently choosing one identity;
- missing-evidence relationships displayed as verified;
- database errors caught and converted to empty results.

Use parameterized Cypher. User text must never be interpolated into a Cypher string.

Keep the maximum traversal depth bounded (default depth 2; absolute maximum 3 unless the existing reviewed contract says otherwise). Enforce result limits server-side.

### B3. Preserve an auditable edge contract

For each returned impact edge, expose or internally retain:

- subject entity ID and display name;
- semantic predicate;
- object entity ID and display name;
- relationship/evidence identifier;
- exact source quotation;
- source document/chunk identifier and usable source location;
- evidence/validation statuses;
- reason for inclusion or exclusion;
- ambiguity/modality status when applicable.

Do not claim all these fields are currently present; inspect the schema and add only the minimum missing fields needed for a trustworthy response.

**Eligibility rule:** only show an edge as a verified impact edge when it satisfies the existing production validator/policy. Uncertain or rejected edges may appear in a clearly separated “needs review” section if the current API supports it; otherwise omit them and return an explanatory insufficient-evidence status.

### B4. Define honest response states

Use the existing response model where possible. The API should distinguish:

- `success`: at least one eligible, source-backed impact path exists;
- `insufficient_evidence`: target is known, but no eligible path can be supported;
- `ambiguous_target`: multiple plausible target entities require selection;
- `not_found`: no matching target entity;
- operational failure: graph/API connection or internal error.

Use the repository’s existing status conventions if present rather than adding incompatible alternatives. Operational failures must not masquerade as `success` with an empty list.

### B5. Add targeted tests

At minimum, test:

- one supported relationship with exact evidence;
- one unsupported `RELATED_TO` relationship excluded from strong impact;
- an edge with missing evidence rejected or marked uncertain;
- ambiguous target does not silently resolve;
- missing/unknown types fail closed if a type gate is exercised in an offline test;
- traversal depth and result count are bounded;
- query input cannot change the Cypher structure;
- empty evidence is distinguished from a database connection failure;
- API response includes stable identifiers and source evidence;
- the `component_anchored` gate remains absent from production imports and disabled.

Use mocks/unit tests for policy logic and the existing graph integration setup for database behavior. Do not add a new test skip to conceal a real failure.

**Gate B:** The endpoint passes targeted tests and one manually inspected investigation has an auditable result—or it correctly returns `insufficient_evidence`, with the corpus limitation documented.

---

## 4. Workstream C — React demo UI

Only begin after Workstream A confirms the real API contract.

### C1. Inspect the current frontend

- Reuse the existing React/Vite/Tailwind/ShadCN setup if present.
- Reuse the existing API base URL and configuration conventions.
- Do not recreate the project or replace the frontend stack.
- Do not introduce a new state-management library for this small workflow.

If no frontend exists, create the smallest React app consistent with the repository’s established setup and package versions.

### C2. Build one focused page

Suggested layout:

**Header**
- Company Brain
- “Change Impact Radar”
- API/graph connection status, only if it can be checked reliably

**Investigation form**
- query or target entity input;
- submit button;
- loading state;
- optional target selection if the API returns ambiguous matches.

**Results**
- a compact ordered path such as `Authentication Service → Token Service → API Gateway`;
- predicate label on every edge;
- clearly visible evidence status;
- depth/path explanation, if supplied by the API.

**Evidence panel**
- exact source quote;
- source/document identifier;
- relationship direction and predicate;
- validation status/reason;
- link or source location only when the backend supplies a valid one.

**Empty/error states**
- insufficient evidence;
- ambiguous target;
- no matching entity;
- backend unavailable;
- request timeout.

Do not display an unsupported path as a confident result. Avoid invented confidence percentages. Use simple status labels grounded in backend fields.

### C3. Frontend quality requirements

- Responsive layout suitable for a laptop demo.
- Clear loading, success, empty, and error states.
- Accessible labels and keyboard-operable controls.
- No secrets in client code.
- No hardcoded impact paths in the production UI.
- If a synthetic fixture is used for a demo, label it conspicuously as sample data.
- Do not build a generic chat interface unless it is already part of the app and directly supports this workflow.

### C4. UI tests and verification

At minimum:

- form submits to the real API;
- loading state appears;
- successful path renders with evidence;
- insufficient-evidence response is explained honestly;
- ambiguous target offers a choice when supported by the API;
- API errors are visible and do not look like empty successful results;
- no source quotation or path is fabricated in the UI.

**Gate C:** A person can submit an investigation, understand the result, inspect its evidence, and understand when the system cannot answer.

---

## 5. Workstream D — End-to-end verification

Run the following sequence, adapting commands to the repository’s actual package scripts and environment:

1. Unit tests for validator, retrieval, and response logic.
2. Relevant backend integration tests with the intended graph available.
3. Frontend lint/typecheck/build/test scripts that already exist.
4. `/health` and API smoke tests.
5. One end-to-end investigation with the target, every edge, and its source evidence manually inspected.
6. A negative investigation that should return insufficient evidence.
7. A database-unavailable test or mocked failure confirming connection errors are not reported as “no relationships.”
8. Protected graph read-only count verification.

Record exact commands, exit codes, pass/fail/skip counts, graph names, and any environment limitations. Never claim an unrun test passed.

### Protected graph baselines

- `CompanyBrainSmokeTest`: 9 nodes / 12 edges; 1 document / 6 entities / 5 `RELATES`.
- `CompanyBrainBenchmark`: 573 nodes / 1752 edges; 30 documents / 319 entities / 186 `RELATES`.

If these counts differ, stop and investigate before any further writes. Do not “fix” a mismatch by rebuilding, re-ingesting, or resetting a graph.

### Frozen artifacts

- Do not overwrite `reports/phase-g2-gold-set.jsonl` (gold-v1).
- Do not overwrite the frozen Phase C artifact `reports/phase-g2-dependency-pilot.json`.
- Use a new, explicitly named report path for new results and retain existing overwrite guards.

---

## 6. Out of scope for this implementation

Do not spend the deadline on:

- full-corpus ingestion or quota-heavy extraction reruns;
- changing Gemini providers or purchasing API quota without an explicit decision;
- enabling the experimental impact type gate;
- broad ontology redesign or automatic cross-type merges;
- Slack/Jira/Linear connectors;
- Kafka, Redis, Kubernetes, or other new infrastructure;
- deployment work unless a working local demo is already verified;
- polishing unrelated pages or building a general-purpose enterprise chat product.

---

## 7. Required final report

Create `docs/change-impact-radar-implementation-report.md` with:

1. Actual backend/API architecture discovered.
2. Exact endpoint request/response contract.
3. Files changed and why.
4. Investigation example, with graph/source provenance.
5. All returned edges and evidence/validation status.
6. Negative/insufficient-evidence case.
7. Frontend workflow completed.
8. Tests and exact results.
9. Protected graph verification results.
10. Known limitations, including Gemini quota and corpus mismatch.
11. Explicit statement that `component_anchored` remains disabled.
12. Next blockers, if any.

End with a concise status:

- **Implemented**
- **Verified**
- **Not verified**
- **Blocked**
- **Next action**

Do not claim the feature is complete if no valid real-data impact path can be demonstrated. In that case, report the API/UI as implemented but the core product capability as unproven, and recommend a small dependency-rich benchmark as the next milestone.

---

## 8. Suggested Claude Code execution prompt

Use this as the initial instruction to Claude Code:

> Read `docs/` and the existing implementation before editing. Execute the Company Brain implementation plan in this file incrementally. Start with Workstream A only: inspect the repository, identify the actual `/investigations/impact` route and response contract, verify health and read-only graph access, and report the findings plus a proposed minimal patch. Do not edit files or write to any graph until you have reported the audit. Preserve all existing work and constraints in this document. After review, proceed one workstream at a time, testing each change before continuing. Never turn graph/API errors into empty results, never fabricate source evidence, never enable `component_anchored`, and never run full-corpus ingestion. Finish by writing the implementation report with exact test results and limitations.
