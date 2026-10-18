# Origin-mapper entity resolution

**Date:** 2026-10-18
**Graph touched:** `CompanyBrainChainDemoV5` (isolated demo graph) — only this one
**Status:** entity resolution fixed and verified; **multi-hop through the real API is still blocked**

---

## 1. What the source supports

The question was whether `origin-mapper` and `origin-mapper microservice` are the
same service. They are, and the document says so directly rather than merely
suggesting it by name similarity.

Document `dsid_5d54f5f89bbc48a5b06b8dead39729b3`
("aggregate artifact origins into release index for private-installer"),
chunk `085769ea-54ef-46c0-9ed1-49a77291dc8e`, verbatim:

> …the private-installer indexer job to query multiple artifact registries and
> cross-reference artifact digests to upstream build metadata **(via the new
> origin-mapper service)**. - Adds **origin-mapper microservice** (lightweight Go
> lambda) that merges build metadata across internal buildkite/jenkins/job-run
> APIs and returns a normalized origin statement for…

The two spellings are **31 characters apart**, in one sentence region, both
introducing the same newly added component. The same document then uses:

| Offset | Text | Spelling |
|---|---|---|
| 1104 | "(via the new origin-mapper service)" | `origin-mapper service` |
| 1135 | "Adds origin-mapper microservice (lightweight Go lambda)" | `origin-mapper microservice` |
| 1882 | "[x] Origin-mapper service implementation and unit tests" | `origin-mapper service` |
| 3007 | "tools/origin-mapper/: new Go service and adapters" | `origin-mapper` |

Plus eight further bare `origin-mapper` mentions. One component, three spellings.
There is no second origin-mapper in the corpus — no worker, no client, no CLI —
so there is nothing for a merge to collide with.

This is co-reference evidenced in the text, not string similarity.

## 2. What was actually broken

Extraction wrote **three separate entities**, and the dependency chain split
across two of them:

```
release pipeline ──CALLS──> origin-mapper__service                  (hop 1)
origin-mapper_microservice__service ──DEPENDS_ON──> …job-run APIs   (hop 2)
```

Two edges, two different intermediate nodes, no connected path.

Inspecting before changing turned up a second problem that would have made the
obvious fix useless. **All 17 entities in the demo graph were ungrounded**
(`spans = None`), because `EvidenceExtraction` records occurrence-level evidence
— quotes on edges and `MENTIONED_IN` links — instead of character offsets. R1
quarantines ungrounded entities, so `propose_merges` returned `[]` for the whole
graph. `origin-mapper` and `origin-mapper service` *already* shared the canonical
key `('origin-mapper', 'Service')` and still did not merge.

So adding a suffix word alone would have changed nothing.

## 3. The fix

Two rule changes in `scripts/entity_resolution.py`, both inside the existing
R1–R5 architecture. No string rewriting, no similarity matching.

**R2 — `microservice` restates the type `Service`.**

```python
"Service": ("service", "services", "svc", "microservice", "microservices"),
```

A suffix is only ever stripped from its own type, so this does nothing to a
Project, Team or Component named "… microservice".

**R1 — groundedness accepts a verified mention.**

`EntityRecord` gains `verified_mentions`: chunk ids where the entity's name was
found **as whole words in that chunk's text**. `grounded` is now
`spans OR verified_mentions`. Spans stay authoritative; this is additive.

The dangerous version of this change — accepting `source_chunk_ids` as
groundedness — was checked and **rejected**. The hallucinated `Checkout Service`
in the smoke graph carries `source_chunk_ids=['87e2a3c7…']`, identical to every
real entity. Citing a chunk proves nothing. What separates it is that
`"checkout service"` does not occur in that chunk's text at any casing, which is
exactly the reasoning the module was founded on. R1 still quarantines it.

`name_occurs_in` is boundary-anchored (`(?<!\w)…(?!\w)`) with `re.escape` on the
name. It had to be hardened twice, and the second time is worth recording
because the first version shipped with a defect and a test that passed anyway.

