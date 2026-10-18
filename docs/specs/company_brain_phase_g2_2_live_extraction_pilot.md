# Company Brain --- Phase G2.2: Live Extraction Pilot

## Implement the custom FalkorDB extractor and measure source-evidence quality

**Phase:** G2.2\
**Status:** Implementation instructions for Claude Code\
**Scope:** Live extraction pilot on 3--5 documents; no full benchmark
ingestion\
**SDK:** Use the installed, verified `graphrag_sdk` version\
**Experimental graph:** `CompanyBrainPhaseG2` only, after verifying it
is safe to use\
**Protected graphs:** `CompanyBrainBenchmark`, `CompanyBrainSmokeTest`

------------------------------------------------------------------------

## 1. Objective

Implement and run a small live-LLM extraction pilot using the supported
FalkorDB GraphRAG `ExtractionStrategy` hook and the existing custom
relationship evidence writer.

The pilot must answer:

1.  What fraction of extracted relationship quotes are exact substrings
    of the source chunk?
2.  When a quote is exact, does it actually support the claimed subject,
    predicate, object, and direction?
3.  Can evidence and provenance be persisted without losing multiple
    occurrences?
4.  Do unsupported, ambiguous, negated, hypothetical, or
    procurement-only claims remain ineligible for strong impact?
5.  If model-generated quotes are unreliable, does local source-sentence
    matching provide a safer fallback?

**Do not move to Microsoft GraphRAG.** Keep the FalkorDB SDK and borrow
claim-centered extraction and text-unit provenance ideas only.

## 2. Known facts from the G2 feasibility report

The following were reported as verified in
`docs/phase-g2-feasibility-report.md`; confirm the current repository
still matches them before coding:

-   The installed SDK exposes
    `ExtractionStrategy.extract(chunks: TextChunks, ontology: Ontology, ctx: Context) -> GraphData`.
-   `GraphRAG.ingest()` and `GraphRAG.update()` accept an `extractor`
    argument.
-   `TextChunk` carries source text and `uid`.
-   `ExtractedRelation.attributes` can carry custom fields into graph
    relationship properties.
-   The SDK graph writer merges relationships by endpoint pair and
    overwrites ordinary edge properties. Therefore, **do not store
    occurrence-level evidence on `RELATES` edges**.
-   The SDK's generic node writer adds `__Entity__` to non-structural
    labels, so do not route `RelationshipEvidence` nodes through the SDK
    writer.
-   A custom parameterized writer already exists in
    `scripts/relationship_evidence_store.py`.
-   Pure evidence logic already exists in
    `scripts/relationship_evidence.py`.
-   Existing deterministic tests cover 12 cases, including 10
    unsupported/adversarial cases; these validate the model/store but
    not live LLM quote quality.
-   The G2 report identified a missing Docker volume. Avoid container
    restart/recreation and destructive persistence tests until a
    verified backup/durability plan exists.
-   Phase G's path-fragment false positive should remain rejected.

These are baseline statements, not permission to assume the code has not
changed. Inspect the current files and tests first.

## 3. Safety and scope boundaries

### Protected resources

Never write to or mutate: - `CompanyBrainBenchmark` -
`CompanyBrainSmokeTest`

Use `CompanyBrainPhaseG2` only after checking its current contents and
confirming it is the intended experimental graph. If it contains prior
G2 fixtures, preserve them and either use deterministic evidence IDs
that safely update the same records or select a new experimental graph
name after documenting why.

### Do not

-   Ingest all 30 benchmark documents.
-   Change production retrieval defaults or production impact policy.
-   Rewrite Phase G reports or ledgers.
-   Change the SDK source, fork it, monkey-patch internals, or subclass
    private implementation classes.
-   Store evidence on merged `RELATES` edges.
-   Treat a quote's exactness as proof that the predicate or direction
    is correct.
-   Mark evidence `human_reviewed` without an actual human review.
-   Restart/recreate the database container, remove containers, or
    change Docker volumes during this phase.
-   Put API keys in code, logs, reports, prompts, or test fixtures.

If graph isolation or target graph safety cannot be established, stop
before writing and report the blocker.

## 4. Required initial inspection

Before editing code:

