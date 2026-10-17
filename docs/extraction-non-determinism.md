# Extraction non-determinism

What varies between rebuilds, what does not, and how tests must be
written because of it.

## The behaviour

Entity and relationship extraction runs through an LLM
(`gemini/gemini-3.5-flash-lite`). Given the *same* documents and the
*same* ontology, a `--reset` rebuild produces a different graph each
time. Measured during Day 2 and Day 3:

| Rebuild | Result |
| --- | --- |
| Day 1 smoke document, run A | 5 entities |
| Day 1 smoke document, run B | 6 entities (added a `Checkout Service` that is in no document) |
| 30 benchmark documents, after ingest | 321 entities, 186 `RELATES` |
| after applying 2 merges | 319 entities, 186 `RELATES` |

Names drift too. The same service appeared as `Authentication` in one
run and `Authentication service` in another; the same person as
`Tomas Rivera` and `Tomás Rivera`; the same project as `Checkout` and
`Checkout project`.

**Re-ingestion without `--reset` is stable.** The content hash
short-circuits, so running the pipeline again changes nothing and takes
about a second. Only a deliberate rebuild re-rolls extraction.

## What this means for tests

A test that asserts an exact count is a latent false failure. It passes
on the build it was written against and fails on the next rebuild while
nothing is actually wrong — which trains people to ignore failures.

**Tests assert invariants and evidence correctness, never volume.**

Allowed:

```python
assert entity_count > 0
assert null_named == 0
assert chunks == distinct_chunk_indexes
assert every_relationship_has_a_fact
assert "RELATED_TO" not in impact_predicates
```

Not allowed:

```python
assert entity_count == 321          # re-rolls on every rebuild
assert len(relationships) == 186    # same
assert entity_names == {...}        # names drift
```

The one equality against a literal that *is* allowed is an HTTP status
code, which has nothing to do with extraction.

This is enforced, not just documented:
`test_test_suite_contains_no_brittle_entity_count_assertions` scans the
integration tests for `assert ... == <two-or-more-digit literal>` and
fails if one appears outside a `status_code` check.

### Tests that depend on a specific entity

Some regressions are about one named thing — the `Oncall SRE` /
`Redwood API` mis-binding, `Cascade FG`, the `Redwood Inference`
ambiguity. A rebuild may simply not produce it. Those tests
`pytest.skip` with an explicit reason rather than failing:

```python
if claim is None:
    pytest.skip(
        "this rebuild did not produce an (Oncall SRE, Redwood API) edge; "
        "extraction is non-deterministic"
    )
```

A skip here is honest: the defect is not present to test against. It is
not the same as the Day 2 problem of integration tests skipping *en
masse* because the graph was missing — that is what `--require-graph`
exists to prevent, and it still fails loudly.

## The invariants that always hold

Regardless of what extraction produces:

| Invariant | Why |
| --- | --- |
| Every `__Entity__` has a non-NULL `name` | `finalize()` deletes NULL-name stubs |
| Every `RELATES` edge has a `rel_type` | Semantic type is required to judge a claim |
| Every `RELATES` edge has a `fact` | A claim with no sentence is unauditable |
| Every `Chunk` belongs to a `Document` | Provenance must be complete |
| Every entity reaches a `Document` | Same |
| No self-loop `RELATES` edges | An entity related to itself carries nothing |
| No duplicate `(source, rel_type, target)` triples | Idempotency |
| One `Document` node per logical document id | Idempotency |
| Physical edge types ⊆ {`PART_OF`, `MENTIONED_IN`, `RELATES`, `NEXT_CHUNK`} | Schema contract |
| No ontology relation as a physical edge type | Semantic types live in `rel_type` |

These are asserted in
`tests/integration/test_known_defects.py::test_graph_invariants_hold_without_asserting_counts`
and across `test_graph_schema.py` and `test_idempotency.py`.

## Consequences for anything built on the graph

- **Do not cache entity ids across a rebuild.** `hosted__service` is
  derived from name and type; both can change.
- **Do not compare two rebuilds by counting.** Compare invariants, or
  compare evidence for specific claims.
- **Expect near-duplicate names.** Canonicalization rules R1–R5 catch
  the mechanical cases; they deliberately do not catch paraphrases.
- **A missing result is not proof of absence.** It may mean this
  rebuild did not extract it.