*Word boundaries.* A bare substring test grounds an entity called `API` on the
word "r**api**d" — the same defect the predicate cues carried before they were
wrapped in boundary assertions.

*Line breaks — the defect I introduced and then caught.* The first version
collapsed **all** whitespace, newlines included, before matching. Checked
against the real smoke chunk, that grounded `Checkout Service` — the very
entity this rule is supposed to quarantine. The document's metadata header
reads:

```
Project: Checkout
Service: Authentication
```

Collapsing the newline joins the end of one line to the start of the next and
manufactures the phrase "Checkout Service", which the document never says. The
fix: a name must match **within one line**. Runs of spaces and tabs inside it
stay flexible (`[ \t]+`); a newline — real or the literal `\n` this corpus has
carried before — is a hard boundary.

The conservative direction is deliberate. Failing to match a name wrapped
across a line break only quarantines an entity for review, which is R1's
documented safe state. Matching across one launders an unsupported entity into
a supported one.

**`scripts/merge_entities.py`** gained `--graph-name` so an isolated graph can be
targeted. The protected graphs remain the only values of `--graph`, and neither
was run.

## 4. Tests

`tests/unit/test_origin_mapper_resolution.py` — 33 new tests, all passing:

- all five spellings canonicalize to `('origin-mapper', 'Service')`
- the three entities form exactly one merge group, survivor `origin-mapper`
- each spelling is verbatim in the cited chunk
- **`origin-mapper worker`, `client`, `cli`, `adapter`, `private-installer` stay distinct**
- `microservice` is stripped from a Service and from no other type
- a Service literally named "microservice" keeps its name
- different types still never merge
- **citing a chunk is not groundedness** — the `Checkout Service` case
- **a line break does not manufacture a name** — the regression above
- only horizontal whitespace is flexible (`alpha\nbeta` ≠ "alpha beta")
- an ungrounded duplicate is never merged into a grounded one
- spans remain a groundedness signal
- `name_occurs_in` is whole-word (`API` ∉ "rapid", `Ledger` ∉ "Ledgerman") and treats regex metacharacters literally
- the production allowlist is unchanged

The groundedness tests now use the **real** smoke chunk text verbatim,
newlines included. The first version used a one-line chunk I wrote myself and
passed while the implementation was wrong — the same failure mode as the
`FakeItem` that mirrored a wrong SDK shape. A mutation check confirms the test
is not vacuous: the old implementation returns `True` for
`name_occurs_in("Checkout Service", SMOKE_CHUNK)` and fails the assertion; the
corrected one returns `False`.

**Suite: 833 passed, 1 skipped** (606 unit + 227 integration; baseline 800 + 33 new).
The one long-standing conditional skip is unchanged.

One caveat, reported rather than smoothed over:
`test_vector_retrieval.py::test_ordering_is_deterministic[hybrid]` failed once in
a combined run, then passed three times in isolation and on a full re-run. It
exercises live embedding responses and does not touch entity resolution. I am
calling it a pre-existing flake, but I have not proven that beyond those re-runs.

## 5. Verification

Merge applied to `CompanyBrainChainDemoV5`: **17 → 15 entities, RELATES unchanged
at 12** (lossless), mentions 25 → 23 (both duplicates cited a chunk the survivor
already cited, so `MERGE` deduped them — no chunk lost). Re-running proposes
nothing: idempotent.

Preserved on the survivor `origin-mapper__service`:

- `aliases = ['origin-mapper microservice', 'origin-mapper service']` — original mention text
- all **4** `MENTIONED_IN` chunks
- edge `fact` strings still read `(origin-mapper microservice, DEPENDS_ON, …)`
- every `source_quote` / `quote_chunk_id` / evidence id untouched
- direction and predicates unchanged

### The actual Cypher path

```cypher
MATCH p = (a:__Entity__)-[r1:RELATES]->(mid:__Entity__)-[r2:RELATES]->(b:__Entity__)
WHERE mid.name = 'origin-mapper'
RETURN a.name, a.id, r1.rel_type, mid.name, mid.id, r2.rel_type, b.name, b.id,
       r1.source_quote, r1.quote_chunk_id, r2.source_quote, r2.quote_chunk_id
```

