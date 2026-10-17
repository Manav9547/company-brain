# Company Brain — Day 1 follow-up review

**Date:** 2026-10-15
**Scope:** Preserve the Day 1 result and prevent known schema and idempotency
regressions. No Day 2 work started.
**Outcome:** Day 1 still passes. One factual error found in the Day 1 report
and corrected. Sixteen tests added; the suite went from 20 to 36.

Everything below was verified by running it. Where something is inferred
rather than observed, it says so.

---

## 1. Files inspected and changed

### Inspected, unchanged

| File | Finding |
| --- | --- |
| `scripts/app_config.py` | Secret redaction intact; no change needed |
| `scripts/check_environment.py` | No change needed |
| `scripts/check_falkordb.py` | Creates and drops only its own probe graph |
| `.gitignore` | Correct; verified by experiment, see §5 |
| `docker-compose.yml` | No change needed |
| `.venv/.../graphrag_sdk/ingestion/extraction_strategies/graph_extraction.py` | Confirmed the collision mechanism in the **installed** package |
| `.venv/.../graphrag_sdk/api/main.py` | Confirmed the NULL-name deletion at line 3067 |

### Changed

| File | Change |
| --- | --- |
| `scripts/ingest_smoke_document.py` | Added `RESERVED_ENTITY_PROPERTIES`, `OntologyCollisionError`, and `assert_no_reserved_attributes()`, called from `build_ontology()`. Corrected a stale docstring that still described `ingest()`. |
| `tests/test_environment_config.py` | 20 → 36 tests. See §2. |
| `.env.example` | `EMBEDDING_MODEL` was still a placeholder while `LLM_MODEL` held a verified value; aligned both and added `EMBEDDING_DIMENSION=256`. |
| `reports/day1-smoke-test.md` | Factual correction to the node-properties list. See §3. |

### Added

| File | Purpose |
| --- | --- |
| `scripts/show_schema.py` | Read-only schema dump. Every statement is a read; nothing is created, modified or deleted. |

The ontology itself was **not** renamed or restructured — the Day 1 fix
(removing the `name` attribute) was already correct and is preserved as-is.

---

## 2. The ontology fix: located, explained, and now guarded

### Where the fix is

`scripts/ingest_smoke_document.py`, `build_ontology()`. The `Project`,
`Service`, `Person` and `Team` entities declare **no** attributes; `Decision`
declares only `decision_id` and `status`. No entity declares `name`.

### Why it works

Verified by reading the installed package, not the docs. In
`graph_extraction.py::_entities_to_nodes` (line 890):

```python
props = {"name": ent.name, "type": ent.type,
         "description": ent.description,
         "source_chunk_ids": ent.source_chunk_ids}
...
props.update(ent.attributes)     # line 905 — ontology attributes win
```

Ontology attributes are merged **after** the SDK's own properties, and the
ontology layer does not validate against reserved names. An `Attribute` named
`name` therefore replaces the SDK's entity name with whatever the LLM returned
for that attribute — normally nothing.

`finalize()` then runs (`api/main.py` line 3067):

```cypher
MATCH (e:__Entity__) WHERE e.name IS NULL DETACH DELETE e
```

So every entity is deleted. The failure is silent: `ingest()` still reports a
healthy `nodes_created` count, and only a graph query reveals the empty result.
Removing the `name` attribute lets the SDK's own value survive.

### What was added

A runtime guard, so the next occurrence is a startup error rather than an
empty graph:

```python
RESERVED_ENTITY_PROPERTIES = frozenset(
    {"name", "type", "description", "source_chunk_ids", "spans", "id"}
)
```

`build_ontology()` now calls `assert_no_reserved_attributes()` before
returning. This fires **before** any LLM call or graph write.

### Regression tests added (5)

| Test | Guards |
| --- | --- |
| `test_reserved_property_set_matches_installed_sdk` | The reserved list still matches what the installed SDK sets, and `props.update(ent.attributes)` still overwrites. Fails loudly if a future SDK changes this, instead of guarding the wrong names. |
| `test_project_ontology_declares_no_reserved_attribute` | The shipped ontology declares no reserved attribute |
| `test_guard_rejects_a_reserved_attribute` | The guard actually raises — it is not vacuously passing |
| `test_build_ontology_would_fail_if_name_reintroduced` | `build_ontology()` really invokes the guard |
| `test_live_entities_all_have_names` | The symptom itself: zero NULL-name entities in the live graph |

### Proof the regression test works

The tests were not merely written — the bug was reintroduced and the failure
observed. `Attribute(name="name", type="STRING")` was added back to the
`Project` entity:

```text
FAILED test_project_ontology_declares_no_reserved_attribute
FAILED test_build_ontology_would_fail_if_name_reintroduced
2 failed, 34 passed
```

And the ingestion script itself refused to run:

```text
OntologyCollisionError: Ontology attributes collide with SDK-managed entity
properties: Project.name. ... Reserved: description, id, name,
source_chunk_ids, spans, type.
EXIT=1
```

