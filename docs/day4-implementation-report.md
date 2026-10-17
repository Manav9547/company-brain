# Company Brain — Day 4: content retrieval and the dependency audit

**Date:** 2026-10-16
**Scope:** chunk-level content retrieval, composition with graph impact,
audit of the 33 flagged dependency edges, tests and evaluation.
**Outcome:** All acceptance criteria met. Document recall rose from 2/8
to 5/8, all four required end-to-end cases pass, and the 33 edges are
classified honestly — with a finding that materially softens the Day 3
alarm.

---

## 1. Headline

| | Day 3 | Day 4 |
| --- | --- | --- |
| Unit tests | 207 | **243** passing, exit 0 |
| Integration tests (`--require-graph`) | 101 | **123** passing, exit 0 |
| Document recall (8 benchmark questions) | 2/8 | **5/8**, all at rank 1 |
| Required end-to-end cases | — | **4/4** |
| Unsupported claims | — | **0** |
| Evidence integrity problems | — | **0** |
| 33 flagged edges | unclassified | **33 ledger records** |

`CompanyBrainSmokeTest` verified **byte-identical**: 9 nodes, 12 edges,
1 document, 6 entities, 5 triples.

---

## 2. Baseline, recorded before any edit

```text
git status --short          2 untracked (the two Day 4 briefs)
git log --oneline           a8d320a, c04877a, 6f56114, 812d9c1

python -m pytest tests/unit -q                    207 passed   exit 0
python -m pytest tests/integration --require-graph 101 passed   exit 0
```

Saved to `reports/baselines/day4-baseline-unit.txt` and
`…-integration.txt`. Both Day 3 figures reproduced exactly.

---

## 3. Actual schema (A1) — verified, not assumed

```text
Chunk     char_count, embedding, id, index, max_tokens,
          overlap_sentences, sentence_count, strategy, text, token_count
Document  content_hash, id, path          <- no loader metadata, as Day 1 found
```

223 chunks, 76–2,456 characters, mean 1,826.

**The decisive find:** `CALL db.indexes()` shows a **FULLTEXT index
already exists on `Chunk.text`**, alongside vector indexes on
`Chunk.embedding`, `__Entity__.embedding` and `RELATES.embedding`.

```text
Chunk:       embedding (VECTOR), text (FULLTEXT)
__Entity__:  embedding (VECTOR), name (FULLTEXT), description (FULLTEXT)
RELATES:     embedding (VECTOR)
```

So the plan's preferred option was available: no new store, no vector
database, no lexical scan written by hand.

---

## 4. Content retrieval (A2, A3)

`scripts/content_retrieval.py` (pure logic) and
`GraphRetriever.search_content()` (the query).

### Two measured corrections during implementation

**Space means AND.** The index treats `a b` as a conjunction. A
six-term question matched nothing, so the first implementation
abstained on questions whose documents were present. Joining with `|`
fixed it.

