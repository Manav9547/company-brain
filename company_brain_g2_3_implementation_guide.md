# Company Brain --- G2.3 Implementation Guide

**Prepared:** 16 October 2026\
**Goal:** Validate relationship correctness and demonstrate Change
Impact Radar end to end.

## 1. Decision

Do not redesign the architecture or migrate away from FalkorDB /
GraphRAG SDK. G2.2 demonstrated exact quote capture and evidence
persistence, but not relationship accuracy. In the four-document pilot,
83/83 quotes were exact, 3/83 relationships reached `source_backed`, and
there were no `DEPENDS_ON` relationships. Zero strong-impact-eligible
edges is therefore a safe result for this sample, not proof that the
validator is perfectly calibrated.

The next phase is **G2.3: Gold Set & Dependency Validation**: 1. Build a
small human-adjudicated gold set. 2. Compare quote-first extraction with
the previous extractor on the same dependency-rich documents. 3. Measure
false positives and missed valid relationships. 4. Demonstrate one
end-to-end Change Impact Radar investigation with evidence and honest
uncertainty.

## 2. Architecture to preserve

Keep the current architecture:

1.  **Sources:** EnterpriseRAG-Bench subset (Confluence, Fireflies,
    GitHub, Gmail); no live connectors for this phase.
2.  **Ingestion:** Existing dataset adapter and GraphRAG SDK
    loading/chunking.
3.  **Extraction:** GraphRAG SDK supported extraction hook and custom
    quote-first `ExtractionStrategy`.
4.  **Evidence:** Local sentence-matching cross-check and custom
    `RelationshipEvidence` writer.
5.  **Storage:** FalkorDB structural graph plus occurrence-level
    evidence graph.
6.  **Reasoning:** Custom parameterized Cypher, bounded impact
    traversal, evidence eligibility checks, and content retrieval.
7.  **API:** Existing FastAPI routes in `scripts/api.py`.
8.  **UI:** Minimal React demonstration only after evaluation.

The SDK handles standard graph construction. Custom code captures and
validates individual evidence occurrences. FalkorDB stores and queries
the graph; it does not independently decide whether a natural-language
relationship is true.

Keep evidence separate from merged `RELATES` edges: -
`(subject:__Entity__)-[:SUBJECT_OF]->(e:RelationshipEvidence)` -
`(e)-[:OBJECT_OF]->(object:__Entity__)` -
`(e)-[:EVIDENCED_IN]->(chunk:Chunk)<-[:PART_OF]-(document:Document)`

Strong-impact predicates remain `DEPENDS_ON`, `PART_OF_SYSTEM`, and
`AFFECTS`, subject to all existing evidence checks. Do not promote
`RELATED_TO`, `MEMBER_OF`, `OWNS`, `INVOLVES`, or `PROCURED_VIA` to
strong dependencies without a separately evaluated policy decision.

## 3. Non-negotiable safety constraints

-   Never write to `CompanyBrainBenchmark` or `CompanyBrainSmokeTest`.
-   Use a fresh experimental graph such as `CompanyBrainG23Pilot`. If it
    exists, inspect it and choose a new documented name rather than
    clearing it.
-   Preserve all existing G2.2 graphs and reports.
-   No full-benchmark ingestion.
-   No production retrieval-default or impact-policy changes during
    evaluation.
-   Do not restart, recreate, or rebuild the FalkorDB container: it has
    no mounted volume and rebuild durability is unverified.
-   Keep API keys in ignored `.env`; never print or commit secrets.
-   Do not weaken or delete tests.
-   SDK write counters are not proof of writes: verify graph structure
    and read-back.
-   Keep model output, source evidence, validator decisions, and human
    labels distinct.
-   Never equate a verbatim quote with a verified relationship.
-   If the write target or graph state is unclear, stop and inspect
    before writing.

## 4. Task A --- Build the human-adjudicated gold set

### Inspect first

Read the G2.2 report and existing artifacts, including where present: -
`docs/phase-g2-live-pilot-report.md` -
`reports/phase-g2-live-pilot.json` -
`reports/phase-g2-live-evidence-ledger.jsonl` - Phase G relationship
ledger/evaluation artifacts -
`scripts/evidence_extraction_strategy.py` -
`scripts/sentence_evidence_fallback.py` -
`scripts/relationship_evidence.py` -
`scripts/relationship_evidence_store.py` -
`scripts/evaluate_g2_evidence.py` - Existing G2 regression tests

Confirm paths in the repository; do not assume every artifact is at the
listed location.

### Sample selection

Use a manageable sample from the four pilot documents. Include: -
Plausible supported relationships. - Exact quotes naming only one
endpoint. - Both endpoints present but predicate unsupported. -
Direction ambiguity/passive voice. - Cross-type identity ambiguity such
as Redwood Inference. - Path fragments such as
`private-installer/cmd/indexer`. - Procurement confused with runtime
dependency. - Negation, hypothetical, conditional, and planned claims. -
Generic `RELATED_TO` and simple co-occurrence.

