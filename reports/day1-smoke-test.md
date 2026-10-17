# Company Brain — Day 1 smoke test report

**Date:** 2026-10-15
**Outcome:** PASS — a real document was ingested through the GraphRAG SDK into
local FalkorDB, and the resulting graph is queryable and traceable.

---

## 1. Environment

| Component | Version |
| --- | --- |
| OS | Windows 11 Home Single Language 23H2 (10.0.22631) |
| Python | 3.11.9 (`.venv` at repo root) |
| Git | 2.53.0.windows.2 |
| Docker | 29.6.2, Docker Desktop, WSL2 backend |
| Docker Compose | v5.3.1 |
| FalkorDB image | `falkordb/falkordb:latest` |
| FalkorDB image digest | `sha256:b0bdcac2cbaff989e77cb0610439b7a9289e86de033ccbbd4368b66fb680ae7a` |
| FalkorDB server | 4.22.1 (on Redis 8.10.2) |
| MSVC build tools | v143, toolset 14.44.35207 |
| Windows SDK | 10.0.22621.0 |

### Python packages

| Package | Version |
| --- | --- |
| graphrag-sdk | 1.4.0 |
| falkordb (client) | 1.8.0 |
| litellm | 1.105.1 |
| hnswlib | 0.8.0 (compiled from source) |
| gliner | 0.2.29 |
| protobuf | 7.36.2 |
| python-dotenv | 1.2.4 |
| pytest | 9.1.1 |
| torch | 2.14.1 |

84 packages total in the virtual environment.

### Model provider

| Setting | Value |
| --- | --- |
| Provider | Google AI Studio (Gemini) via LiteLLM |
| LLM | `gemini/gemini-3.5-flash-lite` |
| Embeddings | `gemini/gemini-embedding-001` |
| Embedding dimension | 256 (requested explicitly; verified at runtime) |

Model IDs were confirmed against the live `models.list` endpoint for the
configured key, not assumed. The key is in `.env`, which is git-ignored. No
secret appears in any script output, this report, or any committed file.

---

## 2. Acceptance checklist

| # | Item | Result |
| --- | --- | --- |
| 1 | Python environment works and version recorded | **PASS** — 3.11.9 |
| 2 | Docker installed and running | **PASS** — daemon was stopped; started during this session |
| 3 | FalkorDB container starts successfully | **PASS** — FalkorDB 4.22.1, no fatal log lines |
| 4 | FalkorDB connection smoke test passes | **PASS** — PING, write, read, cleanup |
| 5 | Installed GraphRAG SDK version recorded | **PASS** — 1.4.0 |
| 6 | Provider/model configuration documented, secrets uncommitted | **PASS** |
| 7 | Real sample document ingested through the SDK | **PASS** |
| 8 | Persisted graph contains inspectable artifacts | **PASS** — 8–9 nodes, 10–12 edges (varies, see §6) |
| 9 | Graph can be queried after ingestion | **PASS** — 9 Cypher queries, all returned |
| 10 | Source/document provenance identifiable | **PASS** — all 5 entities trace to the document |
| 11 | Repeated run behavior understood and safe | **PASS** — idempotent; see §5 |
| 12 | Automated tests pass | **PASS** — 20 passed, 0 skipped |
| 13 | README has reproducible Windows instructions | **PASS** |
| 14 | This report records real outcomes | **PASS** |

**Day 1 definition of done is met:** the application writes to FalkorDB and the
smoke test proves the graph contains queryable nodes and relationships.

---

## 3. Commands actually executed

```powershell
# Diagnostics
python --version                      # 3.11.9
git --version                         # 2.53.0.windows.2
docker --version                      # 29.6.2
docker info                           # FAILED initially - daemon not running

# Docker Desktop was started from
# C:\Users\jinda\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe

# MSVC toolchain (required - see §4)
winget install --id Microsoft.VisualStudio.2022.BuildTools --override `
  "--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools `
   --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
   --add Microsoft.VisualStudio.Component.Windows11SDK.22621"

# Database
docker compose up -d
docker compose ps
docker logs company-brain-falkordb

# Python environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install "graphrag-sdk[litellm]"
.\.venv\Scripts\python.exe -m pip install falkordb python-dotenv pytest protobuf

