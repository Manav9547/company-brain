# Company Brain — G2.3.1 Implementation Guide
## Gold Alignment, Human Review, Strong-Impact Type Gate, and Safe Demo

**Purpose:** Close the measurement gap in the G2.3 dependency pilot before expanding extraction coverage or building the Change Impact Radar demo.

**Sequence**
1. Align gold labels to the five documents already evaluated.
2. Human-review the existing 17 gold rows and new labels.
3. Evaluate an entity-type gate as a separate offline experiment.
4. Run the remaining seven dependency-rich documents.
5. Build the Change Impact Radar demo only after evaluation gates pass.

Keep FalkorDB and GraphRAG SDK. Keep quote-first extraction as the research direction. Do not change production strong-impact policy until the offline evaluation supports the change.

---

## 0. Non-negotiable safety constraints

- Never write to `CompanyBrainSmokeTest` or `CompanyBrainBenchmark`; both are protected.
- Use isolated G2.3 graphs for experiments. Create a new isolated graph if an experiment would overwrite prior results.
- **Do not restart, recreate, or rebuild the database container.** Docker inspection showed no mounted volume; persistence across rebuilds is untested.
- Do not ingest the full EnterpriseRAG-Bench corpus. This phase covers only the selected twelve dependency-rich documents.
- Do not change production impact policy during gold alignment or baseline evaluation.
- Do not weaken, skip, or delete tests to make a gate pass.
- Keep API keys in ignored `.env`; `.env.example` must contain placeholders only.
- SDK write counters can lie: verify actual writes through graph read-back.
- The SDK physical relation type is `RELATES`; semantic predicates are stored in `r.rel_type`. Never query physical `:DEPENDS_ON`.
- Do not automatically treat `RELATED_TO`, `OWNS`, `MEMBER_OF`, `INVOLVES`, or `PROCURED_VIA` as technical dependencies.
- Never present an unverified or ambiguous path as a confirmed impact path. Abstention is an acceptable demo result.

## 1. Baseline and motivation

G2.3 evaluated five of twelve selected documents in isolated graphs.

| Measure | Quote-first | SDK default |
|---|---:|---:|
| Unit counted | 68 relationship occurrences | 28 merged edges |
| Exact verbatim quotes | 66/68 | 0/28 |
| Both endpoints locatable in one chunk | 46/68 | 12/28 |
| Predicate support | 2 supported, 1 uncertain, 65 unsupported | 0/28 supported |
| Direction explicitly supported | 2/68 | 0/28 |
| Strong-impact eligible | 2 | 0 |
| Unsupported claims admitted as strong impact | 0 | 0 |

**Do not compare 68 occurrences and 28 merged edges as if they share a denominator.** The default arm’s zero eligible edges means it failed closed because evidence was absent; it does not prove its extracted relationships were correct.

The existing gold set has 17 rows but does not cover the candidate universe for the five evaluated documents, so meaningful precision/recall is not yet available. The labels are AI-adjudicated, not human-confirmed.

A safety defect was found and fixed: “Northpeak Analytics wants to purchase Redwood Inference through AWS Marketplace” must not become a runtime dependency. Also, a linguistically asserted business/process relationship such as “Credits decisions depend on contract terms…” should not automatically qualify as a technical change-propagation edge.

## 2. Phase A — Freeze and inventory the current evaluation

### A1. Inspect existing artifacts

From the repository root:

```bash
git status --short
```

Inspect these files before changing anything:
- `reports/phase-g2-gold-set.jsonl`
- `docs/phase-g2-gold-set-guidelines.md`
- `reports/phase-g2-gold-set-summary.md`
- `reports/phase-g2-gold-evaluation.json`
- `reports/phase-g2-dependency-pilot-manifest.json`
- `reports/phase-g2-dependency-pilot.json`
- `reports/phase-g2-gold-candidates.json`
- `reports/baselines/phase-g2-3-comparison-run.txt`

Use the report and manifest to identify the exact five document IDs and source IDs. Do not infer identity from graph counts or ordering.

### A2. Reproduce the run carefully

Known commands:

```bash
python scripts/select_dependency_documents.py --write-manifest
python scripts/build_gold_set.py
python scripts/evaluate_against_gold.py --write
python scripts/compare_extractors.py --limit 5
```

Before running any command that overwrites an artifact, inspect its implementation and output paths. Preserve frozen baselines with versioned copies or separate output paths; never silently replace them.

Record commit hash, document IDs, model/prompt/configuration, graph names, command, timings, errors, and incomplete documents.