Include hard negatives, not just cases the validator handles well.

### Deliverables

Create: - `reports/phase-g2-gold-set.jsonl` -
`docs/phase-g2-gold-set-guidelines.md` -
`reports/phase-g2-gold-set-summary.md`

Each gold JSONL row should include a stable gold ID, source
document/chunk IDs, exact source span, subject, predicate, object,
relationship-present label, endpoint identity correctness, predicate
support, direction correctness, modality, source-support label,
strong-impact eligibility, and reviewer notes. Use actual source data;
any examples in the guide are schema illustrations only.

Suggested labels: - `source_support`: `supported`, `unsupported`,
`ambiguous`, `not_enough_context` - `modality`: `asserted`, `negated`,
`hypothetical`, `conditional`, `planned`, `unclear`

Use explicit uncertainty instead of forcing a label. Human reviewers
must inspect the original chunk, not just the extracted tuple. Keep
model output and validator judgments separate from gold labels. If
feasible, have a second reviewer label a subset and record
disagreements. Freeze a gold-set version before tuning rules.

The guidelines must explain co-occurrence vs predicate support,
direction, passive voice, modality, entity identity,
procurement/membership, strong-impact policy, and how
uncertainty/disagreement is recorded.

## 5. Task B --- Select dependency-rich documents

Choose **10--15 documents that explicitly state runtime dependencies**,
preferably including documents that generated candidate `DEPENDS_ON`
edges in Phase G.

1.  Inspect Phase G ledgers and evaluation artifacts.
2.  Find source text containing explicit dependency/call/requirement
    statements. These are search cues, not automatic gold labels.
3.  Include positive examples and hard negatives.
4.  Record selection reasons before running extraction.
5.  Run both extractors on exactly the same source documents.
6.  Do not select examples based only on graph edges; those edges are
    being evaluated.

Create `reports/phase-g2-dependency-pilot-manifest.json` with document
IDs, source types, content hashes, selection reasons, previous candidate
dependency status, graph name, extractor/prompt versions, timestamp, and
configuration.

Use a fresh experimental graph (e.g. `CompanyBrainG23Pilot`). Verify its
initial state, record a baseline, run a safety/dry-run check, and verify
actual writes/read-back after ingestion. Do not reset a graph containing
unknown work.

## 6. Task C --- Fair extractor comparison

Run the previous/default extractor and quote-first extractor on the same
10--15 documents. Record SDK/model/provider, prompt, ontology, chunking
configuration, run number, and timestamp. Extraction is
non-deterministic, so do not treat one output count as a stable rate.

Report numerator, denominator, and definition for: 1. Quote exactness.
2. Endpoint binding. 3. Predicate support. 4. Direction correctness. 5.
Entity identity accuracy. 6. Relationship precision against gold labels.
7. Valid-relationship retention/recall against gold relationships. 8.
Unsupported relationships admitted to strong traversal. 9. Abstention
quality. 10. Evidence traceability. 11. Idempotency after repeat writes.
12. Latency and approximate API usage/cost, where measurable.

Do not claim accuracy, precision, or recall from quote exactness alone.
If the sample is too small, report counts and cases rather than
overinterpreting percentages.

For every reviewed relationship, preserve the source span, gold label,
both extractor outputs, validator results, fallback candidate,
eligibility decision, and mismatch explanation.

## 7. Task D --- Keep sentence fallback as a cross-check

G2.2 found 68 fallback candidate sentences across 83 occurrences, with
endpoint binding by construction, but the fallback reached
`source_backed` for the same three records as model quotes. Keep it as a
cross-check, not the primary extraction path, until the larger pilot
demonstrates benefit.

Measure whether it: - Recovers valid gold relationships. - Selects exact
source spans. - Finds sentences with both endpoints but unsupported
predicates. - Preserves direction, negation, modality, and identity. -
Selects headings, paths, or unrelated nearby sentences. - Improves
recall without increasing strong-impact false positives.

If no suitable sentence exists, return no adequate evidence and keep the
relationship ineligible.

## 8. Task E --- Validate impact traversal without changing production policy

Test changes experimentally only. A relationship is eligible only if the
existing checks pass: - Exact, supported source span. - Both endpoints
bound to evidence. - Predicate support. - Correct direction. -
Unambiguous identity. - Asserted---not negated, hypothetical,
conditional, or merely planned. - Predicate permitted by the
strong-impact policy.

Test complete paths. Every hop must have its own traceable evidence; a
valid first hop cannot compensate for an unsupported second hop.

Required negative tests: - `RELATED_TO` alone does not qualify as
dependency. - `PROCURED_VIA`, `MEMBER_OF`, `OWNS`, and `INVOLVES` do not
automatically qualify. - Path fragments do not become entity
endpoints. - Negated/hypothetical statements do not become asserted
dependencies. - Ambiguous cross-type names fail closed. - Missing
evidence fails closed. - Evidence for one occurrence cannot support a
different edge. - An unsupported intermediate hop invalidates a strong
impact path. - SDK write counters are not used as write verification.