1.  Read `docs/phase-g2-feasibility-report.md`.
2.  Read the current Phase G2 implementation plan.
3.  Inspect:
    -   `scripts/relationship_evidence.py`
    -   `scripts/relationship_evidence_store.py`
    -   `scripts/evaluate_g2_evidence.py`
    -   the existing extraction/ingestion entry point
    -   `scripts/relationship_validator.py`
    -   current unit/integration tests for evidence and graph isolation
4.  Confirm the installed SDK version and the actual import
    path/interface of `ExtractionStrategy`, `TextChunk`,
    `ExtractedRelation`, `GraphData`, `TextChunks`, `Ontology`, and
    `Context`.
5.  Confirm how the existing ingestion path passes `extractor=` and how
    it chooses the graph name.
6.  Record `git status`, current commit, database health, and graph
    names/counts/snapshots using the project's existing safe checks.
7.  Confirm `.env` is ignored and no secret values are printed.

Do not copy a signature from a different SDK release. Use the installed
interface and existing repository conventions.

## 5. Extractor requirements

Implement a custom extractor through the verified public
`ExtractionStrategy` hook. Use a small, isolated module such as
`scripts/evidence_extraction_strategy.py`, unless an equivalent already
exists.

### 5.1 Required output per occurrence

For each extracted relationship occurrence, preserve or return the
information needed to create a separate evidence record:

-   raw subject and raw object as extracted
-   normalized predicate
-   exact candidate source quote
-   source `chunk_id` / `TextChunk.uid`
-   document ID or the best source-document metadata available
-   extraction status, initially unverified
-   prompt/model version metadata where available

Resolve raw names to the actual entity IDs using the existing resolution
path. Do not invent entity IDs from display names.

If the SDK's `GraphData` schema cannot carry all evidence fields safely,
use the supported hook for extraction and hand off the evidence records
to the custom writer through a narrow adapter or explicit result object.
Do not force evidence records through the SDK node writer.

### 5.2 Prompt rules

The prompt should instruct the model to:

1.  Extract only relationships explicitly stated in the current chunk.
2.  Return a short, exact, contiguous quote copied from the chunk for
    every relationship.
3.  Return no relationship if it cannot provide a quote.
4.  Preserve subject/object direction from the sentence.
5.  Distinguish dependencies, calls, ownership, membership, impact,
    mentions, procurement, and generic association.
6.  Flag negated, hypothetical, conditional, planned, and uncertain
    claims.
7.  Avoid inferring dependencies from co-occurrence, headings, file
    paths, code paths, or product purchases.
8.  Avoid treating a filename/path prefix as the grammatical subject of
    a sentence.
9.  Use only entities supported by the chunk; do not merge similarly
    named entities across types.
10. Never treat a self-reported confidence score as proof.

The prompt is a first-stage constraint, not the validator.

### 5.3 Keep SDK graph extraction compatible

The custom extractor must still return the SDK's required `GraphData`
shape so existing entity/relationship processing does not break.

Do not add `RelationshipEvidence` nodes to `GraphData` if the SDK writer
will add `__Entity__` or ontology pruning will remove them.

Do not rely on unknown custom fields attached to `RELATES` edges to
preserve multiple evidence occurrences. They may be overwritten by
subsequent writes.

Before connecting the live extractor to graph ingestion, add a
deterministic test with a fake LLM response proving: - the extractor
returns the expected SDK object shape; - evidence is captured separately
from ordinary graph edge properties; - source chunk IDs remain
correct; - invalid quotes are marked invalid and cannot be strong-impact
eligible.

## 6. Quote validation and semantic validation

For every occurrence returned by the live model:

### 6.1 Exact quote check

-   Match the raw quote against the original chunk text as an exact
    substring.
-   Do not trim, normalize punctuation, or collapse whitespace before
    deciding exactness.
-   If normalization is used for diagnostics, preserve the raw result
    and report both raw-exact and normalized-match outcomes separately.
-   An empty quote or a quote absent from the chunk is invalid.
-   Store the original quote and source chunk ID even if invalid, when
    safe and useful for diagnosis.

### 6.2 Four independent semantic checks

Run the existing validator or a clearly justified improvement for: 1.
Endpoint binding. 2. Predicate support. 3. Direction. 4. Entity
identity.