### A3. Verify graph isolation

Read, but do not write, the protected graphs. Previously recorded counts:
- `CompanyBrainSmokeTest`: 9 nodes / 12 edges.
- `CompanyBrainBenchmark`: 573 nodes / 1,752 edges.

If either differs unexpectedly, stop and investigate before proceeding.

## 3. Phase B — Align gold labels to the five-document candidate universe

**Goal:** Evaluate the exact five documents already extracted by both arms.

### B1. Define the candidate universe

Collect and preserve:
1. Every quote-first relationship occurrence.
2. Every SDK-default merged edge relevant to the same documents.
3. Source sentences/spans expressing a relevant dependency that either extractor missed.
4. Negative/near-miss examples: procurement, ownership, membership, intent, hypothetical language, negation, path fragments, headings, and business/process relations.

Keep occurrence-level and merged-edge records distinct. Give each candidate a stable ID and record source document, chunk/offsets, subject/object, predicate, exact quote or `no_quote`, extractor arm/output ID, and validator output.

Do not label extracted candidates alone. Add source-derived missed relationships, otherwise recall cannot be measured.

### B2. Preserve separate label dimensions

Follow `docs/phase-g2-gold-set-guidelines.md`. If fields must change, version the schema and document migration. Distinguish:
- Quote fidelity: exact contiguous source substring?
- Endpoint binding: does the quote support both endpoints?
- Predicate support: does the source assert the claimed relation?
- Direction: does the source support subject → object?
- Identity/type: are both endpoints unambiguous and correctly typed?
- Modality: asserted, negated, hypothetical, proposed, planned, desired, or completed/current?
- Technical impact eligibility: could this relation support technical change propagation?

Do not collapse these into one “supported” label. A linguistically valid relation may still be unsuitable for technical impact traversal.

### B3. Human-review the existing 17 rows first

Review `reports/phase-g2-gold-set.jsonl` against original source text using the guidelines.

For every row:
1. Verify source span and offsets.
2. Check the label against the written criteria.
3. Correct it with a concise source-grounded rationale if needed.
4. Record status explicitly: `human_confirmed`, `human_corrected`, or `needs_second_review`.
5. Preserve the prior AI-adjudicated label/rationale in audit history.

Do not call the set “human-reviewed” until a person has reviewed it. Keep unresolved disagreements explicit.

### B4. Keep labels independent from the validator

The gold-labeling code must not import or call `relationship_validator.py` to decide labels. Validator outputs can be stored beside gold labels for comparison, but source text and the written guidelines determine the gold label. Preserve tests that enforce this separation.

### B5. Report coverage and exclusions

Report:
- source-derived gold relationships;
- quote-first occurrences reviewed;
- SDK-default edges reviewed;
- relevant source relationships missed by each extractor;
- positive, negative, ambiguous, and unresolved counts;
- human-confirmed versus AI-adjudicated rows;
- documents/chunks covered;
- exclusions and their reasons.

If annotation is sampled rather than exhaustive, state the sampling method and call the result a sampled-candidate evaluation. Do not claim full recall without adequate source-level coverage.

### B6. Compute metrics only after alignment

Report at least:
- quote exactness;
- endpoint-binding rate;
- predicate-support precision;
- direction accuracy among judgeable cases;
- identity/type ambiguity rate;
- strong-impact precision and false admissions;
- recall for source-derived gold technical dependencies;
- abstention rate and unresolved-label count.

Use matching denominators. Report quote-first occurrences and SDK merged edges separately. Do not imply statistical certainty from this small pilot.

**Gate B:** Candidate coverage and exclusions are documented; the existing 17 rows have explicit review status; labeling is independent of the validator; metrics reproduce from saved artifacts.

## 4. Phase C — Evaluate an entity-type gate offline

**Do not deploy this policy change yet.** It is a hypothesis to test, not an assumed fix.

### C1. State the policy question

The report identifies a case like “Credits decisions depend on contract terms…”: grammatically asserted, but not necessarily a technical dependency for change propagation.

A candidate type hypothesis is:
- Potentially eligible: `Service`, `Component`, `System`, `Pipeline`, `Platform`
- Potentially ineligible: `Process`, `Concept`, `Record`, `Data`, `Role`

This is only a starting hypothesis. Some data entities can be genuine technical dependencies, and a `Service` label does not guarantee correct identity or evidence.

### C2. Build a separate offline experiment