## 9. Task F --- Retrieval, only where measured evidence justifies it

Earlier evaluation showed hybrid retrieval improved document recall, but
answer-bearing evidence was still found for only 5/8 questions. Do not
assume retrieval is solved.

-   Keep lexical retrieval as a fallback.
-   Keep hybrid retrieval provisional until re-evaluated.
-   Check whether retrieved chunks contain the actual answer-bearing
    sentence, not just a relevant header.
-   Preserve exact quote and source provenance in API results.
-   Add regression tests for previously missed answer-bearing facts.
-   Do not rewrite retrieval or change production defaults solely
    because document recall improved.

This is secondary to gold-set and dependency validation.

## 10. Task G --- Demonstrate Change Impact Radar end to end

After the evaluation gate, demonstrate a question such as: **"What could
break if we change Authentication?"**

Use actual entities and evidence from the dataset. Never hardcode an
illustrative dependency as a real finding.

The response should show: 1. Calibrated summary of potential impact. 2.
Ordered graph path. 3. Exact source evidence for every hop. 4. Evidence
status and uncertainty. 5. Missing evidence and unresolved ambiguity. 6.
Honest abstention if no eligible path exists.

Reuse existing FastAPI routes and response contracts. Do not create a
second query pipeline. Build only the smallest useful React UI for
asking a question and displaying paths/citations. If time is short,
prefer a reliable API demonstration and simple interface over broad
unfinished UI.

Do not add live connectors, authentication, Redis, Kafka, Kubernetes, or
enterprise deployment unless a specific demo requirement makes them
essential.

## 11. Tests and verification

Run documented focused tests and the relevant full suites. Do not assume
counts or paths.

### Unit coverage

-   Gold-label schema/serialization.
-   Exact quote and offsets.
-   Endpoint binding and substring traps.
-   Predicate/direction checks.
-   Negation, modality, ambiguity.
-   Fail-closed impact eligibility.
-   Fallback candidate/no-candidate behavior.
-   Deterministic IDs and idempotency.

### Integration coverage

-   Evidence links to the correct subject, object, chunk, and document.
-   Multiple occurrences for one logical pair remain distinct.
-   Quotes read back identically.
-   Repeated writes do not duplicate records.
-   Actual writes verified independently of SDK counters.
-   Protected-graph write guard.
-   Multi-hop traversal excludes paths containing ineligible edges.
-   Existing G2.2 regression tests remain passing.

Snapshot `CompanyBrainSmokeTest` and `CompanyBrainBenchmark` before and
after. Confirm unchanged. Do not restart the DB container. Record test
outputs and any failures without weakening tests.

## 12. Required deliverables

-   `reports/phase-g2-gold-set.jsonl`
-   `docs/phase-g2-gold-set-guidelines.md`
-   `reports/phase-g2-gold-set-summary.md`
-   `reports/phase-g2-dependency-pilot-manifest.json`
-   `reports/phase-g2-dependency-pilot.json`
-   `docs/phase-g2-dependency-pilot-report.md`
-   Test output and graph-integrity evidence
-   If completed: API/UI demo wiring and
    `docs/change-impact-radar-demo.md` with the exact question, source
    documents, path evidence, limitations, and reproduction steps

Never create placeholder metrics or claim work ran when it did not.

## 13. Decision gates

**Gate 1 --- Gold set quality:** Labels reference original source text;
ambiguity and disagreement are recorded; hard negatives are included.

**Gate 2 --- Fair comparison:** Both extractors use the same documents;
the experimental graph is isolated; metrics have explicit denominators;
false positives and missed true relationships are both reported.

**Gate 3 --- Impact safety:** No unsupported or ambiguous relationship
enters strong traversal in evaluated cases; every hop has evidence;
negative tests pass.

**Gate 4 --- Demo integrity:** Demonstrate a real supported impact path
if the data contains one. If it does not, show honest abstention. Never
fabricate a dependency for a better demo.

Do not invent arbitrary precision/recall thresholds before seeing
gold-set size and class balance. Review the labelled results, then agree
on acceptance criteria.

## 14. Execution order before the 18 October deadline

1.  Inspect artifacts and freeze a small gold set.
2.  Select 10--15 dependency-rich documents and record the manifest.
3.  Run the controlled extractor comparison and calculate metrics.
4.  Fix only high-impact correctness defects revealed by labels.
5.  Demonstrate one end-to-end impact investigation with citations and
    abstention.
6.  Produce the report and demo checklist.

If time is tight, prioritize defensible evaluation and one reliable
scenario over more documents, infrastructure, or broad UI work.

## Final instruction

Work incrementally: inspect before editing, make the smallest change
that advances the current gate, run focused tests, then the relevant
full suite. Preserve existing work and artifacts. Verify actual outputs
before claiming success.

**G2.3 succeeds when Company Brain identifies real dependencies,
preserves their source evidence, and uses only defensible relationships
for impact analysis. Exact quotes are the foundation; human-validated
relationship correctness is the next milestone.**
