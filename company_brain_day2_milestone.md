# Company Brain — Day 2 Milestone: Build a Small, Trustworthy Company Graph

**Target date:** 16 October 2026  
**Depends on:** Day 1 smoke test passing  
**Goal:** Ingest a small, representative subset of EnterpriseRAG-Bench and prove that its real source documents produce a queryable, provenance-aware graph suitable for later Change Impact Radar work.

## Day 2 definition of done

Day 2 is complete only when:

- [ ] The dataset structure and license/usage notes have been inspected before downloading or processing a large amount of data.
- [ ] A small representative subset has been selected based on the dataset's actual structure and available source types.
- [ ] A dataset adapter normalizes selected records without discarding source IDs, timestamps, document type, or available permission metadata.
- [ ] The subset is ingested through the existing GraphRAG SDK path—not through hand-written substitute graph writes.
- [ ] The real graph contains document/chunk/entity/relationship artifacts supported by the SDK's actual schema.
- [ ] Source provenance can be traced from extracted entities or relationships back to the source document.
- [ ] Semantic relationships are inspected and their meanings are consistent with the source text.
- [ ] Entity duplication and cross-document resolution are checked on a few repeated entities.
- [ ] Re-running ingestion does not create duplicate logical documents or duplicate relationships.
- [ ] Tests and a Day 2 report record actual counts, commands, results, and blockers.

## Step 1 — Inspect the dataset before loading it

Use the official dataset resources:

- Repository: https://github.com/onyx-dot-app/EnterpriseRAG-Bench
- Latest releases: https://github.com/onyx-dot-app/EnterpriseRAG-Bench/releases/latest
- Hugging Face dataset: https://huggingface.co/datasets/onyx-dot-app/EnterpriseRAG-Bench
- Quickstart: https://github.com/onyx-dot-app/EnterpriseRAG-Bench/blob/main/quickstart.md

First inspect the current dataset version, file layout, schema, source types, licensing/usage notes, and available metadata. Do not assume counts or formats from old descriptions. Do not download the full corpus for this milestone.

## Step 2 — Select a small subset

Start with approximately **20–50 documents**, adjusting downward if records are unusually large or ingestion costs/time are high. Choose a small but diverse set based on what actually exists in the dataset, ideally including architecture/technical material, decisions, project discussions, and tickets if available.

Keep a manifest of selected records with stable source IDs. Do not fabricate real dataset records or silently mix synthetic smoke-test data into benchmark data. If synthetic records are useful for a separate demonstration, label and store them separately.

## Step 3 — Build a careful adapter

Normalize selected records to the existing ingestion interface. Preserve, when available:

- Stable source/document ID
- Original source type (for example, Slack, email, repository, issue tracker, or document)
- Title and content
- Timestamp/creation or update time
- URL or source locator
- Author/owner metadata
- Permission or access-control metadata

Use nullable fields where the source does not provide metadata. Do not invent missing values. Keep the original record or a reproducible reference to it so provenance can be audited.

## Step 4 — Ingest through the existing SDK

Reuse the proven Day 1 GraphRAG SDK integration. Verify the installed SDK API and schema before changing it.

- Use stable document IDs and SDK-supported update/upsert behavior.
- Retain the ontology fix from Day 1: do not let an ontology field such as `name` overwrite SDK-reserved entity properties.
- Do not replace the SDK with custom graph writes if ingestion fails.
- If a record fails, capture the source ID and error; continue only if the pipeline's error-handling design makes that safe and transparent.
- Do not send confidential or private company information. Use only the public/synthetic benchmark data intended for this project.

## Step 5 — Inspect graph quality

Run read-only Cypher queries against the actual Company Brain graph and record:

- Counts of documents, chunks, entities, and relationships, using labels that actually exist.
- Counts by semantic relationship type. The Day 1 graph reportedly stores semantic types in `r.rel_type` on physical `RELATES` edges; verify this before querying.
- A few example multi-hop paths that are genuinely supported by source documents.
- Entity names/IDs that appear across multiple documents and whether resolution merges them appropriately.
- Missing provenance, dangling references, obvious duplicate entities, and suspicious relationships.
- Whether a user can trace an extracted fact back to its source document.

Do not claim that a relationship is confirmed merely because an LLM extracted it. Label uncertain or inferred relationships accordingly if the current schema supports that distinction; otherwise document the limitation.

## Step 6 — Test reruns and failures

- Re-run ingestion for the same selected subset and compare before/after counts.
- Verify that the second run does not create duplicate logical documents or duplicate relationships.
- Test at least one malformed or incomplete record and confirm that it fails visibly without corrupting the graph.
- Keep cleanup restricted to the dedicated Company Brain graph. Never flush the database or delete unrelated graphs.
- Never print secrets; keep `.env` out of source control.

## Step 7 — Deliverables

By the end of Day 2, produce:

- `scripts/` dataset inspection and ingestion commands, following the existing project conventions.
- A selected-record manifest or reproducible selection configuration.
- Tests for normalization, stable IDs, idempotency, and provenance.
- `reports/day2-dataset-graph.md`, containing:
  - Dataset version/source and inspection findings
  - Subset selection method and actual document count
  - Commands run and package versions
  - Actual node/edge counts and semantic relationship counts
  - Provenance and entity-resolution checks
  - Idempotency results
  - Errors, limitations, and blockers
- A short list of verified graph paths that could later support Change Impact Radar.

## Explicitly out of scope for Day 2

- React frontend or graph visualization
- Live Slack, Gmail, GitHub, or Jira connectors
- Full benchmark ingestion
- Change Impact Radar API or report generation
- Free-form text-to-Cypher
- Autonomous multi-agent workflows
- Redis, Kafka, Kubernetes, or production deployment
- Claims about benchmark accuracy or performance without a defined evaluation

## Completion summary

At the end, report what passed, what failed, what remains uncertain, and whether the graph is ready for Day 3 retrieval work. Do not begin Day 3 automatically; stop for user review.

**Priority:** correctness and traceability over corpus size. A small graph with reliable provenance is more useful than a large graph with duplicate entities or unsupported relationships.