# Smoke test
.\.venv\Scripts\python.exe scripts\check_environment.py        # exit 0
.\.venv\Scripts\python.exe scripts\check_falkordb.py           # exit 0
.\.venv\Scripts\python.exe scripts\ingest_smoke_document.py --reset   # exit 0
.\.venv\Scripts\python.exe scripts\inspect_smoke_graph.py      # exit 0
.\.venv\Scripts\python.exe -m pytest -q                        # 20 passed
```

---

## 4. Problems encountered, and what fixed them

### 4.1 Docker daemon was not running — fixed

`docker --version` succeeded but `docker info` failed. Docker Desktop was
installed under `%LOCALAPPDATA%\Programs\DockerDesktop`, not the default
`Program Files` location. Starting it resolved this.

### 4.2 graphrag-sdk could not install — no hnswlib wheel — fixed

`pip install "graphrag-sdk[litellm]"` failed:

```
error: Microsoft Visual C++ 14.0 or greater is required.
ERROR: Failed building wheel for hnswlib
```

`hnswlib>=0.8` is a **core** dependency of every graphrag-sdk 1.x release
(1.0.0 through 1.4.0 all require it), and it ships **source-only** — PyPI has
no wheel for any platform or Python version. The machine had Visual Studio
Community 2022 but **without** the C++ workload, so there was no compiler.

Fixed by installing MSVC v143 build tools and the Windows 11 SDK (approved by
the owner before installing). The hnswlib compile then succeeded.

**This is a real prerequisite, not a one-off.** Any new machine needs it.

### 4.3 Configured LLM model was retired — fixed

`gemini-2.5-flash` returned:

```
404 - This model models/gemini-2.5-flash is no longer available to new users.
```

### 4.4 Replacement models were rate-limited — fixed

Google recommended `gemini-3.8-flash`, which returned 503 "high demand". A
reliability sweep with an extraction-sized prompt, 3 calls each:

| Model | Result |
| --- | --- |
| `gemini-3.5-flash` | 1/3 — 503 |
| `gemini-3.6-flash` | 1/3 — 503 |
| `gemini-flash-latest` | 0/3 — 503 |
| `gemini-3.1-flash-lite` | 2/3 — 503 |
| **`gemini-3.5-flash-lite`** | **3/3 OK** |
| `gemini-2.5-flash-lite` | 0/3 — 404 |

Settled on `gemini-3.5-flash-lite`.

This failure mode is dangerous because it is quiet: the SDK still writes a
`Document` and a `Chunk`, so a naive check sees nodes in the graph and reports
success. The first version of `ingest_smoke_document.py` did exactly that. The
acceptance check was tightened to require `MENTIONED_IN` and `RELATES` edges.

### 4.5 GLiNER NER step failed — missing protobuf — fixed

```
Step 1 NER failed for chunk 0: Error parsing line b'\x0e' in ...spm.model
SentencePieceExtractor requires the protobuf library but it was not found
```

The SDK's GLiNER extractor loads a `deberta-v3-base` tokenizer that needs
`protobuf`, which is not in graphrag-sdk's dependency list. Installing
`protobuf==7.36.2` fixed it. It is now pinned in `requirements-day1.txt`.

### 4.6 All entities silently deleted — ontology attribute collision — fixed

The most subtle failure. Ingestion reported `nodes_created 5` and
`relationships_created 10`, yet the finished graph held only a `Document`, a
`Chunk`, and a config node. A diagnostic that counted entities before and
after `finalize()` showed:

```
AFTER INGEST  : __Entity__ total=5  with-name=0
AFTER FINALIZE: __Entity__ total=0  with-name=0
```

**Cause — ours, not the SDK's.** Our ontology declared an attribute named
`name` on every entity type. From `graph_extraction.py`:

> The ontology layer does NOT validate against SDK-reserved keys (name, type,
> description, source_chunk_ids, spans, id) — declaring an Attribute with one
> of those names will shadow the system value.

The declared `name` attribute overwrote the SDK's own entity name with NULL.
`finalize()` step 1 then deleted every NULL-name entity as a stub.

Fixed by removing the `name` attribute from the ontology. The reserved-key
rule is documented in both the script and the README.

### 4.7 Inspection query used the wrong edge direction — fixed

`PART_OF` runs `(Document)->(Chunk)`, not the chunk-to-document direction the
name implies. Confirmed against the live graph and the SDK's
`_REL_LABEL_HINTS`. Queries corrected.

### 4.8 Benign noise, not fixed

- `ResponseError: Attribute 'embedding' is already indexed` — the SDK
  re-issues index creation on every run; harmless.
- `DeprecationWarning: temperature, top_p, top_k ... planned for removal` —
  from LiteLLM for Gemini 3+.
- `Warning: You are sending unauthenticated requests to the HF Hub` — the
  GLiNER model download is unauthenticated. Set `HF_TOKEN` if rate-limited.

---

## 5. Repeated-run behaviour

`ingest()` is **additive**. A second `ingest()` call on the same file produced:

| Metric | After run 1 | After a second `ingest()` |
| --- | --- | --- |
| Document nodes | 1 | 1 (stable id works) |
| Chunk nodes | 1 | **2** |
| `MENTIONED_IN` edges | 5 | **10** |
| `RELATES` edges | 5 | **8** |
| Total nodes | 8 | **10** |

It also produced a near-duplicate entity — `Authentication` alongside
`Authentication service` — from ordinary LLM naming variance.

**Resolved** by switching to `update(source=..., document_id=..., if_missing="ingest")`.
`update()` replaces the document's chunks, re-extracts, and deletes entities
orphaned by the change; `if_missing="ingest"` keeps the first run a plain
ingestion, so one code path is correct on every run.

Measured across three consecutive runs:

| Run | Nodes | Edges | Nodes created | Elapsed |
| --- | --- | --- | --- | --- |
| 1 (`--reset`) | 8 | 10 | 5 | 32.6s |
| 2 | 8 | 10 | 0 | **1.0s** |
| 3 | 8 | 10 | 0 | **1.0s** |

The graph is byte-identical across runs 2 and 3. A later `--reset` run
rebuilt it at 9 nodes / 12 edges — rebuilding re-runs extraction, which is
non-deterministic; re-running *without* `--reset` never changes anything.

Runs 2 and 3 short-circuit on the stored SHA-256 `content_hash`: no LLM call,
no cost, graph unchanged. `--reset` is available to force a clean rebuild and
drops only this project's graph and its paired `__ontology` graph.

---

## 6. Observed graph schema

Discovered from the live graph, not assumed.

**Node labels:** `Document`, `Chunk`, `__Entity__`, `__GraphRAGConfig__`, plus
the ontology labels `Project`, `Service`, `Person`, `Team`, `Decision`.

**Relationship types:** `PART_OF`, `MENTIONED_IN`, `RELATES`.

```text
(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
(:__Entity__)-[:RELATES]->(:__Entity__)
```

Every extracted entity carries `__Entity__` **plus** its ontology label.
Every extracted edge is physically a `RELATES` edge; the ontology relation the
LLM chose is stored in the `rel_type` property.

Counts from a representative clean run:

| Label | Count | | Edge type | Count |
| --- | --- | --- | --- | --- |
| `__Entity__` | 5 | | `RELATES` | 5 |
| `Document` | 1 | | `MENTIONED_IN` | 5 |
| `Chunk` | 1 | | `PART_OF` | 1 |
| `__GraphRAGConfig__` | 1 | | | |
| `Project` / `Service` / `Person` / `Team` / `Decision` | 1 each | | | |

**These counts are not fixed.** Extraction is non-deterministic, and clean
runs during this session produced between 5 and 6 entities (8–9 nodes, 10–12
edges) from the same unchanged document. The acceptance checks therefore
assert that entities, relationships and provenance *exist*, never that a
particular number of them does. Anything built on top of this should do the
same.

**Node properties**

> **Corrected 2026-10-15 during the follow-up review.** This list originally
> included `size_bytes`, `loader` and `suffix` on `Document`. Those are
> `DocumentInfo` fields produced by the loader and are **not persisted** to
> the node. Verified with `MATCH (d:Document) RETURN properties(d)`.

- `Document`: `id`, `path`, `content_hash`
- `Chunk`: `id`, `text`, `index`, `strategy`, `max_tokens`, `overlap_sentences`,
  `token_count`, `sentence_count`, `char_count`, `embedding`
- `__Entity__`: `id`, `name`, `type`, `description`, `source_chunk_ids`,
  `spans`, `embedding`, plus any ontology attributes extracted
- `__GraphRAGConfig__`: `id`, `sdk_version`, `embedding_model`,
  `embedding_dimension`, `updated_at`

**Relationship properties**

- `RELATES`: `rel_type`, `fact`, `description`, `source_chunk_ids`,
  `src_name`, `tgt_name`, `spans`, `embedding`
- `PART_OF`: `index`
- `MENTIONED_IN`: none

See [day1-follow-up.md](day1-follow-up.md) for the full re-verification.

---

## 7. Example query and real result

```cypher
MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__)
RETURN a.name AS source, r.rel_type AS rel_type, b.name AS target
ORDER BY rel_type
```

```text
['DEC-SMOKE-001',    'AFFECTS',    'Checkout project']
['Checkout project', 'DEPENDS_ON', 'Authentication service']
['Maya Chen',        'OWNS',       'Checkout project']
['Platform team',    'OWNS',       'Authentication service']
```

Every relationship in the source document was recovered with the correct
ontology relation. Declared attributes landed too:

```cypher
MATCH (d:Decision) RETURN d.name, d.decision_id, d.status
```

```text
['DEC-SMOKE-001', 'DEC-SMOKE-001', 'Accepted']
```

Provenance holds for all five entities:

```cypher
MATCH (d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(e:__Entity__)
RETURN e.name AS entity, d.id AS document
```

```text
['Checkout project',       'smoke:DEC-SMOKE-001']
['Authentication service', 'smoke:DEC-SMOKE-001']
['Maya Chen',              'smoke:DEC-SMOKE-001']
['Platform team',          'smoke:DEC-SMOKE-001']
['DEC-SMOKE-001',          'smoke:DEC-SMOKE-001']
```

Entity naming varies between extraction runs — `Checkout` on one run,
`Checkout project` on another. Expected with a non-deterministic extractor;
worth knowing before building anything that joins on entity names.

---

## 8. Cost

Real, billable Gemini calls. Per full ingestion of the 11-line sample:
roughly 2–4 `gemini-3.5-flash-lite` completions plus ~6 `gemini-embedding-001`
calls (1 chunk, 5 entities). Fractions of a cent per run, and re-runs with
unchanged content cost nothing because of the content-hash short-circuit.

Total spend across this session — including the failed attempts and the
six-model reliability sweep — is still well under one cent, but it is not
zero. A Gemini consumer subscription does not include API credits.

---

## 9. Files created

```text
.gitignore                        .env and secrets excluded
.env.example                      placeholders only
.env                              UPDATED - verified model ids (not committed)
docker-compose.yml                FalkorDB, ports 6379 + 3000, no volume
requirements-day1.txt             pinned, single dependency source
README.md                         Windows setup and run instructions
scripts/app_config.py             .env loading, validation, secret redaction
scripts/check_environment.py      check 1/4
scripts/check_falkordb.py         check 2/4
scripts/ingest_smoke_document.py  check 3/4
scripts/inspect_smoke_graph.py    check 4/4
data/smoke/sample_decision.md     fixed synthetic document
tests/test_environment_config.py  20 tests
reports/day1-smoke-test.md        this file
```

`.env` already existed and was preserved — only the two placeholder model IDs
were replaced with verified values. The specification document
`company_brain_day1_smoke_test_implementation.md` was not modified.

---

## 10. Manual actions still required

1. **Review and initialise Git.** The project is not a Git repository. No
   `git init` and no commit were made, pending your review. `.gitignore` is
   ready and excludes `.env`. When you are ready:
   ```powershell
   git init
   git add .
   git status          # confirm .env is NOT listed
   git commit -m "chore: add Company Brain Day 1 smoke test"
   ```
2. **Confirm the model choice.** `gemini-3.5-flash-lite` was picked for
   availability, not quality. A stronger model will extract better once the
   503s subside.
3. **Decide on persistence.** `docker-compose.yml` mounts no volume, so
   `docker compose down` discards the graph. Fine for synthetic Day 1 data;
   add a named volume before storing anything real.

---

## 11. Three highest-priority Day 2 tasks

1. **Make extraction resilient to provider failures.** The 503s showed that a
   failed LLM call yields a structurally valid but empty graph. Ingestion
   should surface extraction failures as a non-zero exit with a count of
   failed chunks, rather than relying on a downstream edge-count assertion.

2. **Decide the entity-resolution strategy before ingesting a second
   document.** `ExactMatchResolution` merges only identical names, and
   extraction already produced `Checkout` / `Checkout project` and
   `Authentication` / `Authentication service` across runs. With more
   documents this fragments the graph. Evaluate `SemanticResolution` or
   `LLMVerifiedResolution`, which the SDK provides.

3. **Ingest three to five real documents of different shapes** (an ADR, a
   runbook, a Slack-style thread) and check whether the five-entity ontology
   holds. Do this before any connector work — the ontology is the thing
   Change Impact Radar will depend on, and it is cheapest to change now.

---

## 12. Owner validation checklist

```powershell
docker compose ps                                        # container is up
.\.venv\Scripts\python.exe scripts\inspect_smoke_graph.py   # exit 0, all PASS
.\.venv\Scripts\python.exe -m pytest -q                     # 20 passed
```

Then open <http://localhost:3000>, select `CompanyBrainSmokeTest`, and run:

```cypher
MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__)
RETURN a.name, r.rel_type, b.name
```

No secrets, tokens, or credentials appear anywhere in this report.
