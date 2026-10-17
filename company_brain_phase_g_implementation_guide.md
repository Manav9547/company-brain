# Company Brain --- Phase G Implementation Guide

## Relationship Correctness Audit and Bounded Validation

**Prepared:** 16 October 2026\
**Goal:** Find where unsupported relationships enter Company Brain,
implement one bounded safeguard, and preserve the current graph and
audit trail.

## 1. Executive direction

Phase F improved document recall, but relationship correctness remains
the critical risk.

  -----------------------------------------------------------------------
  Metric                                                   Phase F result
  ------------------------------ ----------------------------------------
  Benchmark documents / chunks /                     30 / 223 / 319 / 186
  entities / `RELATES` edges     

  Document recall: lexical /                              5/8 / 8/8 / 8/8
  vector / hybrid                

  Answer-bearing evidence:                                4/8 / 5/8 / 5/8
  lexical / vector / hybrid      

  Sampled relationship passages                                      3/12
  naming both endpoints          

  Impact paths evidenced at                                           2/4
  every hop                      

  Unit / integration tests                                      304 / 177

  Smoke graph                               `(9, 12, 1, 6, 5)`, unchanged
  -----------------------------------------------------------------------

**Phase G objective:** trace the path from source chunk to extracted
triple, entity resolution, persisted edge, and impact response.
Implement one small, tested validation improvement. Do not rewrite the
graph pipeline or re-ingest the corpus.

### Non-goals and hard constraints

-   No graph reset, recreation, bulk ingestion, or re-ingestion.
-   No automatic edge promotion, deletion, or re-pointing.
-   No automatic cross-type entity merging.
-   No wholesale replacement of FalkorDB GraphRAG SDK or new runtime
    graph framework.
-   No frontend work during Phase G.
-   Do not treat endpoint co-occurrence or an LLM verdict as proof that
    a relationship is true.
-   Preserve the smoke graph and all existing reports and review
    ledgers.

## 2. Existing architecture and repositories

Company Brain uses FalkorDB and the FalkorDB GraphRAG SDK. Semantic
relationships are physically stored as `RELATES`; the semantic predicate
is stored in `r.rel_type`. Other graph structure includes
`MENTIONED_IN`, `PART_OF`, and `NEXT_CHUNK`. Custom retrieval and impact
code returns source evidence and trust metadata.

Phase F's trust contract keeps these fields distinct: -
`relationship_evidence` - `verification_status` -
`path_evidence_status` - `contains_unverified_edges` - `claim_status` -
`caveat`

A sentence naming both endpoints may establish endpoint binding, but
does not alone prove predicate, direction, entity identity, or a real
dependency.

Repositories to consult as references, not replacements: 1. **FalkorDB
GraphRAG SDK** --- primary implementation to inspect first:
https://github.com/FalkorDB/GraphRAG-SDK 2. **Microsoft GraphRAG** ---
extraction and claim-extraction reference:
https://github.com/microsoft/graphrag 3. **Graphiti** --- entity
resolution and evolving/temporal relationships:
https://github.com/getzep/graphiti 4. **Onyx FOSS** --- enterprise
ingestion, metadata, provenance, and updates:
https://github.com/onyx-dot-app/onyx-foss 5. **EnterpriseRAG-Bench** ---
evaluation: https://github.com/onyx-dot-app/EnterpriseRAG-Bench and
https://huggingface.co/datasets/onyx-dot-app/EnterpriseRAG-Bench

Inspect the installed SDK version and current code; do not assume a
feature or extension hook exists until verified. Record relevant
file/function names and SDK version/commit.

## 3. Step-by-step implementation

### Step 0 --- Establish a safe baseline

Before edits: 1. Check Git status and branch. 2. Read the Phase F report
and review ledgers. 3. Confirm FalkorDB is reachable. 4. Run unit tests
and live integration tests. 5. Record graph names, counts, current
evaluations, and Redwood review outcomes.

Expected baseline: - `CompanyBrainBenchmark`: 30 documents, 223 chunks,
319 entities, 186 `RELATES` edges. - `Chunk.embedding`: 223/223
populated. - Embedder: `gemini/gemini-embedding-001`, dimension 256. -
`CompanyBrainSmokeTest`: `(9, 12, 1, 6, 5)`.

If the baseline differs, stop and investigate. Do not rebuild or
re-ingest to make counts match.

Suggested PowerShell commands (adapt only after checking the current
repository):

``` powershell
git status --short
git branch --show-current
python -m pytest tests\unit -q
python -m pytest tests\integration --require-graph -q
```

### Step 1 --- Trace the extraction-to-impact path

Document the actual file/function for each stage:

  ---------------------------------------------------------------------------
  Stage                   Inspect                     Record
  ----------------------- --------------------------- -----------------------
  Source/chunk            Text passed to extraction   Chunk ID, exact
  preparation                                         text/span

  Entity extraction       Prompt/schema/output        Entity name and type

  Relationship extraction Prompt/schema/output        Subject, predicate,
                                                      object

  Entity resolution       Canonicalization/resolver   Canonical IDs and types

  Graph write             Upsert/write function       `RELATES` edge
                                                      properties and IDs

  Provenance              Source linkage              Document/chunk IDs and
                                                      evidence span

  Impact retrieval        Query and policy            Why an edge is
                                                      included/excluded
  ---------------------------------------------------------------------------

