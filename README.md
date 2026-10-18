# Company Brain

**An agent that answers questions about how a company works — and refuses to
answer when it cannot cite the sentence it got the answer from.**

Built on [FalkorDB](https://www.falkordb.com/) and the
[FalkorDB GraphRAG SDK](https://github.com/FalkorDB/GraphRAG-SDK).

Most document-QA systems fail quietly: ask something the corpus does not
answer and you get a fluent, plausible, unsupported paragraph. Company Brain
is built so that cannot happen. Every claim carries the verbatim sentence it
came from, every relationship is graded by how well its evidence supports it,
and an answer that cannot be traced to a source is withheld rather than
guessed.

```
$ python scripts/agent.py "What is our AWS root account password?"

I could not find anything in the indexed documents about the AWS root
account password.

[abstained] 10 evidence ids retrieved
```

Ten passages matched loosely. None answered the question. So it said so.

```
$ python scripts/agent.py "Who owns the Redwood API?"

According to "Go-Live Protocols: Cross-Org Communications & Escalation",
the Oncall SRE owns the live monitoring dashboard that tracks Redwood API
performance metrics (ev_79b8a8236dff1aa5).

[answered] citing 1 of 5 retrieved evidence ids
```

`ev_79b8a8236dff1aa5` resolves to a chunk, a document and a character range.
You can check it.

---

## Why the agent cannot hallucinate

The model routes and writes. It is never a source. Three enforcements, and
only the first is a prompt:

1. **The prompt forbids outside knowledge.** Necessary, nowhere near
   sufficient.
2. **Citation verification.** Every id in the answer is checked against the
   ids the tools actually returned. A citation no tool produced is a
   fabricated citation, and the answer is refused outright — one real
   citation does not launder an invented one.
3. **Forced abstention.** No citation means no sourced answer, however
   confident the prose. A graph failure is reported as a graph failure, never
   as "nothing found".

This is tested by feeding the loop a model that misbehaves on purpose
([tests/unit/test_agent.py](tests/unit/test_agent.py)), not by hoping.

Below the agent, the retrieval layer grades every relationship it returns:

| Label | Meaning |
| --- | --- |
| `source_backed` | Every predicate on the path verified against its own sentence |
| `inferred_hypothesis` | The path exists; at least one predicate is not supported by its sentence |
| `insufficient_evidence` | Negated, hypothetical, or endpoint binding failed |

The distinction is real, not cosmetic. `release pipeline will emit v2 indexes`
is a traversable `AFFECTS` edge whose verb is not an `AFFECTS` cue, so it is
returned as `inferred_hypothesis` with a caveat rather than stated as fact.

---

## Against the brief

Honest mapping, including where it falls short.

| Focus | State |
| --- | --- |
| Knowledge from docs, tickets and chats in one graph | **Partial.** 30 documents across Confluence (10), GitHub (10), meeting transcripts (9), email (1). **No ticket sources** — Jira and Linear are absent from the ingested subset. |
| Who owns what, and who knows what | **Covered** by the agent's `who_owns` tool over `OWNS` / `MEMBER_OF` / `INVOLVES` edges. |
| Tracing decisions back to their source | **Strongest area.** Verbatim quote → chunk → document, with stable evidence ids. |
| Keeping knowledge current as things change | **Weakest area.** Documents carry a `content_hash` and re-ingestion skips unchanged ones, but there is no staleness detection or change feed. |
| Answers with clear sources | **Strongest area.** See above. |

---

## Run the demo

Two processes. The API on `:8000`, the UI on `:5173`, which proxies `/api` to
it so no host is ever baked into client code.

```powershell
# terminal 1
python -m uvicorn api:app --app-dir scripts --port 8000

# terminal 2
cd frontend; npm install; npm run dev     # http://localhost:5173
```

Ask the three seeded examples in order. The third has no answer in the corpus,
and watching the refusal is the point of the demo.

While an answer is in flight the UI streams the agent's actual tool calls, so
the seven or eight seconds it spends checking citations are visible rather
than hidden behind a spinner.

> **If `npm run dev` fails with `EPERM: operation not permitted, rmdir
> '…/node_modules/.vite/deps'`** — OneDrive holds a lock on the dependency
> cache. `rm -rf frontend/node_modules/.vite` and start it again.

A scripted four-minute walkthrough, with every number and quote
verified against the live stack, is in
[docs/DEMO.md](docs/DEMO.md).

### The screens

| Screen | What it does | Backed by |
| --- | --- | --- |
| **Command Center** | Landing composer, live status cards | `/health` |
| **Impact Radar** | Graph workspace, tabbed inspector, path tray | `/investigations` |
| **Report** | The run you just did, as a reviewable artifact with a real Markdown copy action | the in-memory response |
| **Ask** | The agent, streaming its tool calls | `/ask/stream` |
| **Knowledge Explorer** | Search, then an interactive neighbourhood graph you can pan, zoom, drag and expand | `/entities/search`, `/investigations/impact` |
| **Observatory** | API health and graph health as separate facts | `/health` |
| **Library** | Honest empty state — history is not persisted | nothing, and it says so |

There is no Export PDF button and no history filters, because neither is
implemented. A control whose action does not exist is worse than its absence.

### Without the UI

```powershell
python scripts/agent.py "Who owns the Redwood API?"
python scripts/agent.py "What do we know about the Dedicated throughput SLO?"
python scripts/agent.py --json "Who is on the Platform team?"   # full trace
```

The impact demo runs against an isolated graph, because the capability it
shows is deliberately **not** enabled in production:

```powershell
$env:TRAVERSAL_POLICY="eval_calls_variant_c"; $env:ENABLE_EVAL_POLICIES="true"
python scripts/agent.py --graph CompanyBrainChainDemoV5 `
  "What might break if we change the release pipeline?"
```

That returns a two-hop chain — `release pipeline → origin-mapper → internal
buildkite/jenkins/job-run APIs` — with a verbatim quote for each hop. Why it
is off by default is in
[docs/calls-policy-traversal-isolation.md](docs/calls-policy-traversal-isolation.md).

---

## What it does not do

Stated plainly, because a system about evidence should be honest about its own.

- **Runtime dependency coverage is thin.** The real corpus contains **zero**
  `CALLS` edges; 85 of its 186 relationships are the weak `RELATED_TO`. The
  benchmark graph was built by an earlier extractor and carries no source
  quotes at all. The quote-first extractor exists and is tested, but
  re-ingesting the corpus with it has not been run.
- **Entity typing is unreliable.** `Redwood Inference` exists three times, as
  `Service`, `Team` and `Customer`. This is why every two-hop chain in the
  real corpus fails a technical-component type gate.
- **A permission scope reads as a dependency.** *"minimal privileges for
  origin-mapper to query job metadata APIs"* is graded as a dependency,
  because the cue "query" sits between two bound endpoints. Fixing it needs a
  modality classifier, not a config change.
- **No ticket sources, no write actions, no auth.** The agent answers; it does
  not act.
- **30 of 511,962 benchmark documents** are ingested.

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

## Verifying the environment

The original Day 1 bring-up sequence, still the fastest way to find out which
part of the stack is broken. Each script exits non-zero, so the run stops at
the real problem.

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

[docker-compose.yml](docker-compose.yml) mounts **no volume**. That was a
reasonable Day 1 choice for disposable smoke-test data and is a liability now
that the graphs hold real ingested knowledge: RDB snapshotting writes inside
the container's own writable layer, so the data survives a stop/start and dies
with `docker rm` or a Docker Desktop reset.

Until a named volume is added, git is what protects the graphs:

```powershell
python scripts/export_graphs.py --verify        # every graph -> data/graph-exports/
python scripts/import_graphs.py --self-test     # prove an export restores
python scripts/import_graphs.py --file data/graph-exports/X.json --into XRestored
```

Committed exports are **redacted**: chunk text is EnterpriseRAG-Bench corpus
content, which `.gitignore` already keeps out of the repository, and
embeddings are regenerable bulk at roughly 90% of the file. Structure,
entities, relationships and edge quotations all survive. `--full` writes an
unredacted local copy to a gitignored path.

`import_graphs.py` refuses to restore over `CompanyBrainSmokeTest` or
`CompanyBrainBenchmark`; those are the baselines the integration suite asserts
against.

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
scripts/
  agent.py                     the agent: tools, citation verification, abstention
  api.py                       FastAPI; /ask, /ask/stream, /investigations, /content/search
  investigation.py             composes content retrieval and traversal; trust contract
  retrieval.py                 named, parameterised Cypher only. No text-to-Cypher.
  evidence.py                  evidence levels and impact eligibility
  relationship_validator.py    does this sentence actually assert this relationship?
  evidence_extraction_strategy.py  quote-first extraction (prompt g2.5-quote-first-5)
  entity_resolution.py         merge rules R1-R5, evidence-based, never similarity
  traversal_policy.py          named traversal policies; production vs offline
  impact_type_gate.py          EXPERIMENTAL entity-type gate, not wired to production
  export_graphs.py             graph -> JSON, redacted for commit
  import_graphs.py             JSON -> graph, with a round-trip self-test
  merge_entities.py            applies R1-R5 to a graph, idempotent
frontend/                      Vite + React, seven screens
  src/components/
    AppShell.tsx                 sidebar, topbar, policy and health badges
    CommandCenterPage.tsx        landing composer and status cards
    ImpactRadarPage.tsx          graph workspace, tabbed inspector, path tray
    InvestigationReportPage.tsx  the live response as a reviewable artifact
    KnowledgeExplorerPage.tsx    search, then an interactive neighbourhood graph
    SystemObservatoryPage.tsx    API and graph health, kept separate
    InvestigationLibraryPage.tsx honest "history is not persisted" state
    AskPage.tsx                  the agent, with a live tool trace
    EntityGraph.tsx              pan/zoom/drag neighbourhood canvas
    ImpactGraph.tsx              impact-path canvas
    *.test.tsx                   51 vitest tests
data/
  benchmark/manifest.json      doc ids and hashes; the corpus itself is gitignored
  graph-exports/               redacted graph exports (the backup)
  fixtures/                    synthetic dependency fixture, labelled as synthetic
docs/                          one report per phase, including what failed
  specs/                       the implementation briefs each phase was built from
reports/                       frozen evaluation artifacts and gold sets
tests/
  unit/                        no database, no network, no API key
  integration/                 graph-backed; --require-graph makes absence a failure
```

---

## Tests

**959 backend, 1 skipped · 51 frontend.** The skip is a conditional fixture,
and the backend runner prints a loud banner when integration coverage was not
verified rather than reporting a clean pass.

```powershell
python -m pytest tests/unit -q                      # always meaningful
python -m pytest tests/unit tests/integration -q --require-graph
cd frontend; npm test                               # 51, no API needed
```

Notable ones, if you want to check the claims above rather than take them:

| Test | Claim it defends |
| --- | --- |
| `test_agent.py::test_a_fabricated_citation_is_refused` | The agent cannot invent a source |
| `test_agent.py::test_a_graph_failure_is_never_reported_as_nothing_found` | A connection error is not an empty corpus |
| `test_origin_mapper_resolution.py::test_citing_a_chunk_is_not_groundedness` | A hallucinated entity stays quarantined |
| `test_api_traversal_policy.py` | A client cannot change the traversal policy |
| `test_ask_endpoint.py::test_a_failure_arrives_as_an_error_event_not_a_dead_stream` | A streamed failure never hangs the client |
| `render.test.tsx::never renders the generated fact as a quotation` | Model-written text is never shown as a source quote |
| `render.test.tsx::verification is three-valued` | "Not reported" never renders as "not verified" |
| `test_second_hop_binding.py` | Weak candidates were not promoted to make a demo work |
