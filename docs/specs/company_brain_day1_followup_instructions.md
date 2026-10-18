# Company Brain — Day 1 Follow-up Instructions for Claude Code

## Context

The Day 1 smoke test passed on 15 October 2026. The report states that:

- FalkorDB 4.22.1 runs locally in Docker.
- GraphRAG SDK 1.4.0 is installed.
- Gemini is configured through environment variables.
- One synthetic architecture-decision document was ingested through the SDK's `update()` API.
- A Cypher query returned four semantic relationships.
- The entities were linked back to the source document through `MENTIONED_IN` and `PART_OF`.
- A second ingestion run made no changes and completed in approximately one second.
- 20 tests passed.

Treat the report as the current implementation record, but inspect the repository and code before relying on any assumption. Do not redo the Day 1 work unnecessarily.

## Instructions

Before starting Day 2, inspect the existing code and make the following small, targeted improvements. Preserve working code and avoid unrelated refactoring.

### 1. Preserve and test the ontology fix

The Day 1 report says an ontology attribute named `name` overwrote SDK entity names and caused entity finalization to remove entities as stubs.

- Locate the exact fix in the current code and explain briefly why it works.
- Add or confirm a regression test that would fail if the reserved-name collision returned.
- Avoid overwriting SDK-reserved fields or changing SDK internals without a documented reason.
- Do not rename or restructure the ontology unless necessary to prevent the collision.

### 2. Document the actual FalkorDB schema

The reported graph uses:

```cypher
MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__)
RETURN a.name AS source, r.rel_type AS rel_type, b.name AS target
ORDER BY rel_type
```

The physical relationship type is `RELATES`; the semantic relationship type is stored in `r.rel_type`.

- Verify this against the current graph and code rather than assuming the report is still accurate.
- Document the labels, properties, relationship types, and provenance edges actually emitted by the installed SDK.
- Add a small, read-only schema-inspection command or retain the existing inspection script if it already provides this information.
- Ensure future queries filter on `r.rel_type` where appropriate. Do not write `:DEPENDS_ON` or similar physical edge patterns unless the actual graph schema proves those edge types exist.

### 3. Confirm ingestion idempotency

- Preserve the stable document identity and SDK-supported update/upsert behavior.
- Ensure the test checks for duplicate logical documents and duplicate relationships, not merely a successful exit code.
- Do not delete unrelated graphs or run destructive database-wide cleanup.

### 4. Keep secrets safe

- Confirm `.env` is ignored by Git and `.env.example` contains placeholders only.
- Do not print or commit API keys, database credentials, or other secrets.
- Do not ask the user to paste secrets into chat.

### 5. Report only verified results

- Run the relevant tests.
- Record exact commands and results.
- Distinguish verified facts from assumptions.
- If the fix already exists and tests cover it, do not duplicate the work.

## Boundaries

Do not start dataset ingestion, frontend work, or Change Impact Radar implementation in this follow-up task. The goal is only to preserve the Day 1 success and prevent known schema/idempotency regressions.

## Expected output

Update `reports/day1-smoke-test.md` only if the current report needs a factual correction. Otherwise, add a concise `reports/day1-follow-up.md` containing:

1. Files inspected or changed.
2. Regression test added or confirmed.
3. Actual schema findings.
4. Idempotency test result.
5. Test commands and outcomes.
6. Remaining risks or blockers.

At the end, summarize the findings and wait for approval before proceeding with Day 2 ingestion.