Implement a separately named policy function/experiment flag that reads existing evidence and types and produces comparison results. It must not mutate production traversal eligibility.

Compare:
1. Current policy.
2. Candidate allowlist.
3. A stricter policy requiring both endpoints to have eligible technical types.
4. Missing/uncertain endpoint types, which should fail closed for strong impact.

For each, report retained true technical dependencies, rejected business/process false positives, false negatives, ambiguous types, precision/recall changes, and examples of paths retained/removed with quotes.

### C3. Include balanced cases

Include:
- Service → Service dependency;
- Component → API/Service dependency;
- Pipeline → Data dependency where source supports it;
- Team/Role → Service ownership or membership;
- Concept/Process → business decision;
- marketplace procurement;
- desired/planned/hypothetical dependency;
- passive-voice dependency;
- missing/ambiguous types.

The experiment must not “pass” by rejecting everything. It must retain known valid technical dependencies while rejecting known false positives.

### C4. Keep regression tests

Preserve tests for:
- “Northpeak Analytics wants to purchase Redwood Inference through AWS Marketplace” is not a runtime dependency.
- “Checkout Service wants to depend on Payments API for settlement” is not an asserted current dependency.
- A completed purchase alone does not establish runtime dependency.
- “Credits decisions depend on contract terms…” is not strong technical impact merely because it contains “depend on.”
- Passive voice does not justify an unsupported direction.
- Path fragments/headings are not entity mentions.
- Missing/ambiguous endpoint types fail closed.

Document lexical-validator limitations; do not claim full semantic understanding.

### C5. Record a decision

Document proposed policy, rationale, precision/recall trade-off, false negatives, unresolved cases, and recommendation to reject, revise, or advance for separate approval.

**Gate C:** The type gate is evaluated on the aligned gold set, retains known valid technical dependencies, and its false-negative trade-offs are reviewed. Production policy remains unchanged in this guide.

## 5. Phase D — Run the remaining seven documents

Begin only after Gates B and C pass, or the project owner explicitly accepts the documented limitations.

### D1. Freeze configuration

Keep SDK version/ingestion path, chunking, model/prompt, ontology, validator version, evidence schema, and policy arms fixed. Any necessary change is a new experimental arm.

### D2. Run in isolation

Use the existing twelve-document manifest. Verify that the five completed IDs are excluded from the remaining-seven list and that the unique total is twelve.

Use isolated graph names if existing pilot graphs would be overwritten. Never write to protected graphs or restart/rebuild the container.

For each document record chunks, occurrences, merged edges, API errors/retries, exact quotes, endpoint binding, predicate support, direction, identity, strong-impact eligible count, elapsed time, and available token/cost telemetry. Do not estimate cost without actual telemetry.

### D3. Evaluate consistently

Use the same frozen annotation protocol and policy arms. Label the new documents before reporting combined precision/recall. Report per-document and aggregate metrics.

### D4. Stop conditions

Stop and investigate if:
- a protected graph changes;
- write counters disagree with read-back;
- evidence nodes lack subject/object/chunk links;
- quotes fail exact read-back;
- unsupported/ambiguous edges become strong-impact eligible;
- a source is silently skipped or partially processed;
- any test is skipped, weakened, or deleted.

**Gate D:** All twelve documents have explicit completion status; evidence read-back is verified; evaluation is reproducible; safety checks pass.

## 6. Phase E — Build the Change Impact Radar demo

### E1. Core interaction

Example question: “What could break if we change Authentication?”

Return:
1. a concise answer or explicit abstention;
2. a bounded multi-hop path only when every edge is eligible;
3. source quote and document/chunk reference for each important edge;
4. a brief reason for including each edge;
5. uncertainty and missing-evidence notes;
6. clear separation of verified dependencies from weak context.

### E2. Traversal rules

- Use parameterized FalkorDB Cypher; never concatenate user text into Cypher.
- Keep default depth 2 and hard maximum 3.
- Traverse only approved strong-impact predicates backed by verified occurrence-level evidence and unambiguous identity/type.
- Do not traverse `RELATED_TO`, `OWNS`, `MEMBER_OF`, `INVOLVES`, or `PROCURED_VIA` as strong dependencies by default.
- Distinguish “no supported path found” from “no evidence was recorded.”
- Treat sentence fallback as diagnostic/cross-check, not proof.
- Never promote an edge because a model-generated `fact` sounds plausible.

### E3. Demo scenarios