The file was then restored from backup and the suite returned to 36 passed.

---

## 3. Actual schema findings

Re-verified against the live graph on 2026-10-15, not taken from the Day 1
report. Command: `python scripts/show_schema.py` (exit 0).

### The report was accurate on the central claim

`RELATES` is the physical type; the semantic relation is in `r.rel_type`.
Confirmed.

### The report was wrong on one detail — now corrected

`Document` was listed with `size_bytes`, `loader` and `suffix`. Those are
`DocumentInfo` fields produced by the loader
(`ingestion/loaders/markdown_loader.py` line 49) and are **never written to
the node**. `MATCH (d:Document) RETURN properties(d)` returns exactly three
properties. `reports/day1-smoke-test.md` has been corrected and the change is
marked inline.

### Node labels

Structural: `Document`, `Chunk`, `__GraphRAGConfig__`.
Entity: `__Entity__` plus the ontology label (`Project`, `Service`, `Person`,
`Team`, `Decision`). Every extracted entity carries **both** `__Entity__` and
its ontology label.

### Node properties

| Label | Properties |
| --- | --- |
| `Document` | `id`, `path`, `content_hash` |
| `Chunk` | `id`, `text`, `index`, `strategy`, `max_tokens`, `overlap_sentences`, `token_count`, `sentence_count`, `char_count`, `embedding` |
| `__Entity__` | `id`, `name`, `type`, `description`, `source_chunk_ids`, `spans`, `embedding` + ontology attributes |
| `__GraphRAGConfig__` | `id`, `sdk_version`, `embedding_model`, `embedding_dimension`, `updated_at` |

`Decision` additionally carries `decision_id` and `status`, confirming
non-reserved ontology attributes persist correctly.

### Relationship types — only three exist physically

| Physical type | Properties |
| --- | --- |
| `RELATES` | `rel_type`, `fact`, `description`, `source_chunk_ids`, `src_name`, `tgt_name`, `spans`, `embedding` |
| `PART_OF` | `index` |
| `MENTIONED_IN` | *(none)* |

Semantic values observed in `rel_type`: `AFFECTS`, `DEPENDS_ON`, `OWNS`.

**There is no `:DEPENDS_ON`, `:OWNS` or `:AFFECTS` physical edge type.**
Verified directly — `MATCH ()-[r:DEPENDS_ON]->() RETURN count(r)` returns `0`.
A query written that way returns nothing and raises no error, which is exactly
why it needs a test rather than a comment.

### Provenance

```text
(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
```

`PART_OF` runs **document → chunk**, not the direction the name suggests.
Confirmed in both directions: 1 forward edge, 0 backward.

### Schema tests added (5)

| Test | Guards |
| --- | --- |
| `test_only_known_physical_edge_types_exist` | No edge type outside `{PART_OF, MENTIONED_IN, RELATES}` |
| `test_ontology_relations_are_not_edge_types` (×3, parametrized) | `DEPENDS_ON` / `OWNS` / `AFFECTS` have zero physical edges |
| `test_provenance_path_direction_holds` | `PART_OF` direction has not flipped |
| `test_scripts_do_not_query_ontology_relations_as_edge_types` | Static AST scan: no executed query matches an ontology relation as an edge type |
| `test_the_edge_type_guard_actually_detects_a_violation` | The static scan catches a real offender and correctly ignores docstrings |

The static scan parses each script with `ast` and inspects only string
literals that are **not** docstrings. An earlier plain-text version produced a
false positive on `show_schema.py`, whose docstring deliberately quotes the
wrong pattern as a warning.

---

## 4. Idempotency result

### Call shape preserved

`graph.update(source=..., document_id=DOCUMENT_ID, if_missing="ingest")` with
the stable id `smoke:DEC-SMOKE-001`. `ingest()` is **not** used — it is
additive, and a rerun appends a second chunk plus a duplicate edge set.

### Measured, not assumed

Full graph state captured before and after two further ingestions:

```text
BEFORE:  9 nodes, 12 edges, 1 document, 1 chunk, 6 entities, 5 triples
run A:   1.0s   PASS
run B:   0.9s   PASS
AFTER:   9 nodes, 12 edges, 1 document, 1 chunk, 6 entities, 5 triples

diff before.json after.json  ->  IDENTICAL
```

The comparison covered node and edge counts, document and chunk counts, the
sorted entity-name list, and the sorted set of
`source|rel_type|target` triples. No drift.

### Idempotency tests strengthened (4)

The Day 1 suite only asserted one `Document` node. That would have passed
while chunks and relationships silently doubled.