Record each dimension independently. Do not set `source_backed` from
quote exactness alone.

### 6.3 Conservative status rules

-   `source_backed`: exact quote plus all required validation dimensions
    pass.
-   `extracted_not_verified`: extraction exists but one or more
    dimensions are inconclusive.
-   `insufficient_evidence`: quote missing, invalid, or evidence does
    not adequately support the claim.
-   `ambiguous`: entity identity or relationship interpretation is
    ambiguous.
-   `contradicted`: source explicitly negates the relationship.
-   `quarantined`: unsupported predicate or malformed record that should
    not enter strong traversal.
-   `human_reviewed`: never set automatically.

If existing status vocabulary differs, use its documented mapping; do
not silently introduce incompatible status strings.

## 7. Local sentence-matching fallback

If live quote exactness is low, test a fallback that does **not** depend
on the LLM reproducing exact source text.

### Fallback procedure

1.  Split the original chunk into candidate sentences using the
    project's existing sentence splitter or a well-tested deterministic
    implementation.
2.  Identify sentences that mention both resolved endpoints using
    whole-word/alias-aware matching.
3.  Exclude matches where an endpoint appears only inside a path,
    filename, or larger token.
4.  Rank candidate sentences for review using transparent features such
    as endpoint coverage and predicate-cue presence.
5.  Keep ranking scores as ranking signals, not truth probabilities.
6.  Validate predicate, direction, negation/modality, and identity
    independently.
7.  If no sentence provides adequate evidence, keep the relationship
    unverified or reject it from strong impact.
8.  Preserve the exact selected sentence and its offsets within the
    original chunk.

Do not automatically label a sentence `source_backed` merely because
both endpoint names and a cue word appear in it. If several candidate
sentences are equally plausible, mark the occurrence ambiguous.

### Compare both strategies

On the same pilot extraction output, report: - model-returned quote raw
exactness; - local sentence match coverage; - percentage of
relationships with a candidate sentence containing both endpoints; -
semantic validation outcomes; - number of unsupported relationships that
would be admitted to strong impact.

Do not cherry-pick a fallback result for only the cases where it
succeeds. Report its coverage over the complete pilot set.

## 8. Pilot corpus

Use 3--5 documents, selected deliberately: - at least one technical
document with explicit dependency/call relationships; - at least one
with names appearing in headings or file paths; - at least one with
hypothetical, negated, conditional, or procurement language if
available; - at least one containing an ambiguous entity name or
multiple entity types, if available.

Prefer existing approved benchmark documents or synthetic fixtures
already in the repository. Record document IDs, source types, chunk
counts, and selection rationale. Do not introduce new sensitive or
external content.

Do not use the entire 30-document benchmark subset.

## 9. Evidence persistence

Use the existing `RelationshipEvidenceStore` implementation. Change it
only if a concrete issue is discovered and covered by tests.

For each occurrence: 1. Build a stable evidence record using resolved
IDs and exact source offsets when available. 2. Preserve document/chunk
IDs and validation fields. 3. Write via the custom parameterized writer
to the experimental graph. 4. Read the record back and compare fields.
5. Confirm multiple occurrences for the same logical
subject/predicate/object remain distinct. 6. Repeat the same write and
verify idempotency.

Do not run a container restart or rebuild to test durability in this
phase because the current container has no mounted volume. Cross-process
read-back is allowed, but report it as a narrower check than survival
across container recreation.

## 10. Required metrics

Produce raw counts, not only percentages. Report at least:

### Extraction quality

-   Number of documents and chunks processed.
-   Number of relationships returned by the model.
-   Number and percentage of exact raw quote matches.
-   Number of empty/missing quotes.
-   Number of quotes not present in the source chunk.
-   Number of quote matches only after normalization, if measured.

### Semantic quality

-   Endpoint binding: pass / fail / unclear.
-   Predicate support: pass / fail / unclear.
-   Direction: pass / fail / unclear.
-   Entity identity: resolved / ambiguous / unresolved.
-   Number marked `source_backed`, `extracted_not_verified`,
    `insufficient_evidence`, `ambiguous`, `contradicted`, and
    `quarantined`.
