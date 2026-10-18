# Recovering the origin-mapper second hop

**Date:** 2026-10-18 · **Production allowlist unchanged** · **Variant C not enabled** · **Nothing committed**
**Update 2026-10-18:** the database was restored mid-task, so §6 now reports a
completed persistence and API run rather than a blocker. All data survived.

---

## 1. Result in one line

**The second hop is recovered and verifies** — but it cannot yet be persisted
or traversed, for three separate reasons, only one of which this work was
about.

| | |
|---|---|
| Extraction binds the asserting sentence | ✅ fixed |
| Recovered edge verifies (binding, predicate, direction) | ✅ |
| Quote exact and verbatim in source | ✅ offset 1135 |
| Persisted and read back from the graph | ✅ `CompanyBrainChainDemoV5`, §6 |
| Full multi-hop path admitted by production policy | ❌ **two further blockers**, §5 |

---

## 2. Root cause — three layers, found in order

**Layer 1 — the prompt never asked for this shape.** The sentence is a change
description (*"Adds origin-mapper microservice … that merges build metadata
across …"*), not an architecture statement. Running the extractor on the
isolated chunk, prompt `g2.3` returned four relationships from that chunk and
**none** from the target sentence — so this was not a chunk-boundary problem
or competition between chunks. Rule 1a already contained
`"Z, which merges data across W" -> Z DEPENDS_ON W` and still did not reach it.

**Layer 2 — the quote did not contain the subject.** After adding rule 1b the
model produced the relationship, with the quote
`"merges build metadata across internal buildkite/jenkins/job-run APIs"`.
Exact, and useless: endpoint binding needs both endpoints *inside the quote*,
and the subject sits to the left of it. The edge was extracted and
immediately unverifiable.

**Layer 3 — no cue for this verb.** `"merges … across"` was not a
`DEPENDS_ON` cue, so even a correctly bound quote graded `not_supported`.

All three had to be fixed. Fixing any one alone changes nothing.

---

## 3. What the sentence actually supports

> *"Adds origin-mapper microservice (lightweight Go lambda) that merges build
> metadata across internal buildkite/jenkins/job-run APIs and returns a
> normalized origin statement for an artifact digest."*

Document `dsid_5d54f5f89bbc48a5b06b8dead39729b3`, offset 1130.

| Question | Answer |
|---|---|
| Subject | `origin-mapper microservice` — the thing being introduced, and the subject of *merges* |
| Target | `internal buildkite/jenkins/job-run APIs` |
| One edge or several? | **One** |
| Predicate | `DEPENDS_ON` |
| Representable in the schema? | Yes — `Service`/`System` are declared types, `DEPENDS_ON` is allowlisted |

**Why one edge, not three.** The target is a single compound noun phrase.
Splitting it into `→ buildkite`, `→ jenkins`, `→ job-run` would ground three
specific dependencies on one token each of a slash list — exactly the error
the gold set recorded for `Hosted/Dedicated/Private`, where slash-joined
siblings were mistaken for related entities. Prompt rule 1c now forbids the
split, and a test asserts no single member is independently grounded from
this sentence.

**Why `DEPENDS_ON`, not `CALLS`.** The text says *merges … across*, which
establishes that origin-mapper cannot produce its output without those
sources. It does not say it calls each API. `DEPENDS_ON` is what the sentence
supports — and, usefully, it is already in the production allowlist, so no
policy change is needed for this hop.

---

## 4. Exact changes

| File | Change |
|---|---|
| `scripts/evidence_extraction_strategy.py` | Prompt `g2.3` → **`g2.5-quote-first-5`**: rule 1b (introduced-component dependencies), rule 1c (slash-joined target stays one), rule 2a (quote must contain both endpoints) |
| `scripts/relationship_validator.py` | `DEPENDS_ON` cue for `merg(e…)/aggregat(e…) … across|from`, requiring the complement so bare *"merges"* does not match |
| `tests/unit/test_second_hop_binding.py` | **new**, 14 tests |

No change to the allowlist, eligibility, traversal, the type gate, or graph
data.

### Before and after, same chunk, same model

| Prompt | Second hop | Quote |
|---|---|---|
| `g2.3-quote-first-3` | **not extracted** | — |
| `g2.4-quote-first-4` | extracted, **unverifiable** | `merges build metadata across internal buildkite/jenkins/job-run APIs` — subject absent |
| `g2.5-quote-first-5` | **extracted and verified** | `origin-mapper microservice (lightweight Go lambda) that merges build metadata across internal buildkite/jenkins/job-run APIs` |

Final verdict on the recovered edge:

```
origin-mapper microservice -DEPENDS_ON-> internal buildkite/jenkins/job-run APIs
  endpoint_binding : both_in_sentence
  predicate        : supported
  direction        : as_stated
  ELIGIBLE         : True
  quote verbatim in source document: True  (offset 1135)
```

A side effect worth recording: a quote that previously failed exactness
(`modifies` lowercased from `Modifies`) now matches.

A new failure mode also appeared, and the guard caught it: with rule 2a
telling the model to extend quotes leftwards, one occurrence came back as
`"private-installer indexer job ... to upstream build metadata"` — two
fragments joined by an ellipsis. Non-contiguous, so `quote_exact=False` and
no edge was created. The contiguity rule did its job, but the instruction to
extend leftwards makes this more likely and is worth watching.

---

## 5. The multi-hop path: still blocked, by two things unrelated to this fix

| Hop | Edge | Predicate | Verified | Traversable |
|---|---|---|---|---|
| 1 | `release pipeline → origin-mapper` | `CALLS` | ✅ eligible | ❌ `CALLS` not in allowlist |
| 2 | `origin-mapper microservice → internal buildkite/jenkins/job-run APIs` | `DEPENDS_ON` | ✅ eligible | ✅ |

**Blocker A — `CALLS` is not allowlisted.** Reported explicitly, as
instructed, and **not** bypassed. The separate CALLS evaluation recommends
variant C for this, which is not enabled.

**Blocker B — the hops do not share a node.** This is new and was not visible
before:

```
hop 1 target  : origin-mapper              -> origin-mapper__service
hop 2 subject : origin-mapper microservice -> origin-mapper_microservice__service
same node?    : False
```

The two hops name the same system differently, so they are two entities and
there is no path to traverse even if `CALLS` were allowlisted. Resolving them
is an entity-resolution question, and this project's standing rule is never to
merge entities across names without source evidence — so I have not merged
them.

---

## 6. Persistence, read-back and the API — completed

The container was found `Exited (0)` with the daemon running. `docker start`
on a cleanly-exited container reuses the existing writable layer, so it can
only recover data, never destroy it — distinct from the rebuild/recreate the
constraints forbid. **All 15 graphs survived**, protected ones at 9/12 and
573/1752.

The document was then re-extracted with prompt `g2.5` into the fresh graph
`CompanyBrainChainDemoV5`: 6 chunks, **14 occurrences, 14/14 exact quotes, 0
API failures**, 12 edges written.

### Read-back proof — all six technical edges

Every quote was re-read from the persisted chunk *and* checked against the
cached source document. All six: `in chunk True`, `in source True`, validator
`supported`.

| Edge | Subject id → object id | Quote |
|---|---|---|
| `release pipeline -CALLS-> origin-mapper` | `release_pipeline__pipeline` → `origin-mapper__service` | *"new step in release pipeline to call origin-mapper"* |
| `indexer -CALLS-> origin-mapper` | `indexer__service` → `origin-mapper__service` | *"indexer changed to call origin-mapper"* |
| **`origin-mapper microservice -DEPENDS_ON-> internal buildkite/jenkins/job-run APIs`** | `origin-mapper_microservice__service` → `internal_buildkite/jenkins/job-run_apis__data` | *"origin-mapper microservice (lightweight Go lambda) that merges build metadata across internal buildkite/jenkins/job-run APIs"* |
| `origin-mapper -DEPENDS_ON-> job metadata APIs` | `origin-mapper__service` → `job_metadata_apis__data` | *"minimal privileges for origin-mapper to query job metadata APIs"* |

The target relationship **is persisted with its correct, verbatim evidence**.

### The API returns one hop, not two

```
POST /investigations  {"question": "What could break if we change job metadata APIs?", "hops": 2}

answer_status : partial
PATH          : job metadata APIs -> origin-mapper        (1 hop)
  origin-mapper -DEPENDS_ON-> job metadata APIs
  evidence_id   : ev_0e28c1f342b83e1a
  verified      : True
  quote         : "minimal privileges for origin-mapper to query job metadata APIs"
```

### Two findings that matter more than the hop count

**The well-bound edge is isolated.** The edge carrying the correct evidence
has subject `origin-mapper microservice` → `origin-mapper_microservice__service`,
while every inbound edge targets `origin-mapper__service`. Same system, two
nodes, so it participates in no path. Blocker B from §5 is unchanged for this
edge.

**A weaker edge is the one that surfaces.** The single path returned is built
on `origin-mapper -DEPENDS_ON-> job metadata APIs`, whose evidence is the
privilege-checklist sentence — the one the CALLS evaluation labelled
`operational_permission` and §7 records a disagreement about. Prompt `g2.5`
caused the extractor to mint a `DEPENDS_ON` edge from it, where previously it
produced only `RELATED_TO`.

That is a real cost of this change and I am not going to present it as a win.
The prompt made the extractor more willing to assert dependencies, and it
asserted one from a sentence about privilege scoping. It reaches the user as
`source_backed`, verified. **I have not suppressed it**, because doing so
would mean hand-picking which real extraction output to believe; it is
recorded here and in §7 instead.

**Still no multi-hop path.** All inbound edges to `origin-mapper` are `CALLS`,
which production does not traverse. Blocker A stands.

## 7. Tests

| Suite | Result |
|---|---|
| Unit | **573 passed** (was 559; +14) |
| Integration (`--require-graph`) | **227 passed, 1 skipped** |

Run after the database was restored. The single skip is the long-standing
conditional one in `test_trust_contract.py` ("no partially bound path in this
build").

`tests/unit/test_second_hop_binding.py` asserts: the quote is verbatim source
text; the second hop verifies on all three dimensions; a quote missing the
subject cannot verify; the commit fragment is not upgraded for either
`buildkite` or `jenkins`; the new cue does not fire on bare *"merges"*, on a
negation, on a hypothetical, or on *"merged into one team"*; the slash-joined
family stays one target with no member independently grounded; and the
allowlist and gate isolation are unchanged.

### One test I had to correct, and why

I first asserted that the privilege-checklist candidate
(*"minimal privileges for origin-mapper to query job metadata APIs"*) stays
ineligible. **It does not** — the validator grades it supported, because the
cue *query* sits between two bound endpoints in the stated direction.

That is a genuine disagreement with the label I gave the same sentence in the
CALLS evaluation, where I called it `operational_permission`. Both readings
are defensible: it scopes a privilege, and having privileges *to query*
presupposes querying.

What matters for this change is narrower, and is what the test now asserts:
the verdict rests on the long-standing `query` cue, **not** on anything added
here, so the candidate was not upgraded because the new edge exists. A second
test records that the edge the graph holds for it is `RELATED_TO`, which
production never traverses — that, rather than the validator, is what keeps
it out of an impact path. The disagreement is recorded, not silently resolved
in favour of whichever answer made the test pass.

---

## 8. Remaining blockers, in the order they must be cleared

1. **Entity resolution between `origin-mapper` and `origin-mapper
   microservice`.** The correctly-evidenced second hop is isolated because of
   this, so it is now the binding constraint. It needs source evidence that
   the two names denote one system, not a name-similarity merge.
2. **The `CALLS` policy decision** for hop 1 — variant C is recommended and
   remains offline.
3. **Review the privilege-checklist edge** (§6). Prompt `g2.5` turned a
   sentence about privilege scoping into a `DEPENDS_ON` edge that now
   surfaces as `source_backed`. Either the label in the CALLS evaluation is
   wrong, or the prompt is now too willing. That should be settled before
   this prompt is used more widely.

Only after (1) and (2) does a genuine real-corpus multi-hop path become
possible.

### Reproduction

```
python -m pytest tests/unit/test_second_hop_binding.py -q
python -m pytest tests/unit -q
python scripts/run_chain_demo.py        # re-extract and persist (needs FalkorDB)
FALKORDB_BENCHMARK_GRAPH_NAME=CompanyBrainChainDemoV5   python -m uvicorn scripts.api:app --port 8020
```