| Test | Guards |
| --- | --- |
| `test_ingest_uses_idempotent_update_not_additive_ingest` | AST check: `update()` is called with `if_missing` and `document_id`, and `ingest()` is not called at all |
| `test_no_duplicate_documents_in_live_graph` | One node per logical document id (pre-existing, retained) |
| `test_no_duplicate_chunks_for_a_document` | Chunk count equals distinct chunk-index count — catches an appended chunk set |
| `test_no_duplicate_relationships_in_live_graph` | No two `RELATES` edges share `(source, rel_type, target)` |
| `test_no_duplicate_mention_edges` | One `MENTIONED_IN` per `(entity, chunk)` pair |

The call-shape test uses AST rather than text matching, because the module
docstring legitimately mentions both method names.

No destructive database-wide cleanup was run. `--reset` was not used in this
follow-up. The only graphs touched are `CompanyBrainSmokeTest` and its paired
`__ontology` graph.

---

## 5. Secrets

| Check | Method | Result |
| --- | --- | --- |
| `.env` ignored by Git | `git check-ignore` in a throwaway repo using this project's `.gitignore` | **IGNORED** |
| `.env.example` tracked | same | **tracked** |
| `.venv/` ignored | same | **IGNORED** |
| What Git would stage | `git add -A` in that throwaway repo | only `.env.example`, `.gitignore`, `reports/.gitkeep` |
| Key not in any committable file | `grep -rl -F "$KEY"` across the tree | key appears in `.env` only |
| No stray credentials | regex scan for `AIza…` / `sk-…` patterns | none |
| `.env.example` placeholders | read in full | `GEMINI_API_KEY=REPLACE_WITH_YOUR_KEY`, empty password |

The project is still **not** a Git repository, so the ignore rules were
verified by replicating them in a temporary repo rather than asserted. No
secret was printed at any point; the key was handled only by length and by
`grep -F`. No secret was requested from the user.

---

## 6. Commands run and outcomes

```powershell
# Schema verification (read-only)
.\.venv\Scripts\python.exe scripts\show_schema.py                 # exit 0, PASS
.\.venv\Scripts\python.exe scripts\inspect_smoke_graph.py         # exit 0, 5/5 PASS

# Idempotency
.\.venv\Scripts\python.exe scripts\ingest_smoke_document.py       # 1.0s, PASS
.\.venv\Scripts\python.exe scripts\ingest_smoke_document.py       # 0.9s, PASS
# graph state diffed before/after: IDENTICAL

# Tests
.\.venv\Scripts\python.exe -m pytest -q                           # 36 passed

# Regression proof (bug reintroduced, then reverted)
.\.venv\Scripts\python.exe -m pytest -q                           # 2 failed, 34 passed
.\.venv\Scripts\python.exe scripts\ingest_smoke_document.py       # exit 1, OntologyCollisionError
# file restored from backup
.\.venv\Scripts\python.exe -m pytest -q                           # 36 passed
```

Versions unchanged: graphrag-sdk 1.4.0, FalkorDB client 1.8.0, FalkorDB server
4.22.1, Python 3.11.9.

---

## 7. Remaining risks and blockers

**No blockers.** Day 1 remains in a passing state.

Risks, in the order they are likely to cause trouble:

1. **Entity resolution is still unsolved, and it is now visibly degrading.**
   The live graph holds six entities for a document that describes four:
   `Authentication`, `Checkout`, `Checkout Service`, `DEC-SMOKE-001`,
   `Maya Chen`, `Platform team`. `Checkout` and `Checkout Service` are the
   same thing; `Authentication` is the Authentication service. These came from
   separate extraction runs and `ExactMatchResolution` will never merge them.
   This was the Day 1 report's second Day 2 priority and it should stay there.
   *Note: the new duplicate tests do not catch this — they check for identical
   duplicates, and these are near-duplicates with different names.*

2. **Live-graph tests skip silently when the graph is absent.** Eleven of the
   36 tests call `_live_graph()` and skip if FalkorDB is unreachable or the
   graph has not been ingested. On a clean checkout `pytest -q` reports all
   passed while most schema and idempotency coverage never ran. Consider a
   `--require-live-graph` flag or a CI marker before relying on this in an
   automated pipeline.

3. **`gemini-3.5-flash-lite` was chosen for availability, not quality.** The
   503 sweep that selected it reflected one afternoon's capacity. If
   extraction quality matters more than throughput, re-run the sweep.

4. **The reserved-property guard is pinned to the installed SDK.**
   `test_reserved_property_set_matches_installed_sdk` parses SDK source text,
   so an upgrade that refactors `_entities_to_nodes` will fail that test. That
   is intended — it forces a deliberate review — but it will look like a
   spurious failure after a routine `pip install -U`.

5. **No volume on the FalkorDB container.** `docker compose down` discards the
   graph. Correct for synthetic data; must change before real content.

6. **Still not a Git repository.** Nothing is version-controlled, so none of
   this work is recoverable if the directory is lost.

---

## 8. Status

Items 1–5 of the follow-up instructions are complete. No Day 2 ingestion,
frontend, or Change Impact Radar work was started.

**Awaiting approval before proceeding to Day 2.**