-   Number of unsupported cases admitted to strong impact; target is
    zero.

### Fallback comparison

-   Number with a local sentence candidate containing both endpoints.
-   Number with no candidate.
-   Number whose candidate is path-only or heading-only.
-   Validation outcomes for the fallback.
-   Exact quote rate vs local sentence coverage and semantic validation.

### Engineering quality

-   Evidence records written and read back.
-   Evidence multiplicity for repeated logical pairs.
-   Idempotency result.
-   Test counts and failures.
-   Latency and API/token cost only if actually measured.
-   Graph isolation checks.

## 11. Required regression tests

Add or reuse tests for:

1.  Exact quote round-trip.
2.  Quote absent from source chunk.
3.  Empty quote.
4.  Multiple occurrences for one logical relationship.
5.  Idempotent rewrite.
6.  Wrong chunk ID.
7.  `private-installer/cmd/indexer` path fragment is not the
    relationship subject.
8.  Legitimate entity mention in prose remains accepted even when a path
    is also present.
9.  Negated dependency.
10. Hypothetical/conditional dependency.
11. Procurement incorrectly labelled as runtime dependency.
12. Unrelated endpoint co-occurrence.
13. Cross-type `Redwood Inference` ambiguity.
14. Substring traps (`SRE` vs `SREs`; `Platform` vs `PlatformOps`).
15. Strong-impact eligibility fails closed when any required dimension
    is invalid or unresolved.
16. Evidence store cannot target either protected graph.
17. Existing SDK custom-attribute propagation compatibility test.

Do not weaken or remove existing tests to make the pilot pass. Tests
using live LLM output should not assert brittle exact relationship
counts.

## 12. Graph isolation and infrastructure safety

Before any write: - Verify the graph name selected for this run. -
Confirm it is not either protected graph. - Confirm the container is
healthy. - Record baseline protected graph snapshots/counts. - Verify
the store's protected-graph guard is active. - Stop if the target graph
cannot be safely isolated.

Because the container currently has no mounted volume: - Do not
restart/recreate/remove the container. - Do not change volume
configuration during G2.2. - Do not claim full durability based on
cross-process reads. - If a safe backup is needed, design and verify it
separately before any potentially destructive operation.

After the pilot: - Re-check protected graph snapshots/counts. - Confirm
all writes were directed to the experimental graph. - Confirm no API
keys or sensitive data leaked into logs/reports. - Run the existing unit
and integration test suites.

## 13. Deliverables

Create `docs/phase-g2-live-pilot-report.md` containing:

1.  Executive result: whether live extraction is viable and what should
    happen next.
2.  SDK version, database version, model/provider, prompt version, and
    experimental graph name.
3.  Exact pilot document/chunk IDs and selection rationale.
4.  Files changed and key implementation decisions.
5.  Quote exactness raw counts and percentage.
6.  Semantic validation counts for all four dimensions.
7.  Local fallback comparison, if implemented.
8.  Representative false positives and false negatives.
9.  Strong-impact false-admission count.
10. Evidence persistence, multiplicity, and idempotency results.
11. Test results and any failures/skips.
12. Protected graph isolation checks.
13. Limitations, including no container-rebuild durability test.
14. Clear decision: proceed to a larger pilot, improve quote recovery,
    or stop and revise.

Update or create `reports/phase-g2-live-pilot.json` and an append-only
evidence ledger only if consistent with existing repository conventions.
Do not overwrite Phase G artifacts.

## 14. Decision gate

Do not set an arbitrary minimum quote-exactness threshold without
inspecting the results and sample size. Report the measured rate and
examples. If the LLM's raw exactness is poor, evaluate local sentence
matching. If neither approach provides defensible evidence, stop rather
than promote weak edges.

A larger pilot is allowed only after: - evidence is exact and
traceable; - semantic validation is evaluated separately; - unsupported
cases remain ineligible for strong impact; - persistence and idempotency
checks pass; - protected graphs remain unchanged; - the report states
what was observed versus assumed.

**End state:** a small, reversible live pilot that proves whether the
FalkorDB SDK plus a custom evidence writer can support trustworthy
relationship evidence. No full benchmark re-ingestion, no production
policy change, and no frontend work in G2.2.