Prepare:
- a supported technical path, if one exists in the evaluated corpus;
- a weak-context-only query that must abstain;
- procurement/intent false positive;
- ambiguous endpoint type;
- missing evidence.

If no query has a fully supported path, demonstrate abstention and state what evidence is missing. Do not invent a successful path.

### E4. Citation integrity

Every displayed claim must resolve to an original document/chunk and exact quote. Verify quotes against source text. A graph edge alone is not evidence. Do not upgrade a quote that supports only one endpoint or a weaker predicate.

**Gate E:** No strong-impact path can surface without approved evidence; abstention works; citations are verifiable; the UI distinguishes evidence-backed impact from weak context.

## 7. Verification checklist

- [ ] Existing unit/integration suites pass; current baseline is 483 unit + 205 integration tests unless legitimately changed.
- [ ] No tests skipped, weakened, or removed.
- [ ] Gold tests validate schema, vocabulary, verbatim spans, unique IDs, and internal consistency.
- [ ] Gold labeling does not import/use the validator to generate labels.
- [ ] Intent, procurement, negation, hypothetical, direction, passive-voice, and path-fragment regressions remain covered.
- [ ] Every evidence record links to subject, object, and source chunk.
- [ ] Quotes read back exactly after graph writes.
- [ ] Idempotent reruns do not create duplicate evidence records.
- [ ] Protected graph counts and representative records remain unchanged.
- [ ] No container restart/rebuild occurred.
- [ ] Per-document status and exclusions are reported.
- [ ] Metrics distinguish occurrence-level from merged-edge-level units.
- [ ] Demo abstains when no fully supported path exists.

Inspect repository configuration and recent run notes to find the established test commands; do not guess a command. Run focused tests and then the full suite.

## 8. Required deliverables

1. Human-reviewed gold set with audit history and explicit review status.
2. Five-document aligned evaluation report with precision/recall where computable.
3. Offline entity-type gate experiment report, including false negatives.
4. Seven-document completion manifest and per-document reports.
5. Twelve-document combined evaluation with per-document and aggregate results.
6. Strong-impact policy decision record approved before production changes.
7. Demo verification report covering paths, abstentions, citations, and regressions.

## 9. Recommended Claude Code execution prompts

Give Claude Code one phase at a time. Ask it to inspect current scripts/schemas before editing, make the smallest necessary change, run focused tests then the full suite, and report exact files/commands/results.

### Prompt 1 — Gold alignment
> Implement Phase B only from this guide and `docs/phase-g2-gold-set-guidelines.md`. Inventory the exact five evaluated documents and candidate universe from both extractor arms. Extend gold labels to cover extracted candidates and relevant source-level misses. Human-review status must be explicit and must not be fabricated. Keep labeling independent of `relationship_validator.py`. Preserve frozen baselines, protected graphs, and tests. Do not change production policy or run the remaining seven documents. Report files changed, coverage, unresolved labels, and tests.

### Prompt 2 — Entity-type experiment
> Implement Phase C only as an offline policy experiment. Do not change production traversal eligibility. Compare current policy with candidate type-gate policies on the aligned gold set, including positive technical dependencies and negative business/process/procurement/intent cases. Report precision, recall, false negatives, ambiguous types, and examples. Preserve safety regression tests. Do not run the remaining seven documents or build the demo.

### Prompt 3 — Remaining seven documents
> After Gates B and C are reviewed, run Phase D on only the seven remaining documents from the existing twelve-document manifest. Freeze extraction configuration and record per-document metrics. Use isolated graphs; do not write to `CompanyBrainSmokeTest` or `CompanyBrainBenchmark`; do not restart/rebuild the container; verify evidence and quote read-back. Do not build the demo yet.

### Prompt 4 — Demo
> After the twelve-document evaluation and policy decision are approved, implement Phase E. Build Change Impact Radar using bounded parameterized FalkorDB traversal and occurrence-level verified evidence. Strong-impact paths must fail closed on missing quotes, unsupported predicates/direction, ambiguous identity/type, and unapproved relationship types. Include citations and uncertainty; demonstrate abstention when no valid path exists. Do not invent dependencies or alter protected graphs.

## 10. Go/no-go decision

**Do not jump from the current G2.3 report directly to the demo.** First align gold labels to the five documents already run, human-review the existing 17 rows, and evaluate the type gate offline. Then run the remaining seven documents. Only then decide whether the evidence supports a convincing Change Impact Radar demo.

Success means a small number of defensible, source-grounded impact paths—and reliable abstention everywhere else, not the largest graph or highest edge count.
