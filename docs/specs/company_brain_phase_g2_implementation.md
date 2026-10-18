# Company Brain --- Phase G2 Implementation Plan

## Evidence-Preserving Relationship Extraction with the FalkorDB GraphRAG SDK

**Status:** Implementation specification\
**Scope:** Minimal, reversible proof of concept; not a full benchmark
re-ingestion\
**Target graph:** `CompanyBrainPhaseG2`\
**Protected graphs:** `CompanyBrainBenchmark` and
`CompanyBrainSmokeTest`

## 1. Objective

Phase G found that relationship correctness is primarily an extraction
problem. Generated relationship facts were not verbatim source spans,
and read-time validation cannot reliably reconstruct missing evidence
after extraction.

G2 must determine whether the installed FalkorDB GraphRAG SDK can
preserve independently verifiable evidence for each relationship
occurrence, associate it with the correct source chunk/document, persist
multiple occurrences independently, and prevent unverified relationships
from silently becoming trusted impact evidence.

**Recommended approach:** extend the SDK at a supported extraction hook
if possible. If the SDK merge/write path cannot preserve
occurrence-level evidence, add the smallest custom extraction/write
component needed. Do not replace the whole SDK or migrate away from
FalkorDB.

Microsoft GraphRAG is a design reference for claim-centered extraction
and text-unit provenance, not a framework to import wholesale.

### Non-goals

-   Full re-ingestion of all 30 benchmark documents.
-   Mutating `CompanyBrainBenchmark` or `CompanyBrainSmokeTest`.
-   Changing production impact policy or retrieval defaults.
-   Migrating to Microsoft GraphRAG or replacing FalkorDB.
-   Adding Kafka, Redis, multiple agents, or unrelated infrastructure.
-   Treating an exact quote or LLM confidence score as proof of semantic
    correctness.
-   Marking a relationship human-reviewed without a real human review.

## 2. Phase G baseline to re-check

Use these as reported baseline observations, and verify them before
writing anything: - Benchmark graph: `CompanyBrainBenchmark`. - Smoke
graph: `CompanyBrainSmokeTest`; preserve its existing
invariant/snapshot. - The installed SDK reportedly exposes
`ExtractionStrategy.extract`. - Physical edge type is `RELATES`;
semantic type is stored in `r.rel_type`. Do not assume physical types
such as `:DEPENDS_ON`. - Existing provenance direction reportedly
includes
`(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)`. - Phase
G classified 186 edges as 3 `supported_by_evidence`, 74
`endpoint_binding_only`, 107 `insufficient_evidence`, and 2
negated/hypothetical. - Of 45 dependency-predicate edges, only 2 were
supported by source text in the Phase G audit. - The known
`private-installer -DEPENDS_ON-> Origin-mapper` false positive is a
required regression case: the source says the Indexer calls Origin
Mapper; `private-installer` may only be a path prefix. -
`Redwood Inference` is cross-type ambiguous (e.g. Customer, Service,
Team). Do not auto-merge entities across types. - Extraction is
non-deterministic; tests should check invariants and behavior, not exact
generated graph counts.

## 3. Design principles

1.  Evidence belongs to a relationship **occurrence**, not just a merged
    logical edge.
2.  Keep source quotes separate from model-generated descriptions.
3.  Quote validity is necessary but insufficient: predicate, direction,
    and identity still need validation.
4.  Every newly extracted occurrence starts unverified.
5.  Strong impact analysis fails closed when evidence is missing,
    invalid, ambiguous, negated, hypothetical, contradicted, or
    unverified.
6.  All G2 writes go to a fresh graph.
7.  Prefer supported SDK extension points; avoid monkey-patching
    internals unless unavoidable and documented.
8.  Preserve conflicting evidence occurrences rather than overwriting
    history.
9.  Scores and lexical cues are not probabilities of truth.
10. `human_reviewed` requires a recorded human review action.

## 4. Required initial inspection

### 4.1 Read project artifacts

Inspect: - `docs/phase-g-relationship-correctness.md` -
`reports/phase-g-relationship-ledger.jsonl` - Existing
`relationship_validator.py` and `evaluate_relationships.py` - Existing
Phase G2 notes, if any - Ingestion entry point, tests, graph
schema/Cypher helpers - `.env.example` and `.gitignore`