**Fewer, rarer terms win.** OR over every term then buried the answer
under chunks matching common words. Measured on qst_0089 ("three
runtime precision settings … fp32"):

| Search terms | Rank of the expected document |
| --- | --- |
| all 8 terms | not in the top 12 |
| top-4 by IDF | 10 |
| top-2 by IDF | **1** |
| rarest term alone (`fp32`) | **1** |

So the search uses the **three most distinctive terms**, chosen by
inverse document frequency computed in one bounded query
(`UNWIND $terms … count(c)`); the rest still count when re-ranking and
highlighting. Terms absent from every chunk are excluded from the
search slots — they have the highest IDF but can match nothing.

### Guarantees

- **No invented quotes.** Every excerpt is sliced from the stored chunk
  and checked with `passage in chunk_text` before return. A failure
  yields `status: incomplete` and an empty passage, never a paraphrase.
  Asserted on live data by
  `test_every_quoted_passage_is_verbatim_from_its_chunk`.
- **Generic terms cannot carry a result.** A query of only generic
  words abstains with a reason. IDF additionally de-weights words the
  hardcoded list does not name.
- **Negation survives.** Passages are whole sentences, so "is **not**
  enabled by default" cannot be clipped to "is enabled by default".
  Qualifiers (`not`, `only`, `unless`, `proposed`, `may`, …) are
  detected, listed in `qualifiers_present`, and raised as a limitation.
- **Score semantics stated.** Every item carries
  `score_semantics`: lexical relevance within one result set, *not* a
  probability, *not* comparable across queries.

### Evidence schema

`evidence_id`, `document_id`, `document_path`, `document_title`,
`source_type`, `chunk_id`, `chunk_index`, `passage`,
`passage_offsets`, `match_method`, `score`, `score_semantics`, `rank`,
`specific_terms_matched`, `generic_terms_matched`,
`qualifiers_present`, `source_locator`, `status`, `limitations`.

Locators are real headings (`## Purpose`, `h2. Subject line options`)
extracted from the chunk, or `null`. Never invented.

---

## 5. Composition (B) and API (D)

`scripts/investigation.py` is the shared service behind both
investigation endpoints.

| Mode | Behaviour |
| --- | --- |
| `content` | Passages only. Answers with no graph path. |
| `impact` | Resolve entity → traverse allowlisted predicates → attach a passage per edge. |
| `auto` | Deterministic router; explains its choice in `routing_reason`. |

Routing is a listed-cue lookup, not a model, and every response says
why it chose what it chose.

**Endpoints.** All four Day 3 endpoints are unchanged and now share the
service. Added: `POST /investigations` and `GET /content/search`.

Impact rules are preserved exactly: predicates limited to
`DEPENDS_ON`, `PART_OF_SYSTEM`, `AFFECTS`; depth default 2, max 3;
results default 25, max 100; only `chain`-shaped paths may be narrated
as chains.

### A bug this caught

The same edge appearing in two paths was cited in the first and
uncited in the second — an early `continue` skipped the id assignment
on later copies. The evaluation's "evidence on every edge" check caught
it. Fixed, and the passage search now covers both endpoints' chunks.

---

## 6. The 33-edge audit (C)

`scripts/audit_dependency_bindings.py` →
`reports/dependency_binding_review.jsonl`, one record per edge.

### The count reconciles exactly

A first run produced **36**, not 33. Day 3's `verify_claim()` reads the
chunks of **both** endpoints; reproducing it with only the source side
flags three extra edges.

```text
45  dependency-predicate edges in the graph
 9  pass using the source entity's chunks alone
 3  pass once the target's chunks are included    -> 12 passed (Day 3)
33  never co-located                              -> this ledger
```

Day 3's figures were correct. The audit now reproduces its definition.

### Outcomes

| Outcome | Count |
| --- | --- |
| `confirmed_source_supported` | **0** |
| `confirmed_false_or_misbound` | **0** |
| `plausible_needs_human_review` | **33** |
| `unverifiable_missing_source` | **0** |

Deterministic checks that *could* have produced a confirmed verdict,
and did not fire on any edge:

1. the fact's own triple is reversed relative to the edge → direction error;
2. an endpoint name appears in no reachable chunk → unsupported by the cited source;
3. no chunk text reachable at all → unverifiable.

Nothing was promoted, deleted or modified. `grep` for `DETACH DELETE`
or a `source_supported` write in the audit script returns **0**.

### The finding that matters

**31 of the 33 have both entities in the same paragraph.**

| Review priority | Count | Basis |
| --- | --- | --- |
| high | 12 | cross-type ambiguous name, or an ungrounded endpoint |
| low | 21 | both entities in one paragraph, no warnings |

So "33 edges failed the verifier" overstates the problem. The
sentence-level rule is strict by design, and most failures look like
relations stated across two sentences or inside a bullet list rather
than fabrications. The ledger turns a flat list into a queue of 12
worth a person's time first.

### Manual review of samples

Read directly against the source:

| Edge | Source text | Reading |
| --- | --- | --- |
| `/v1/internal/policy_synthesizer/generate` **PART_OF_SYSTEM** `Batch-Cache Policy Synthesizer` | document titled "Introduce Batch-Cache Policy Synthesizer" | plausible |
| `Customer Success` **PART_OF_SYSTEM** `Redwood Inference` | "the go-live protocol used by Redwood Inference"; Customer Success is a coordinated team | plausible, loose predicate |
| `Eng Infra` **DEPENDS_ON** `Redwood` | "Execution routing — Dedicated: route to Eng Infra" | **weak**: the text describes routing, not dependency |

The third is the kind of error the verifier is pointed at, but the
source does not *contradict* it, so it stays
`plausible_needs_human_review`. Absence of support is not proof of
falsehood — the plan's instruction, and the honest call.

---

## 7. Evaluation (E)

`python scripts/evaluate_day4.py --json reports/day4-evaluation.json`
→ exit 0.

### Metrics, reported separately

| Metric | Result |
| --- | --- |
| Document recall (top 5, 8 questions) | **5/8** — Day 3 graph-only was 2/8 |
| Top-1 document precision | **5/8** — every hit ranked first |
| Behaviour-test pass rate | **4/4** — *not* answer accuracy |
| Unsupported claims | **0** |
| Evidence integrity problems | **0** |
| Correct abstentions | **1/1** |

### Per question

| Question | Result |
| --- | --- |
| qst_0041 cross-region failover | HIT rank 1 |
| qst_0074 invalid tool schemas | HIT rank 1 |
| qst_0089 runtime precision settings | HIT rank 1 |
| qst_0125 autoscaling formula | HIT rank 1 |
| qst_0189 installer provenance | HIT rank 1 |
| qst_0025 latency escalation threshold | MISS |
| qst_0033 audit log retention | MISS |
| qst_0232 tool-result merge policy | MISS |

The three misses are lexical: the question's wording does not appear in
the document. qst_0033 asks about "minimum audit log retention" where
the source says Cascade "need audit logs retained for 400 days". That
is the known limit of lexical matching, stated rather than papered over.

The Day 3 `runtime` false hit is gone: that question now retrieves the
correct document by passage.

### Required cases — 4/4

| Case | Result |
| --- | --- |
| Technical content | 10 passages with full provenance, correct document rank 1 |
| Multi-hop impact | 1 chain-shaped 2-hop path, **evidence id on every edge** |
| Unanswerable | abstained |
| Ambiguous entity | 3 candidates returned, no impact assessed |

---

## 8. Commands and exit codes

```powershell
python -m pytest tests\unit -q
#   243 passed                                       exit 0

python -m pytest tests\integration --require-graph
#   123 integration tests RAN
#   123 passed                                       exit 0

python scripts\evaluate_day4.py --json reports\day4-evaluation.json
#   4/4 behaviour, 5/8 recall, 0 unsupported claims  exit 0

python scripts\evaluate_questions.py          # the Day 3 evaluation
#   6/6 behaviour cases                              exit 0

python scripts\audit_dependency_bindings.py
#   33 records written                               exit 0
```

No skips, no failures, no xfails.

### Safety checks

| Check | Result |
| --- | --- |
| Smoke graph byte-identical | **yes** — (9, 12, 1, 6, 5) |
| Idempotency tests | 5 passed |
| `.env` ignored | yes; key in no tracked file |
| Physical `:DEPENDS_ON` query added | no (the only match is a docstring warning against it) |
| Arbitrary Cypher path | none — 4 allowlist tests pass |
| Bulk delete / auto-promotion of the 33 | none — 0 matches in the audit script |

---

## 9. Files

**Added:** `scripts/content_retrieval.py`, `scripts/investigation.py`,
`scripts/audit_dependency_bindings.py`, `scripts/evaluate_day4.py`,
`tests/unit/test_content_retrieval.py`,
`tests/integration/test_content_and_investigation.py`,
`reports/dependency_binding_review.jsonl`,
`reports/day4-evaluation.json`, `reports/baselines/*`, this report.

**Changed:** `scripts/retrieval.py` (content retrieval, IDF weighting,
three new named queries), `scripts/api.py` (two additive endpoints),
`tests/unit/test_retrieval_validation.py` (closed-set list).

**Unchanged:** every Day 1–3 script and endpoint.

---

## 10. Limitations and risks

1. **Lexical retrieval finds wording, not meaning.** 3 of 8 misses are
   paraphrase failures. Semantic retrieval would need the existing
   `Chunk.embedding` vector index, which is present but unused; that is
   a deliberate next decision, not an oversight.
2. **Nothing judges whether a passage answers the question.** Document
   recall measures retrieval, not correctness. No LLM judge was used.
3. **All 33 edges still need a human.** The audit prioritises them; it
   resolves none.
4. **Only 12 of 45 dependency edges have sentence-level support**, and
   impact answers are built from the rest at
   `extracted_not_verified`.
5. **Twelve questions is a smoke evaluation**, not a benchmark result.
6. **Four source types of nine.** No Jira, Linear or Slack.
7. **Cross-type ambiguity affects 15 names**, unresolved by design.

---

## 11. Acceptance criteria

- [x] All unit tests pass — 243, exit 0
- [x] All integration tests pass with `--require-graph` — 123, no skips
- [x] A technical-content question returns a source-backed chunk passage
- [x] A multi-hop impact question returns a valid chain with evidence for every edge
- [x] An unanswerable question abstains
- [x] No unsupported claim in tested cases — 0
- [x] Every claim has evidence ids, or is labelled a hypothesis
- [x] Wrong-target and `Cascade FG` tests still pass
- [x] All 33 flagged edges have ledger entries; no bulk promotion or deletion
- [x] Day 1 smoke graph byte-identical
- [x] `.env` ignored; no secrets tracked
- [x] Evaluation reports failures and limitations honestly

### The next decision for you

Whether to use the **existing but unused `Chunk.embedding` vector
index** for semantic retrieval. It would likely close the three
paraphrase misses, and it needs no new infrastructure — the vectors are
already in FalkorDB. It is the single highest-value next step, and it
is your call, not mine.

**Stopping for review. No frontend and no Day 5 work has begun.**