Trace these cases: - `Redwood API → Redwood Inference`: no supporting
sentence found in the whole-document review. -
`Hosted → Redwood Inference`: target type may be Service vs Team. -
`Dedicated → Redwood Inference`: both subject and target type need
scrutiny. - One known-good edge with explicit relationship wording. -
One valid relationship expressed across sentences or via clear
coreference.

A failed sentence-level check means "not proven by this evidence," not
automatically "false."

### Step 2 --- Inspect existing SDK hooks before designing new code

Inspect the SDK version and current code for: - ontology validation; -
entity extraction prompt/schema; - relationship extraction
prompt/schema; - entity resolution/canonicalization; - source spans and
chunk provenance; - graph write/upsert path; - supported post-extraction
validation hooks.

Use supported extension points first. Avoid editing installed package
files or relying on undocumented monkey-patches.

Then review Microsoft GraphRAG's extraction/claim ideas as a design
reference. Ask whether a useful idea can fit the existing pipeline
without introducing a second runtime framework. Do not port code
wholesale.

### Step 3 --- Define distinct evidence statuses

A relationship validation result should, where feasible, capture:

``` text
source_entity_id, source_entity_name, source_entity_type
predicate
target_entity_id, target_entity_name, target_entity_type
source_document_id, source_chunk_id, evidence_text_or_span
endpoint_binding_status
predicate_support_status
direction_support_status
entity_identity_status
verification_status
review_reason
```

Do not force a risky graph migration just to persist every field. A
validator result or append-only sidecar ledger is acceptable for Phase
G.

Suggested statuses: - `supported_by_evidence` -
`endpoint_binding_only` - `predicate_not_supported` -
`direction_unclear` - `entity_identity_ambiguous` -
`insufficient_evidence` - `human_reviewed` only after an actual
documented human review

Never collapse these into a single `valid` boolean. A relationship can
be endpoint-bound while its predicate remains unverified.

### Step 4 --- Implement one bounded validator

Use the pipeline trace to choose the earliest actionable failure point.
Implement the smallest safe improvement, not a broad refactor.

Minimum checks: 1. Resolve source and target to intended canonical
entities. 2. Preserve entity-type distinctions. 3. Tie evidence to a
source document/chunk and exact sentence or span. 4. Evaluate endpoint
binding independently from predicate support. 5. Evaluate predicate
support independently from direction. 6. Return review-needed status for
ambiguity. 7. Never delete or rewrite an existing graph edge when
validation fails. 8. Preserve uncertainty in impact responses.

Endpoint co-occurrence is a screen, not semantic proof. Predicate checks
must consider negation, modality, and direction. For example, "A does
not depend on B" must not become a positive `DEPENDS_ON` edge; "A may
depend on B" must remain uncertain.

If an LLM verifier is needed, record model, prompt/version, output, and
rationale separately. Its verdict is machine-generated evidence, not
`human_reviewed` ground truth.

### Step 5 --- Add regression tests before broad changes

Minimum cases:

  -----------------------------------------------------------------------
  Test case                           Expected result
  ----------------------------------- -----------------------------------
  Both endpoints and predicate        Eligible for
  explicitly supported                `supported_by_evidence`, not
                                      automatically human-reviewed

  Neither endpoint appears            `insufficient_evidence`

  Only one endpoint appears           Not endpoint-bound

  Both endpoints appear, predicate    `endpoint_binding_only` or
  absent                              `predicate_not_supported`

  Relationship appears in reverse     Reject proposed direction or mark
  direction                           `direction_unclear`

  Negated dependency                  Never accept as positive dependency

  Conditional/modal statement         Preserve uncertainty

  Entity name maps to multiple types  `entity_identity_ambiguous`; no
                                      silent selection

  Valid coreference across sentences  Do not blindly reject; require
                                      traceable resolution

  Names appear in unrelated sections  Do not infer a relationship from
  of one document                     document-level co-occurrence

  Validator error/timeout             Fail closed for strong impact use;
                                      preserve edge and diagnostic

  Existing good edge                  No evidence/provenance regression
  -----------------------------------------------------------------------

Also test the API trust contract: - `relationship_evidence` does not
imply `human_reviewed`. - `contains_unverified_edges` remains true if
any path edge is unverified. - uncertain multi-hop paths remain
hypotheses or insufficient evidence. - no output claims `human_reviewed`
without a human review record.

### Step 6 --- Build a small adjudicated relationship set

Eight retrieval questions are useful as smoke tests, not enough to tune
thresholds or claim robust accuracy.

Create a versioned set from existing documents---no
re-ingestion---with: - explicit correct relationships; - wrong predicate
or direction; - unrelated endpoint co-occurrence; - ambiguous entity
type; - negation/conditional language; - cross-sentence/coreference
cases.

For each example record source location, intended triple, entity types,
expected evidence status, reviewer rationale, and whether a human
actually reviewed it.