If a file is absent or located elsewhere, report the actual path. Do not
silently skip it.

### 4.2 Trace the real SDK pipeline

Document source paths/symbols and trace: 1. Document ingestion. 2. Chunk
creation and stable chunk IDs. 3. `ExtractionStrategy.extract`
input/output. 4. Entity resolution. 5. Relationship
merging/deduplication. 6. Serialization. 7. Graph write. 8. Graph
read/reload. 9. Current relationship retrieval.

### 4.3 Feasibility questions

Answer with actual code references: - What is the exact installed
`ExtractionStrategy` interface? - Does the extractor receive original
chunk text and a stable ID? - Can it return structured evidence without
breaking the SDK schema? - Does the SDK merge relationship
occurrences? - Can multiple evidence occurrences be persisted
independently? - Are unknown fields dropped during
serialization/write? - Can evidence be stored as separate
nodes/records? - Can quote/provenance be recovered after reload? - What
is the smallest supported extension point? - If a custom writer is
needed, what narrow boundary should it own? - What SDK-internal patching
would be required and what is the upgrade risk?

**Deliverable:** `docs/phase-g2-feasibility-report.md`. Do not start
full implementation before documenting these findings.

## 5. Proposed evidence data model

Use one evidence record per relationship occurrence, independent of the
merged graph edge.

  -----------------------------------------------------------------------
  Field                               Meaning / validation
  ----------------------------------- -----------------------------------
  `evidence_id`                       Stable ID for one occurrence;
                                      deterministic from source IDs and
                                      normalized occurrence content, or
                                      generated once and persisted

  `document_id`                       Must resolve to source document

  `chunk_id`                          Must resolve to exact source chunk

  `source_quote`                      Exact contiguous substring of that
                                      chunk

  `subject_entity_id`                 Resolved intended subject

  `predicate`                         Normalized predicate from an
                                      allowlist

  `object_entity_id`                  Resolved intended object

  `extraction_status`                 Initially `extracted`

  `quote_status`                      `valid`, `invalid`, or `missing`

  `endpoint_binding_status`           Whether evidence refers to both
                                      intended endpoints

  `predicate_support_status`          Whether evidence supports the
                                      claimed predicate

  `direction_status`                  `supported`, `unclear`, or
                                      `contradicted`

  `entity_identity_status`            `resolved`, `ambiguous`, or
                                      `unresolved`

  `verification_status`               `extracted_not_verified` by default

  `validator_version`                 Version of deterministic validation
                                      rules

  `created_at`                        Timestamp if required; use a
                                      consistent format

  `source_type`                       Optional source family
  -----------------------------------------------------------------------

Optional audit fields: `raw_predicate`, `raw_subject`, `raw_object`,
`extraction_model`, `extraction_prompt_version`, `negation_status`,
`modality_status`, `review_status`, `review_note`,
`supersedes_evidence_id`, `contradicts_evidence_ids`.

### 5.1 Suggested graph representation

Preferred if supported safely: - Retain existing entity nodes and
`RELATES` edges for compatibility. - Add one `RelationshipEvidence` node
per occurrence. - Link evidence to subject, object, source chunk, and
document using explicit relationships, for example: -
`(subject:__Entity__)-[:SUBJECT_OF]->(e:RelationshipEvidence)` -
`(e:RelationshipEvidence)-[:OBJECT_OF]->(object:__Entity__)` -
`(e:RelationshipEvidence)-[:EVIDENCED_IN]->(chunk:Chunk)`

Verify actual labels, direction, and existing provenance schema first.
Do not create misleading duplicate provenance paths. A dedicated
evidence store is acceptable if it better fits the actual SDK and
database design; justify the choice.

A logical edge may have multiple evidence occurrences. One valid quote
must not certify every occurrence or the entire merged edge. For the G2
pilot, use statuses such as: - `source_backed`: all required source,
predicate, direction, and identity checks passed. -
`extracted_not_verified`: extracted but not sufficiently validated. -
`insufficient_evidence`: missing/invalid or inadequate evidence. -
`ambiguous`: entity identity or meaning unresolved. - `contradicted`:
source contradicts the claim. - `human_reviewed`: only after actual
human review is recorded.

Map to existing status vocabulary explicitly if it differs.

## 6. Extraction contract

### 6.1 Conceptual output

This is an illustrative design, not the installed SDK's expected schema:

``` json
{
  "relationships": [
    {
      "subject": "Indexer",
      "predicate": "CALLS",
      "object": "Origin Mapper",
      "evidence_quote": "The Indexer calls Origin Mapper.",
      "chunk_id": "chunk_123"
    }
  ]
}
```

Adapt the real output to the interface verified in Section 4.

### 6.2 Prompt requirements

Require the extractor to: - Extract only relationships explicitly stated
in the supplied chunk. - Copy an exact contiguous quote for every
relationship. - Use only entities grounded in that chunk and resolved
entity candidates. - Preserve source/target direction. - Distinguish
dependency, calls, ownership, membership, mention, procurement, and
generic association. - Mark negated, hypothetical, conditional, planned,
or uncertain statements. - Never infer runtime dependency from
procurement, shared context, headings, file paths, or co-occurrence. -
Return no relationship if no adequate quote exists. - Avoid inventing
entities from path fragments or nearby headings. - Treat model
confidence as a hint, not proof.

The prompt is a first filter, not the final validator.

### 6.3 Pre-write validation

For every occurrence: 1. Validate schema and allowed predicate. 2.
Confirm `chunk_id` is the chunk supplied to the extractor. 3. Require a
non-empty quote. 4. Check exact substring membership in the original
chunk. Do not normalize whitespace/punctuation in a way that hides
mismatch. If normalization is needed, preserve raw quote and match
method. 5. Resolve subject/object to explicit entity candidates. 6. Run
endpoint-binding, predicate, direction, negation/modality, and identity
checks independently. 7. Leave status `extracted_not_verified` unless
the full policy passes. 8. Preserve unverified records for audit if
useful, but exclude them from strong impact. 9. Log concise diagnostics
without secrets or unnecessary full document text.

## 7. Validation requirements

Reuse and improve the existing deterministic validator. Lexical checks
are guardrails, not semantic proof.

### A. Endpoint binding

-   Confirm the quote refers to both intended entities.
-   Prevent substring traps (`SRE` matching `SREs`; `Platform` matching
    `PlatformOps`).
-   Use aliases/entity IDs carefully; alias matches must be unambiguous.
-   A path or filename fragment is not automatically a sentence-level
    entity mention.

### B. Predicate support

-   Establish the actual claimed predicate, not just entity
    co-occurrence.
-   Do not promote `RELATED_TO` into dependency.
-   Distinguish `OWNS`, `MEMBER_OF`, `INVOLVES`, `CALLS`, `DEPENDS_ON`,
    `PART_OF_SYSTEM`, `AFFECTS`, and procurement/usage relations.
-   A cue-word match is not enough; evaluate the clause and grammar.

### C. Direction

-   Verify whether A relates to B or B relates to A.
-   Do not assume a cue between the first mentions of two names proves
    direction.
-   Handle passive voice and grammatical inversion, or return
    `direction_unclear`.
-   Proximity alone is not a direction classifier.

### D. Entity identity

-   Resolve entity type and instance.
-   Keep cross-type ambiguous names separate unless the source resolves
    them.
-   Do not silently treat `Redwood Inference` Team as
    `Redwood Inference` Service.

### Negation and modality

Handle negation ("does not depend on"), hypothetical ("could use"),
conditional ("if we migrate"), future/planned ("will move to"), and
uncertain/reporting language ("may", "under consideration"). Evaluate
the clause containing the claim; an unrelated modal clause must not
invalidate the whole sentence. If clause-level analysis is uncertain,
mark the relationship unverified.

### Aggregate policy

  ------------------------------------------------------------------------------------------
  Condition                          Status                          Strong impact eligible?
  ---------------------------------- -------------------------- ----------------------------
  Exact quote, endpoints, predicate, `source_backed`              Only under explicit policy
  direction, and identity all                                   
  supported                                                     

  Quote/endpoints present but        `extracted_not_verified` /                           No
  predicate or direction unclear     `insufficient_evidence`    

  Quote missing or not exact         `insufficient_evidence`                              No

  Entity identity ambiguous          `ambiguous`                                          No

  Evidence negates the claim         `contradicted`                                       No

  Hypothetical/conditional/planned   `extracted_not_verified`                             No
  evidence                                                      

  Actual recorded human review       `human_reviewed` with        Only if review approved it
                                     review record              
  ------------------------------------------------------------------------------------------

