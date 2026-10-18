# Company Brain — Day 3 Implementation Milestone

**Target date:** 16 October 2026  
**Depends on:** Day 2 dataset graph report reviewed  
**Goal:** Build a small, evidence-grounded retrieval API for dependency and impact investigations on the existing FalkorDB graph. This is a backend milestone; do not build the React frontend today.

## Mission

Turn the current graph into a usable retrieval prototype without pretending that every extracted edge is correct. The API must return useful findings with source evidence, traceable provenance, and explicit uncertainty. A graph path is a lead to investigate, not automatic proof that a change will break something.

## Current facts from Day 2

Use these as starting assumptions, but verify them against the current repository and live graph before coding:

- Benchmark graph: `CompanyBrainBenchmark`; Day 1 synthetic smoke graph is separate and must remain untouched.
- Day 2 report records 30 ingested benchmark documents, 575 nodes, 1,753 edges, 321 entities, and 186 physical `RELATES` edges.
- Semantic relationship types are stored in `r.rel_type`; do not assume `:DEPENDS_ON` is a physical relationship type.
- Provenance uses `MENTIONED_IN` and `PART_OF`; inspect the actual direction and shape before writing queries.
- Every `RELATES` edge is reported to have a `fact` string, but one of three manually audited relationships had the wrong target entity.
- `RELATED_TO` accounts for 85 of 186 semantic relationships and is too generic to support a strong impact claim by itself.
- Two source-verified duplicate pairs remain unresolved: `Hosted` / `hosted service` and `Tomas Rivera` / `Tomás Rivera`.
- The existing integration suite has one intentionally failing duplicate-resolution test.
- The dataset subset contains 30 documents from Confluence, Fireflies, GitHub, and Gmail. Jira/Linear and Slack are absent.
- Day 2 reported no Git repository yet.

Do not assume these facts remain current; verify before making changes.

## Step 0 — Preserve and inspect the existing project

1. Inspect the repository, current branch/status, `.gitignore`, Day 1 report, Day 2 report, tests, and current scripts before editing.
2. If the project is not under Git, initialize Git safely in the existing project directory. Do not overwrite or reset existing work. Inspect `.gitignore` before staging anything. Never commit `.env`, API keys, virtual environments, caches, or large downloaded data.
3. Preserve the Day 1 `CompanyBrain` smoke graph and all existing benchmark data. Never run database-wide cleanup.
4. Record the current test baseline, including failures and skipped tests. Do not hide the known failing integration test.
5. Verify the actual installed GraphRAG SDK and FalkorDB schema. Do not blindly trust stale examples or assumed field names.

## Step 1 — Resolve the known entity-duplicate pairs safely

Apply the existing R1–R5 rules in `scripts/entity_resolution.py` to the two pairs the Day 2 report says were verified against source text:

- `Hosted` / `hosted service` (`Service`)
- `Tomas Rivera` / `Tomás Rivera` (`Person`)

Requirements:

- Inspect the exact source documents and supporting spans before applying either merge.
- Use the project's existing canonicalization and grounding rules; do not add fuzzy merging based only on similarity.
- Do not merge across entity types.
- Preserve source provenance, supporting facts, and every incoming/outgoing edge.
- Use a repeatable, scoped merge operation. It must affect only the intended entities in `CompanyBrainBenchmark`.
- Make the operation idempotent and safe to rerun.
- Do not use `delete_all()` or reset/re-ingest the entire graph merely to perform these merges.
- Add or update integration tests that check the merged entities, preserved relationships/provenance, and duplicate-free state.
- If a safe SDK-compatible merge is not possible without risky direct graph mutation, stop and report the blocker rather than silently rewriting SDK internals.

Also inspect the unresolved `Redwood Inference` entity typed as both `Team` and `Service`. Do not merge it automatically. Record it as an ambiguity unless the source evidence and an explicit rule resolve it.

**Gate:** the known duplicate-resolution test should pass after a valid merge. If it still fails, report the exact remaining pair and evidence.

## Step 2 — Establish relationship-evidence policy

Create a small documented policy for how the retrieval layer interprets graph edges.

### Evidence levels

Use clear levels such as:

- **Source-supported:** the relationship has a supporting `fact` string and source-document provenance, and a reviewer/test has confirmed that the fact supports the stated source, predicate, and target.
- **Extracted, not independently verified:** a supporting sentence exists, but the target/predicate has not been validated.
- **Weak contextual link:** semantic type is `RELATED_TO` or another generic relation with insufficient evidence for a dependency claim.
- **Unresolved/conflicting:** source evidence is missing, contradictory, or the entity binding is ambiguous.

Do not label an edge source-supported merely because `fact` is non-empty. The Day 2 audit found a wrong target despite a plausible supporting sentence.

### `RELATED_TO` policy

- Inspect a sample of `RELATED_TO` edges and their facts.
- Only classify an edge into a more specific predicate when the supporting source text clearly supports that predicate.
- Do not bulk-convert every `RELATED_TO` edge based on guesswork.
- Do not use `RELATED_TO` alone to claim that a change affects or breaks a component.
- Keep unclassifiable edges available for exploratory context, clearly marked as weak.

### Citation and provenance policy

Every returned graph claim must include, where available:

- Source entity and target entity, with types and stable IDs.
- Semantic relationship type (`r.rel_type`) and physical relationship type.
- Supporting `fact` text.
- Source document ID and source type.
- A document title or stable source locator when available.
- Evidence level and reason for that level.

If required provenance is missing, either exclude the claim from impact results or return it explicitly as unverifiable. Never fabricate URLs, timestamps, owners, or other metadata absent from the dataset.

Document this policy in `docs/evidence-policy.md` or the project's existing documentation convention.

## Step 3 — Implement allowlisted Cypher retrieval

Build a small retrieval module using parameterized Cypher queries and an explicit allowlist of supported query types. Do not expose arbitrary user-generated Cypher.

Minimum retrieval capabilities:

1. **Entity lookup:** find candidate entities by normalized name/alias and type, returning stable IDs and provenance.
2. **Direct dependencies/relationships:** retrieve one-hop relationships around a resolved entity, with supporting facts and source documents.
3. **Bounded impact traversal:** explore a configurable, small maximum hop count (default 2; hard cap 3) over an allowlist of meaningful relationship types.
4. **Evidence lookup:** retrieve the source chunks/documents supporting a candidate path.
5. **Ambiguity reporting:** if a name maps to multiple plausible entities, return candidates and ask for clarification instead of choosing silently.

Implementation requirements:

- Inspect actual labels, properties, and edge directions before writing queries.
- Use `r.rel_type` for semantic types on physical `RELATES` edges.
- Follow actual `MENTIONED_IN` and `PART_OF` directions discovered from the graph.
- Keep the Day 1 and benchmark graph names/configuration separate.
- Parameterize values such as entity names, traversal depth where supported, and limits.
- Allowlist relationship types and cap path length and result count.
- Avoid broad unbounded traversals and expensive whole-graph scans on every user query.
- Return deterministic structured data, not a free-form answer at this layer.
- Handle empty results, duplicate candidates, missing facts, and missing provenance explicitly.

Potential response schema (adapt to the existing project conventions):

```json
{
  "query": "What depends on Authentication?",
  "resolved_entities": [
    {
      "id": "stable-entity-id",
      "name": "Authentication",
      "type": "Service"
    }
  ],
  "paths": [
    {
      "entities": [],
      "relationships": [],
      "evidence": [],
      "evidence_level": "extracted_not_verified"
    }
  ],
  "ambiguities": [],
  "limitations": []
}
```

This is a conceptual schema, not a claim that the current graph already has these exact IDs or fields.

## Step 4 — Build a minimal FastAPI endpoint

Use the project's existing stack and conventions. Do not introduce a new framework.

Suggested endpoints (adjust names if a compatible structure already exists):

- `GET /health` — reports API health and whether FalkorDB is reachable, without exposing secrets.
- `GET /entities/search?q=...&type=...` — returns candidate entities and their types.
- `POST /investigations/impact` — accepts a target entity, or a natural-language question that is resolved only through a constrained intent/entity-resolution layer. It must not translate arbitrary user text directly into executable Cypher.

For `POST /investigations/impact`:

1. Validate input and enforce reasonable length/limit bounds.
2. Resolve the target entity. If ambiguous, return candidates instead of silently selecting one.
3. Execute allowlisted parameterized retrieval.
4. Collect supporting source facts and provenance.
5. Return structured paths, impact candidates, evidence levels, and limitations.
6. Do not claim a component will break unless the evidence supports that conclusion.
7. Include stable error responses for invalid input, missing entities, ambiguous entities, database failures, and empty results.

Do not add authentication/SSO, multi-tenancy, a vector database, Redis, Kafka, or autonomous agents in this milestone. Do not build the frontend today.

## Step 5 — Evaluate against 5–10 benchmark questions

Choose 5–10 questions linked to the selected 30 documents. Use the actual `questions` data and linked `expected_doc_ids`/`gold_answer`/`answer_facts` where available.

For each question, record:

- Question ID and text.
- Expected source document IDs.
- Retrieved source document IDs.
- Whether the supporting evidence matches the source.
- Whether each relationship's source, predicate, and target are correctly bound.
- Whether the answer abstains or reports uncertainty when evidence is insufficient.
- Any missing evidence, false positives, or unresolved ambiguity.

Do not invent scores or claim benchmark-wide accuracy from 5–10 examples. Treat this as a small, manually auditable smoke evaluation, not a statistically representative benchmark result.

At minimum include cases that exercise:

- A direct relationship.
- A multi-hop path.
- A missing entity.
- An ambiguous entity name.
- A `RELATED_TO` edge that should not be treated as a strong dependency.
- A relationship whose target is not supported by the source fact, if a suitable example remains in the graph.

## Step 6 — Test and harden

Add tests for:

- Parameterized query behavior and input validation.
- Allowlisted relation types and traversal depth caps.
- Ambiguous entity resolution.
- Empty/no-match results.
- Source provenance and fact inclusion.
- Exclusion or downgrading of weak `RELATED_TO` edges.
- Correct evidence-level assignment.
- Stable API response schema and error handling.
- Duplicate merge idempotency and preservation of provenance/edges.
- Database unavailable behavior.

Run and report separately:

```powershell
python -m pytest tests\unit -q
python -m pytest tests\integration --require-graph
```

Use the actual commands supported by the repository. Report passes, failures, skips, and exit codes separately. The required integration run must not silently skip when the graph is missing.

## Step 7 — Day 3 deliverables

Produce:

- A scoped, repeatable entity-merge operation or a documented blocker.
- `docs/evidence-policy.md` (or equivalent).
- A retrieval module with allowlisted, parameterized Cypher.
- A minimal FastAPI app/endpoints integrated with the existing graph.
- Tests for retrieval, evidence, ambiguity, limits, and errors.
- A reproducible 5–10-question evaluation manifest and results.
- `reports/day3-retrieval.md` containing:
  - Architecture and files changed
  - Actual schema assumptions verified
  - Merge results and unresolved ambiguities
  - API endpoints and example request/response
  - Test commands and full pass/fail/skip summary
  - Evaluation questions and evidence-level findings
  - Known limitations and blockers
  - Confirmation that the Day 1 smoke graph remains untouched

## Explicitly out of scope

- React frontend or graph visualization
- Full benchmark ingestion
- Adding Slack/Jira/Linear documents unless a specific retrieval blocker justifies it and the user approves
- Arbitrary text-to-Cypher
- Autonomous agents
- Production authentication, SSO, or multi-tenancy
- Redis, Kafka, Kubernetes, or cloud deployment
- Claims that the graph proves real-world causality

## Definition of done

Day 3 passes when:

- [ ] The known verified duplicate pairs are merged safely, or a precise blocker is documented.
- [ ] The known integration test is green for the correct reason, not skipped or weakened.
- [ ] The API retrieves bounded paths from the real `CompanyBrainBenchmark` graph.
- [ ] Every returned claim has traceable source evidence or is explicitly marked uncertain/unverifiable.
- [ ] Generic `RELATED_TO` edges cannot independently produce strong impact claims.
- [ ] Ambiguous names and empty results are handled explicitly.
- [ ] 5–10 questions have been manually audited against their source documents.
- [ ] Unit and required integration tests are reported separately and honestly.
- [ ] The Day 3 report is complete and the project stops for user review.

**Priority:** evidence correctness over the number of paths returned. A smaller, auditable impact report is better than a confident answer built from a misleading graph path.
