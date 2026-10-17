# Company Brain

A knowledge graph over company documents, built on [FalkorDB](https://www.falkordb.com/)
and the [FalkorDB GraphRAG SDK](https://github.com/FalkorDB/GraphRAG-SDK).

This repository currently contains the **Day 1 smoke test**: the smallest
end-to-end proof that Python, the GraphRAG SDK, a configured LLM provider,
and a local FalkorDB container work together, and that the data written is
queryable afterwards.

Day 1 scope and results are recorded in [reports/day1-smoke-test.md](reports/day1-smoke-test.md).

---

## Prerequisites

| Requirement | Verified version on the dev machine |
| --- | --- |
| Windows 10/11 with PowerShell | Windows 11 Home 23H2 |
| Python 3.11 | 3.11.9 |
| Docker Desktop (WSL2 backend) | 29.6.2 |
| Git | 2.53.0 |
| **MSVC v143 build tools + Windows SDK** | 14.44.35207 / 10.0.22621.0 |
| A Google AI Studio API key | — |

### Why a C++ compiler is required

`graphrag-sdk` depends on `hnswlib`, which publishes **source distributions
only** — there is no prebuilt wheel for any platform. Installing the SDK on
Windows therefore compiles C++ and fails without MSVC. Install it once with:

```powershell
winget install --id Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.22621"
```

Visual Studio Community alone is not enough — it ships without the C++
workload unless that workload was selected.

---

## Setup

```powershell
# 1. Virtual environment
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip

# 2. Dependencies
python -m pip install -r requirements-day1.txt

# 3. Configuration
Copy-Item .env.example .env
# then edit .env and set GEMINI_API_KEY
```

If PowerShell blocks `Activate.ps1` with an execution-policy error, the least
disruptive options, in order of preference:

1. Skip activation entirely and call the interpreter directly —
   `.\.venv\Scripts\python.exe scripts\check_environment.py`. Nothing on the
   machine changes.
2. Allow signed and local scripts **for the current user only**:
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Do not change the machine-wide policy.

### Model configuration

`.env` holds the provider settings. The GraphRAG SDK does **not** read `.env`
and does not recognise these variable names — [scripts/app_config.py](scripts/app_config.py)
reads them and passes explicit values into the SDK.

| Variable | Verified value |
| --- | --- |
| `LLM_MODEL` | `gemini/gemini-3.5-flash-lite` |
| `EMBEDDING_MODEL` | `gemini/gemini-embedding-001` |
| `EMBEDDING_DIMENSION` | `256` |

The `gemini/` prefix is LiteLLM's provider route, not part of the model name
at Google. Both IDs were confirmed against the live `models.list` endpoint
for the configured key.

**Model choice is not arbitrary.** Two failures ruled out the obvious picks:

- `gemini-2.5-flash` returns **404** — Google has retired it for new accounts.
- `gemini-3.5-flash`, `gemini-3.6-flash` and `gemini-flash-latest` returned
  **503 "high demand"** on 2 of 3 extraction-sized prompts, which silently
  produces a graph with a document and no entities.

`gemini-3.5-flash-lite` answered 3 of 3. If extraction starts failing, re-run
the sweep before assuming the code broke.

`EMBEDDING_DIMENSION` must match what the embedder actually returns, because
the FalkorDB vector index is created with a fixed dimension. The ingest
script probes the embedder and refuses to write if the two disagree.

**Costs:** ingestion makes real, billable Gemini calls — a handful of
completion calls for extraction plus embedding calls for each chunk and
entity. The sample document is eleven lines, so a run is fractions of a cent,
but it is not free. A Gemini consumer subscription does not include API
credits; API access and billing are separate.

---

## Running the Day 1 smoke test

```powershell
.\.venv\Scripts\Activate.ps1

docker compose up -d
docker compose ps

python scripts\check_environment.py
python scripts\check_falkordb.py
python scripts\ingest_smoke_document.py
python scripts\inspect_smoke_graph.py

python -m pytest -q
```

Each script exits non-zero on failure, so the sequence stops where the real
problem is.

### Running the tests

Tests are split by what they need:

```powershell
# Unit tests: no database, no network, no API key. Always meaningful.
python -m pytest tests\unit -q

# Integration tests: FAIL (not skip) if the graph is missing.
python -m pytest tests\integration --require-graph

# Everything. Integration tests skip if the graph is absent, and a banner
# says so loudly rather than reporting a clean pass.
python -m pytest -q
```

Without `--require-graph`, a missing graph makes integration tests skip. The
run then prints `INTEGRATION COVERAGE NOT VERIFIED` and names the reason, so
an all-green summary never hides unrun schema and idempotency checks. Use
`--require-graph` in CI and before trusting a result.

| Script | Proves |
| --- | --- |
| [check_environment.py](scripts/check_environment.py) | Interpreter, packages, and configuration are present. Reports secrets as SET/MISSING only. No network calls. |
| [check_falkordb.py](scripts/check_falkordb.py) | FalkorDB accepts a connection, a write, and a read. Creates and drops its own probe graph. |
| [ingest_smoke_document.py](scripts/ingest_smoke_document.py) | The SDK ingests [data/smoke/sample_decision.md](data/smoke/sample_decision.md) and writes to FalkorDB. |
| [inspect_smoke_graph.py](scripts/inspect_smoke_graph.py) | The persisted graph is queryable and entities trace back to their source document. |

### Re-running ingestion

Re-running is safe and cheap. The script calls `update(..., if_missing="ingest")`
rather than `ingest()`, under a stable document id (`smoke:DEC-SMOKE-001`):

| Run | Result |
| --- | --- |
| First | Full ingestion — 8 nodes, 10 edges, ~30s |
| Second and later | Content hash unchanged, no extraction, **~1s**, graph identical |

This matters because plain `ingest()` is **additive**: calling it twice on the
same file adds a second `Chunk` and a duplicate set of `RELATES` and
`MENTIONED_IN` edges. `update()` replaces the document's chunks, re-extracts,
and deletes entities left orphaned by the change.

`test_no_duplicate_documents_in_live_graph` asserts this against the live graph.

To start from an empty graph:

```powershell
python scripts\ingest_smoke_document.py --reset
```

`--reset` calls the SDK's `delete_all()`, which drops **only** the configured
graph and its paired `__ontology` graph. It does not touch other graphs or
the container.

### The schema the SDK actually produces

Inspect prints this, but the shape is worth knowing before writing queries:

```text
(Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)
(:__Entity__)-[:RELATES]->(:__Entity__)
```

Two things are easy to get wrong:

- **`PART_OF` runs document-to-chunk**, not chunk-to-document, despite how
  the name reads.
- **Every extracted edge is physically a `RELATES` edge.** The ontology
  relation the LLM chose (`DEPENDS_ON`, `OWNS`, `AFFECTS`) is stored in the
  `rel_type` *property*. Filter on `r.rel_type`, not on the edge type.

**Never declare an ontology attribute named `name`.** `name`, `type`,
`description`, `source_chunk_ids`, `spans` and `id` are set by the SDK, and a
same-named ontology attribute overwrites the system value. The result is
entities with a NULL name, which `finalize()` then deletes as stubs — ingestion
reports success and the graph ends up with a document and nothing else.

### Browsing the graph

FalkorDB's web UI is at <http://localhost:3000>. Select the
`CompanyBrainSmokeTest` graph. The inspection script prints every Cypher
query it runs so they can be pasted in directly.

---

## Data and persistence

[docker-compose.yml](docker-compose.yml) mounts **no volume**. Day 1 data is
disposable synthetic smoke-test content, and leaving it in the container
keeps resets simple:

```powershell
docker compose down     # container and its data are gone
docker compose up -d    # fresh instance
```

Add a named volume before putting anything worth keeping in the graph.

---

## Secrets

`.env` is git-ignored and `.env.example` holds placeholders only. No script
prints a secret: [scripts/app_config.py](scripts/app_config.py) keeps the key
in a field excluded from `repr()` and renders it as `SET` or `MISSING`.
`test_redacted_output_contains_no_secret_values` and
`test_check_environment_output_has_no_secret` enforce this.

---

## Repository layout

```text
.env.example              placeholder configuration
docker-compose.yml        local FalkorDB
requirements-day1.txt     pinned dependency list
scripts/
  app_config.py           reads .env, validates, hands values to the SDK
  check_environment.py    check 1/4
  check_falkordb.py       check 2/4
  ingest_smoke_document.py  check 3/4
  inspect_smoke_graph.py  check 4/4
data/smoke/
  sample_decision.md      fixed synthetic document
reports/
  day1-smoke-test.md      what actually passed, failed, or was blocked
tests/
  test_environment_config.py
```

---

## Not implemented yet

React UI, enterprise connectors (Slack, Gmail, GitHub, Jira), full benchmark
ingestion, autonomous agents, unrestricted text-to-Cypher, production auth,
and Change Impact Radar are all out of scope until the Day 1 foundation is
signed off.