`source_backed` describes which checks passed; it is not a universal
guarantee of truth.

## 8. Persistence strategy

Choose based on actual SDK behavior.

### Path A --- Supported SDK extension

Use supported extension points if the writer preserves occurrence-level
evidence. If it only writes merged edges, add a supported
post-extraction evidence-write stage.

### Path B --- SDK merges/drops evidence

Keep SDK entity/chunk construction, but implement a narrow custom stage
that: 1. Receives structured relationship occurrences. 2. Writes each
occurrence to a separate evidence node/store. 3. Links evidence to
subject, object, and source chunk/document. 4. Uses parameterized
Cypher. 5. Uses stable IDs and idempotent writes. 6. Does not replace or
rewrite SDK-owned graph records.

Avoid forking/monkey-patching the entire SDK. If an internal patch is
unavoidable, isolate it behind one adapter, pin SDK version, add
compatibility tests, and document upgrade risk.

### Idempotency and versioning

Repeated ingestion of the same source and same extraction result must
not create duplicate evidence. Do not key only on display names. If a
later extraction differs, preserve a distinct occurrence/version rather
than silently overwriting prior evidence.

### Persistence test

1.  Create a fresh experimental graph.
2.  Ingest pilot sample.
3.  Query evidence and save a structured snapshot.
4.  Restart/reload the database using the established safe workflow.
5.  Query again and compare exact quote, IDs, statuses, and
    multiplicity.
6.  Confirm equality for invariant fields.

A successful write call alone is not proof of persistence.

## 9. Impact-policy integration

G2 is an extraction/evidence experiment. Do not change production
policy. Add only an experimental eligibility function.

A relationship can be eligible for strong impact only when: - Predicate
is on the explicit impact allowlist (current concept: `DEPENDS_ON`,
`PART_OF_SYSTEM`, `AFFECTS`). - The specific occurrence has valid source
provenance and exact quote. - Both endpoints are bound to the quote. -
Predicate and direction checks pass. - Entity identity is unambiguous. -
Evidence is not negated, hypothetical, conditional, contradicted, or
merely contextual. - No unverified occurrence is silently used as proof.

Do not include `RELATED_TO`, `OWNS`, `MEMBER_OF`, `INVOLVES`, or
procurement relations as strong dependency evidence by default.

For a path A → B → C, validate every hop independently. One unsupported
hop makes the whole path unverified for strong-impact claims. Return
each hop's predicate, evidence ID, quote, document/chunk provenance,
verification status, and caveat.

Do not change production endpoint contracts. If an experimental endpoint
is needed, isolate it and ensure it reads only the G2 graph.

## 10. Pilot dataset and regression cases

Use approximately 3--5 representative documents or controlled fixtures,
selected to cover explicit relationships, ambiguity, negation, and
contextual co-occurrence. Record the exact source IDs.

### Positive cases

1.  Explicit service A calls/depends on B.
2.  Explicit component/system membership.
3.  Two separate chunks support the same logical relationship.
4.  Correct direction; reversed claim must fail.
5.  Exact quote matches the source chunk.

### Negative/adversarial cases

1.  `private-installer` / `Origin-mapper`: path prefix must not become
    subject of "Indexer calls Origin Mapper".
2.  Negation: "A does not depend on B" must not establish `DEPENDS_ON`.
3.  Hypothetical: "A could depend on B" must not be trusted.
4.  Procurement: buying a service via a marketplace must not imply
    runtime dependency.
5.  Endpoint co-occurrence in unrelated sentences must not establish a
    relationship.
6.  `Redwood Inference` Team vs Service ambiguity must remain unresolved
    unless evidence disambiguates.
7.  Headings, filenames, directories, and code paths must not create
    sentence-level claims.
8.  Substring traps: `SRE` vs `SREs`; `Platform` vs `PlatformOps`.
9.  Contradictory evidence must preserve both occurrences and surface
    conflict.
10. Missing quote must never be strong-impact eligible.

### Test categories

-   Unit tests for schema, quote exactness, and each validation
    dimension.
-   Regression tests for all cases above.
-   Integration tests for evidence write/read and duplicate occurrences.
-   Idempotency tests.
-   Persistence/reload test.
-   Graph isolation test.
-   Impact eligibility tests using real evidence records, not only
    mocked booleans.