Report before/after: - precision on adjudicated relationship
candidates; - fraction with evidence binding both endpoints; -
predicate-support correctness; - direction correctness; - entity-type
resolution correctness; - impact paths supported at every hop; -
false-positive strong impact paths; - latency and validator failure
rate.

Do not optimize simply for more accepted edges. A good validator may
reject more uncertain edges.

### Step 7 --- Handle Redwood conservatively

Phase F recorded but did not apply these changes: -
`Hosted (Service) → Redwood Inference (Team)`: plausible, target type
ambiguous; proposed target `redwood_inference__service`. -
`Dedicated (Service) → Redwood Inference (Team)`: plausible; `Dedicated`
is itself Component/Service ambiguous; proposed target
`redwood_inference__service`. -
`Redwood API (Service) → Redwood Inference (Team)`: no supporting
assertion found in the whole-document review; proposed quarantine from
strong impact traversal, not deletion.

Phase G must preserve prior ledgers and append new review records. Do
not re-point or delete edges without explicit authorization. Ensure the
Redwood API edge cannot appear as a trusted strong impact hop while
review is pending. Do not label it definitively false just because
evidence was not found.

If the existing implementation already neutralizes this edge in
user-facing output, test that behavior instead of duplicating it.

### Step 8 --- Verify compatibility and preservation

After the fix: 1. Confirm no graph mutation, ingestion, or re-ingestion
occurred. 2. Recheck smoke graph `(9, 12, 1, 6, 5)`. 3. Recheck
benchmark counts `30 / 223 / 319 / 186`. 4. Recheck embeddings
`223/223`. 5. Run unit and live integration tests. 6. Run known-defect
and idempotency tests. 7. Run retrieval-mode and evidence-integrity
evaluations. 8. Run `git diff --check`. 9. Confirm `.env` is ignored and
no secrets are tracked. 10. Confirm prior reports were not overwritten.

Suggested commands:

``` powershell
python -m pytest tests\unit -q
python -m pytest tests\integration --require-graph -q
python -m pytest tests\integration\test_known_defects.py tests\integration\test_idempotency.py --require-graph -q
python scripts\evaluate_retrieval_modes.py --json reports\phase-g-retrieval-modes.json
python scripts\evaluate_evidence_integrity.py --json reports\phase-g-evidence-integrity.json
python scripts\compare_impact_policies.py --json reports\phase-g-impact-policy-comparison.json
git diff --check
git status --short
```

If a path or command differs, inspect the current repository and
document the actual command. Do not silently skip failed live-graph
checks.

### Step 9 --- Deliverables

Create new artifacts without overwriting previous reports: -
`docs/phase-g-relationship-correctness.md` -
`reports/phase-g-pipeline-trace.json` or `.md` -
`reports/phase-g-relationship-evaluation.json` -
`reports/phase-g-test-results.txt` - append-only records for new human
adjudications

Report root cause with file/function references, exact code changes,
test results, before/after metrics with denominators, graph counts,
whether any graph writes occurred, Redwood status, remaining
uncertainty, and one recommended next step.

## 4. Time-boxed plan

The hackathon deadline is close. Keep Phase G narrow.

**Block 1 --- Baseline and trace** - Verify graph and test baselines. -
Trace one known-good edge and the three Redwood cases. - Identify the
earliest failure point.

**Block 2 --- One bounded fix** - Add the smallest supported
validator/provenance improvement. - Add focused regression tests.

**Block 3 --- Evaluate and freeze** - Run tests and graph invariants. -
Produce new reports and review records. - Decide whether
evidence-bearing retrieval or the frontend should start next.

Do not add connectors, bulk-ingest the corpus, introduce another graph
framework, or build the frontend in this phase.

## 5. Stop conditions

Stop and report findings if: - graph counts differ unexpectedly; - a fix
requires graph mutation or re-ingestion; - the assumed SDK extension
point does not exist; - the proposed check relies only on endpoint
co-occurrence; - a fix requires silently merging entity types; - tests
require weakening existing assertions; - FalkorDB is unavailable and a
live-graph check cannot be completed.

## 6. Definition of done

-   [ ] Baseline verified before edits.
-   [ ] SDK extraction-to-write path documented with file/function
    references.
-   [ ] Root cause supported by reproducible examples.
-   [ ] One bounded fix implemented, or a justified no-code-change
    finding documented.
-   [ ] Tests cover endpoints, predicate, direction, negation,
    ambiguity, and coreference.
-   [ ] No relationship is labelled human-reviewed without a human
    review record.
-   [ ] Redwood proposals remain unapplied unless explicitly authorized.
-   [ ] No graph mutation, reset, or re-ingestion.
-   [ ] Smoke and benchmark graph invariants preserved.
-   [ ] Unit and live integration tests pass.
-   [ ] Before/after metrics and limitations reported honestly.
-   [ ] New reports created without overwriting prior evidence.

**Phase G principle:** a relationship is not trustworthy just because
its endpoints exist, appear in the same document, or were emitted by an
LLM. Keep extracted relationships, evidence-bound relationships,
machine-validated candidates, and human-reviewed relationships distinct.