Eight two-hop paths, every one through the single node `origin-mapper__service`.
The target chain:

```
(release pipeline)  ──CALLS──>  (origin-mapper)  ──DEPENDS_ON──>  (internal buildkite/jenkins/job-run APIs)
 release_pipeline__pipeline      origin-mapper__service            internal_buildkite/jenkins/job-run_apis__data
```

**Hop 1** — `release_pipeline__pipeline` → `origin-mapper__service`, `CALLS`
> "new step in release pipeline to call origin-mapper"
> chunk `085769ea-54ef-46c0-9ed1-49a77291dc8e`

**Hop 2** — `origin-mapper__service` → `internal_buildkite/jenkins/job-run_apis__data`, `DEPENDS_ON`
> "origin-mapper microservice (lightweight Go lambda) that merges build metadata across internal buildkite/jenkins/job-run APIs"
> chunk `085769ea-54ef-46c0-9ed1-49a77291dc8e`

Both quotes verbatim. **The two edges share the same intermediate entity id**,
`origin-mapper__service` — which was the point of the task.

The duplicate nodes `origin-mapper_service__service` and
`origin-mapper_microservice__service` are gone (0 rows each).

## 6. What is still blocked — read this before claiming multi-hop works

**The real API does not return this connected path, and I am not claiming a
successful multi-hop investigation.**

`InvestigationService.investigate("What could break if we change origin-mapper?",
mode="impact")` returns `answer_status=partial` with **`hops: 1`** paths only. The
`DEPENDS_ON` edge is returned, correctly bound to `origin-mapper__service` and
carrying its verbatim quote — the merge is visibly working — but the hop that
connects `release pipeline` to it is `CALLS`, and:

```
production allowlist: ['AFFECTS', 'DEPENDS_ON', 'PART_OF_SYSTEM']   CALLS in it: False
```

**Production traversal is still blocked by the `CALLS` allowlist, and enabling it
is not authorized.** `CALLS` was not added, and the offline policy evaluation in
`docs/calls-traversal-policy-evaluation.md` has not been acted on.

The block is stronger than a default: `retrieval.validate_rel_types` **rejects
`CALLS` even when passed explicitly per call** —

```
RetrievalError: unknown relationship type(s): ['CALLS']
```

— so the connected path cannot be produced through the retrieval API at all, by
any argument. The Cypher above is the only place it is observable. Enabling
`CALLS` would require separate authorization and its own validation; this work
does not constitute that validation and does not reduce what it would need.

The second hop also carries a known weakness unaffected by this change: its
`evidence_level` is `extracted_not_verified`, because the entity binding has not
been independently verified.

### Unchanged and re-verified

| | expected | actual |
|---|---|---|
| `CompanyBrainSmokeTest` | 9 nodes / 12 edges | 9 / 12 ✓ |
| `CompanyBrainBenchmark` | 573 nodes / 1752 edges | 573 / 1752 ✓ |
| `reports/phase-g2-gold-set.jsonl` | `2b8716d5…` | unchanged ✓ |
| `reports/phase-g2-dependency-pilot.json` | `2e4dbe7b…` | unchanged ✓ |

No ingestion was run, no container was restarted, no test was weakened or
skipped, and nothing was committed.

Measured directly against the protected graphs under the corrected rule
(read-only):

| | entities | newly grounded by the new signal | merge groups proposed | still quarantined |
|---|---|---|---|---|
| `CompanyBrainBenchmark` | 319 `__Entity__` | **0** | **0** | `Cascade FG` |
| `CompanyBrainSmokeTest` | 6 | **0** | **0** | `Checkout Service` |

That is the main evidence the R1 change did not loosen anything beyond the case
it was built for: across 319 benchmark entities it grounds nothing new and
proposes no merge, and in the smoke graph it still refuses the one entity it
was always supposed to refuse.

The merge already applied to the demo graph remains justified under the
corrected rule — all three spellings match within a single line of chunk
`085769ea…`, so the same group would be proposed today. Re-running proposes
nothing.