Use deterministic fixtures for correctness tests and a small live
extraction pilot for integration. Avoid brittle exact counts from
nondeterministic LLM extraction.

## 11. Evaluation plan

Report counts and examples; do not claim high accuracy from a tiny
pilot.

Metrics: 1. Quote exactness. 2. Provenance completeness. 3.
Endpoint-binding correctness. 4. Predicate-support correctness. 5.
Direction correctness. 6. Entity-identity correctness. 7. False-strong
rate: unsupported/ambiguous relationships admitted to strong impact. 8.
Valid relationship retention against a manually labeled gold set. 9.
Duplicate behavior after repeated ingestion. 10. Contradiction
preservation. 11. Persistence integrity. 12. Latency and token/API cost,
only if measured.

Compare Phase G read-time validator and G2 on the same examples. Keep
model-generated judgments distinct from manual labels. Mark data as
manually reviewed only after a person actually reviews it.

### Mandatory acceptance criteria

-   [ ] Protected benchmark and smoke graphs unchanged.
-   [ ] Every evidence record resolves to its source chunk and document.
-   [ ] Every quote marked valid is an exact source substring.
-   [ ] Multiple evidence occurrences remain distinct.
-   [ ] Evidence survives database restart/reload.
-   [ ] Identical repeated ingestion is idempotent.
-   [ ] Private-installer/Origin-mapper false positive is not
    strong-impact eligible.
-   [ ] Negated, hypothetical, ambiguous, and procurement-only cases are
    not strong dependencies.
-   [ ] Unverified relationships cannot drive strong impact results.
-   [ ] Required tests pass without silently skipping checks.
-   [ ] Report separates observations from assumptions.

Quality metrics should be reported, not forced to pass arbitrary
thresholds on a tiny pilot. If mandatory criteria fail, mark G2
incomplete and do not perform full ingestion.

## 12. Operational safety and graph isolation

Before writing: 1. Record git status and current commit. 2. Record
protected graph names and snapshot/count checks. 3. Verify
`CompanyBrainPhaseG2` is new/unused. 4. Confirm `.env` is ignored and
secrets are excluded. 5. Confirm database health. 6. Stop if graph
isolation cannot be guaranteed.

During the experiment: - Write only to `CompanyBrainPhaseG2`. - Use
parameterized Cypher. - Use deterministic/idempotent writes. - Do not
delete or rewrite existing edges. - Do not run full-corpus ingestion.

Afterward: 1. Re-check protected graph invariants. 2. Run all tests. 3.
Check that no secrets were written to reports. 4. Record graph counts
and example evidence. 5. Commit a focused change if consistent with
project workflow.

## 13. Implementation sequence

### G2.0 --- Baseline and feasibility

Deliver `docs/phase-g2-feasibility-report.md`. Inspect SDK, trace
extraction/merge/write/reload, and choose Path A or B. No graph writes.

### G2.1 --- Evidence schema and pure validators

Potential files (adapt to project conventions): -
`scripts/relationship_evidence.py` -
`tests/unit/test_relationship_evidence.py`

Implement typed records, stable IDs, predicate allowlist, exact quote
validator, status mapping, and validation reasons. Keep pure logic
independent of FalkorDB where possible.

### G2.2 --- Experimental extraction strategy

Potential file: `scripts/evidence_extraction_strategy.py`. Use the
actual installed SDK interface; do not invent a signature from a
different SDK version. Add prompt/model version metadata and
deterministic tests.

### G2.3 --- Evidence persistence adapter

Potential file: `scripts/relationship_evidence_store.py`. Implement
parameterized writes, read-back, idempotency, and integration tests.

### G2.4 --- Small pilot ingestion

Use 3--5 selected documents/fixtures; write only to the fresh G2 graph.
Record source IDs and extraction configuration. Preserve unverified
records for audit but exclude them from strong impact traversal.

### G2.5 --- Validation and impact eligibility

Test all four validation dimensions and path-level status aggregation.
Do not change production API behavior.

### G2.6 --- Persistence/reload and regressions

Restart/reload safely, compare evidence snapshots, run tests, and verify
protected graphs remain unchanged.

### G2.7 --- Report and decision

Deliver `docs/phase-g2-implementation-report.md` with actual results and
the recommendation to extend the SDK, retain a narrow custom adapter, or
revisit the design. Do not automatically start full benchmark ingestion.

## 14. Suggested repository layout

Adapt to existing conventions and avoid duplicate modules:

``` text
docs/
  phase-g2-feasibility-report.md
  phase-g2-implementation-report.md
  phase-g2-relationship-evidence-design.md
scripts/
  relationship_evidence.py
  evidence_extraction_strategy.py
  relationship_evidence_store.py
  evaluate_g2_evidence.py
tests/
  unit/
    test_relationship_evidence.py
    test_evidence_validation.py
    test_impact_eligibility.py
  integration/
    test_evidence_persistence.py
    test_evidence_idempotency.py
    test_g2_graph_isolation.py
reports/
  phase-g2-evidence-ledger.jsonl
  phase-g2-evaluation.json
```

Keep Phase G files unless a refactor is justified. Do not rename/remove
files only to match this illustrative layout.

## 15. Cypher implementation notes

Conceptual example only; verify labels, properties, relationship
directions, and syntax against the actual schema:

``` cypher
CREATE (e:RelationshipEvidence {
  evidence_id: $evidence_id,
  document_id: $document_id,
  chunk_id: $chunk_id,
  source_quote: $source_quote,
  predicate: $predicate,
  verification_status: $verification_status,
  validator_version: $validator_version
})
```

Use parameterized queries and deterministic uniqueness. Add explicit
subject/object/chunk links according to the verified schema.

Do not: - Interpolate model/user values into Cypher strings. - Derive
physical edge types directly from arbitrary LLM output. - `MERGE`
entities by display name alone. - Store one overwriteable evidence
property on a merged edge. - Use one `verified=true` flag to conflate
quote, predicate, direction, and identity.

## 16. Failure behavior

-   Invalid schema: reject occurrence and record concise diagnostic.
-   Quote mismatch: mark invalid/unverified; never source-backed.
-   Missing source chunk/document: fail provenance validation.
-   Unknown predicate: quarantine or map to weak/unclassified; never
    silently map to `DEPENDS_ON`.
-   Ambiguous entity: preserve ambiguity; no cross-type auto-merge.
-   Database write failure: fail the pilot step; do not claim
    persistence succeeded.
-   API/embedding quota failure: record separately; do not change
    evidence status silently.
-   SDK incompatibility: stop and document the smallest custom boundary.
-   Partial ingestion: report exact successful/failed source IDs.
-   Nondeterministic extraction: record model/prompt/version and source
    IDs.
-   Contradictory sources: preserve each occurrence and expose the
    conflict.

## 17. Security and privacy

-   Never put API keys in prompts, source, reports, or fixtures.
-   Keep `.env` ignored and `.env.example` placeholders only.
-   Avoid logging full document text; prefer source IDs and bounded
    diagnostics.
-   Use synthetic or approved benchmark data.
-   Do not expose experimental routes publicly.
-   Treat source documents and extracted strings as untrusted data.
-   Parameterize Cypher and validate predicates against an allowlist.

## 18. Required implementation report

`docs/phase-g2-implementation-report.md` must include: 1. Executive
decision: extend SDK, custom adapter, or stop/revise. 2.
SDK/database/model/provider versions and target graph. 3. Actual code
path with files/symbols for extraction, merge, write, reload. 4. Changed
and added files. 5. Evidence model and status semantics. 6. Pilot source
IDs and selection rationale. 7. Quote, provenance, predicate, direction,
identity, false-strong, valid-retention, idempotency, and persistence
results. 8. Each regression test and result. 9. Protected graph
before/after invariants. 10. Failures, limitations, skipped checks, and
transient failures. 11. Reproduction commands/configuration, without
secrets. 12. Conditions for proceeding to a larger pilot.

## 19. Final decision gate

Proceed to a larger pilot only after all mandatory engineering criteria
pass.

If the SDK preserves occurrence-level evidence through supported
extension points, keep using it. If it merges away or drops evidence,
retain the SDK for the parts it handles well and implement a narrow,
isolated evidence extraction/write adapter. Do not replace the whole
framework merely because its default relationship extractor is
insufficient.

**The goal is not a graph with more edges. The goal is that every
relationship used in a strong impact conclusion has traceable source
evidence, a defensible predicate and direction, resolved entity
identity, and an honest verification status.**
