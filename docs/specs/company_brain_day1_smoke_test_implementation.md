# Company Brain — Day 1 Smoke-Test Implementation
**Target date:** October 14, 2026  
**Purpose:** Establish a working, verifiable foundation for Company Brain before building the full graph-ingestion and Change Impact Radar features.  
**Audience:** Claude Code acting as the implementation agent, with the project owner reviewing and validating every milestone.

---

## 0. Mission and definition of done

Implement the smallest end-to-end technical proof that demonstrates all of the following:

1. FalkorDB starts locally and is reachable.
2. The Python backend can connect to FalkorDB.
3. The FalkorDB GraphRAG SDK can be imported and its installed version is recorded.
4. A configured LLM provider can be initialized using environment variables, without secrets committed to source control.
5. One tiny sample document can be ingested through the GraphRAG SDK.
6. The resulting graph can be inspected and queried in FalkorDB.
7. The project includes reproducible setup instructions, smoke-test scripts, and a clear report of what passed and failed.

**Day 1 is successful only when the application actually writes data to FalkorDB and the smoke test proves that the graph contains queryable nodes/relationships.** Installing packages or starting a container alone is not success.

Do not implement the React UI, real enterprise connectors, full benchmark ingestion, production authentication, autonomous agents, or Change Impact Radar today. Do not prematurely build the whole application.

## 1. Operating rules for Claude Code

Before changing anything:

1. Inspect the current working directory, files, Git status, Python version, Docker availability, and any existing project configuration.
2. If a project already exists, preserve it. Do not overwrite or delete existing files without explaining why and getting approval.
3. Work in small, testable steps. After each milestone, run the relevant check and summarize the exact output/result.
4. Use Python 3.11 if available, because that is the intended project environment. A compatible Python 3.10–3.12 version is acceptable if required by the installed SDK.
5. Use PowerShell-compatible commands in documentation because the project owner is on Windows. If Claude Code is running inside WSL or another shell, label shell-specific commands clearly.
6. Never invent SDK class names, constructor signatures, configuration variables, or ingestion methods. Inspect the installed package and the official repository documentation/version that is actually installed.
7. Prefer the smallest supported SDK API that performs a real ingestion. If the SDK API differs from an example, adapt to the installed version and document the change.
8. Never silently switch to a mock graph, in-memory substitute, a different graph database, or hand-written graph writes while claiming that SDK ingestion passed.
9. If the SDK's default ingestion requires a supported LLM or embedding provider, configure one properly. If it cannot be configured, report the exact blocker rather than pretending ingestion succeeded.
10. Never print, log, commit, or include API keys in reports, shell history examples, screenshots, or test output.
11. Keep secrets in `.env`, ensure `.env` is ignored by Git, and provide `.env.example` with placeholder values only.
12. Do not use a paid API model unless the owner has configured credentials and understands possible costs. Do not assume a consumer AI subscription automatically provides API credits.
13. Do not use destructive Docker commands such as `docker system prune`, deleting volumes, or removing unrelated containers.
14. Do not claim a test passed unless it was executed and its result is available.

## 2. Architecture for Day 1

```text
PowerShell / Terminal
        |
        v
Python 3.11 virtual environment
        |
        +--> Smoke-test script
        |       |
        |       +--> GraphRAG SDK (actual installed version)
        |       |       |
        |       |       +--> configured LLM / embedder provider
        |       |
        |       +--> FalkorDB Python client / SDK backend
        |               |
        |               v
        |          FalkorDB Docker container
        |          port 6379 (graph connection)
        |          port 3000 (browser UI, if exposed by image)
        |
        v
Smoke-test report + graph inspection query
```

**Important:** The browser UI port is for the FalkorDB UI if provided by the selected image. The application graph connection uses the configured database endpoint and port. Verify the official image's actual port behavior rather than assuming.

## 3. Required repository layout

Create the following layout, adapting only when an existing repository already has an equivalent structure:

```text
company-brain/
├── .env.example
├── .gitignore
├── README.md
├── docker-compose.yml
├── requirements-day1.txt
├── scripts/
│   ├── check_environment.py
│   ├── check_falkordb.py
│   ├── ingest_smoke_document.py
│   └── inspect_smoke_graph.py
├── data/
│   └── smoke/
│       └── sample_decision.md
├── reports/
│   └── .gitkeep
└── tests/
    └── test_environment_config.py
```

If using `pyproject.toml` instead of `requirements-day1.txt`, choose one dependency-management approach and document it. Do not maintain competing dependency lists unnecessarily.

## 4. Environment prerequisites

### Expected local setup

- Windows 10/11 with PowerShell.
- Docker Desktop installed and running, preferably using the WSL2 backend.
- Python 3.11 available.
- Git available.
- A model-provider API key only if required for real SDK ingestion.

First run diagnostics; do not assume Docker is installed or running:

```powershell
python --version
py -0p
git --version
docker --version
docker info
```

If `docker --version` or `docker info` fails, stop the container portion and provide precise setup instructions. Do not try to install system software silently or make unrelated machine changes.

### Create a virtual environment

From the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If activation is blocked by PowerShell execution policy, explain the least disruptive workaround. Do not change machine-wide policy without approval. A direct invocation of `.venv\Scripts\python.exe` is an acceptable alternative.

## 5. Start FalkorDB locally

Use the official FalkorDB Docker image and verify the current official instructions before selecting a tag or ports. Prefer a pinned version for reproducibility if a suitable stable version is confirmed; if the official quick start only supports `latest`, document that choice.

A typical local Compose configuration may expose:

- `6379` for the graph database protocol.
- `3000` for the web UI, if supported by the selected image.

Example shape (verify against the current official image before finalizing):

```yaml
services:
  falkordb:
    image: falkordb/falkordb:latest
    container_name: company-brain-falkordb
    ports:
      - "6379:6379"
      - "3000:3000"
    restart: unless-stopped
```

Avoid mounting persistent volumes unless needed and verified. If you add a volume, explain how it affects data persistence and how to reset only this project's data safely.

Start and inspect:

```powershell
docker compose up -d
docker compose ps
docker logs company-brain-falkordb
```

Acceptance criteria:

- Container is running.
- Logs do not show a fatal startup error.
- The expected database port is reachable.
- The web UI is optional; do not block ingestion on UI issues.

If port `6379` is already in use, diagnose the process/container and propose an alternate host port rather than stopping unrelated services.

## 6. Python dependencies

Install the GraphRAG SDK with the optional provider integration actually needed. The planned starting point is:

```powershell
python -m pip install "graphrag-sdk[litellm]"
```

Do not blindly install every optional extra. Inspect the installed package metadata and official documentation. Add the official FalkorDB Python client only if it is needed for direct connection/inspection and compatible with the SDK's installed dependency constraints.

After installation, capture:

```powershell
python --version
python -m pip show graphrag-sdk
python -m pip freeze
```

Save a reproducible dependency file after the working configuration is confirmed. Avoid unnecessary package upgrades that could destabilize dependency resolution.

## 7. Configuration and secrets

Create `.env.example` with placeholders only. Use only the provider/model settings confirmed by the installed SDK documentation. For example, the file may contain clearly labelled placeholders for:

```dotenv
FALKORDB_HOST=localhost
FALKORDB_PORT=6379
FALKORDB_USERNAME=
FALKORDB_PASSWORD=

# Set only the provider variables required by the selected supported model.
# Example names below are placeholders until verified against the chosen provider:
LLM_PROVIDER=
LLM_MODEL=
LLM_API_KEY=
EMBEDDING_MODEL=
```

**Do not assume these generic names are automatically recognized by GraphRAG SDK or LiteLLM.** Build a small application configuration layer that reads these names and explicitly passes the correct values into the SDK/provider API.

Use `python-dotenv` if the implementation reads `.env` from Python. The SDK does not necessarily load `.env` automatically. Ensure the configuration is loaded before initializing the SDK.

Add `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, generated logs, and local report files containing sensitive data to `.gitignore`. Keep `.env.example` tracked.

### Model-provider selection

1. Check the SDK documentation for supported LLM and embedding providers and the exact model identifier format.
2. Select one provider the owner already has legitimate API access to.
3. Verify whether a separate embedding model/key is required.
4. Estimate possible cost and explain it before making repeated or large API calls.
5. If credentials are unavailable, finish the infrastructure and connection tests, clearly mark real SDK ingestion as blocked, and give the owner the exact remaining action. Do not fake a successful end-to-end smoke test.

Do not assume a Google AI/Gemini consumer subscription includes free API usage. Verify the actual API access, quota, and billing status separately.

## 8. Sample smoke document

Create `data/smoke/sample_decision.md` containing a short, clearly fictional document. Use the same text every run so results can be compared.

Suggested content:

```markdown
# Sample Architecture Decision: Checkout Authentication

Decision ID: DEC-SMOKE-001
Date: 2026-10-14
Status: Accepted
Project: Checkout
Service: Authentication

The fictional Checkout project depends on the Authentication service for user
session validation. The team decided to require the new token validation
endpoint before the checkout launch. Maya Chen owns the Checkout project.
The Platform team owns the Authentication service.

This is synthetic smoke-test content created for Company Brain development.
It is not a real company record.
```

The text is intentionally small. Do not claim the test has discovered real enterprise facts.

## 9. Implement the smoke-test scripts

### 9.1 `scripts/check_environment.py`

Responsibilities:

- Print Python version and executable path.
- Check whether required packages can be imported.
- Read configuration without printing secret values.
- Report whether required environment variables are present, using `SET` / `MISSING` only.
- Return a non-zero exit code for required missing dependencies/configuration.
- Do not make an LLM call.

### 9.2 `scripts/check_falkordb.py`

Responsibilities:

- Connect to the local FalkorDB endpoint using a supported client.
- Run a harmless health check or create/query a dedicated smoke-test graph if the protocol/client requires a query.
- Use a graph name unique to this project, such as `CompanyBrainSmokeTest`.
- Print the endpoint and pass/fail result, but never print credentials.
- Clean up only temporary smoke-test data created by this script, if cleanup is necessary.
- Do not delete unrelated graphs or containers.

Use the actual installed client API; do not guess method names.

### 9.3 `scripts/ingest_smoke_document.py`

Responsibilities:

1. Load `.env` explicitly.
2. Validate the model-provider configuration.
3. Initialize FalkorDB and the GraphRAG SDK using the installed version's real API.
4. Create a minimal schema for a document containing a project, service, team/person, and a decision where supported by the SDK's schema API.
5. Ingest `data/smoke/sample_decision.md` using the SDK's documented ingestion API.
6. Use a stable document ID if the API supports caller-supplied IDs; avoid duplicating the same document on repeated runs.
7. Print safe, concise status output and elapsed time.
8. Fail clearly if extraction, embedding, graph writing, or indexing fails.
9. Avoid dumping full prompts, document content, API responses, or secrets into logs.
10. If the SDK API does not permit stable IDs or idempotent ingestion, document the limitation and implement a safe project-specific cleanup/re-ingestion method only for the dedicated smoke-test graph.

Do not hard-code unverified class names or signatures. Inspect the installed package source, official quick-start, and type signatures first, then implement against the version actually installed.

### 9.4 `scripts/inspect_smoke_graph.py`

Responsibilities:

- Connect to the graph containing the smoke ingestion.
- Query a small number of nodes and relationships using the actual graph schema created by the SDK.
- Print node labels, relationship types, and non-sensitive identifiers or short names.
- Confirm there is at least one document/chunk or equivalent provenance object, at least one extracted entity, and at least one meaningful relationship if the SDK's actual extraction supports these.
- Do not assume exact node labels or edge names before inspecting the installed SDK schema.
- Print the Cypher query or queries used so a developer can repeat them in the FalkorDB UI.
- If SDK-created nodes differ from expectations, report the actual schema and update the smoke test to validate real output rather than falsifying the result.

## 10. SDK research and implementation protocol

Before writing ingestion code, inspect the current documentation and installed package:

- Repository: https://github.com/FalkorDB/GraphRAG-SDK
- Getting started: https://github.com/FalkorDB/GraphRAG-SDK/blob/main/docs/getting-started.md
- Graph schema: https://github.com/FalkorDB/GraphRAG-SDK/blob/main/docs/graph-schema.md
- Ingestion: https://github.com/FalkorDB/GraphRAG-SDK/blob/main/docs/ingestion.md
- Changelog: https://github.com/FalkorDB/GraphRAG-SDK/blob/main/CHANGELOG.md

Implementation sequence:

1. Inspect the installed SDK version and official matching documentation.
2. Find the smallest official example that initializes a graph and ingests a document.
3. Check the exact API signatures from installed code/type hints where possible.
4. Adapt that example to the smoke document and explicit environment configuration.
5. Run the smoke ingestion once.
6. Inspect the graph schema and persisted data.
7. Rerun the smoke ingestion and verify that it does not create uncontrolled duplicates, or document the SDK's limitation and implement a safe test-only reset.
8. Record exact commands and real outcomes in `reports/day1-smoke-test.md`.

If official documentation and the installed package disagree, trust the installed package behavior for this environment, record the version mismatch, and choose a compatible documented approach.

## 11. Tests

Use `pytest` for lightweight configuration and helper tests, if practical.

At minimum test:

- Missing required configuration is reported clearly.
- Secret values are never included in configuration output.
- A missing FalkorDB connection causes a clean, non-zero failure.
- The smoke test fails if ingestion fails.
- The inspection script fails if the expected persisted graph artifacts are absent.
- Repeated execution does not silently create unlimited duplicate smoke-test documents.

Do not write tests that only assert a mocked SDK call while reporting that graph ingestion passed. Unit tests can use mocks, but the end-to-end smoke test must contact the real local FalkorDB instance.

## 12. Day 1 runbook

From PowerShell, after setup:

```powershell
.\.venv\Scripts\Activate.ps1
docker compose up -d
docker compose ps
python scripts/check_environment.py
python scripts/check_falkordb.py
python scripts/ingest_smoke_document.py
python scripts/inspect_smoke_graph.py
python -m pytest -q
```

Adapt commands to the final dependency manager and shell, and ensure the README contains the exact working commands.

## 13. Acceptance checklist

Mark each item as `PASS`, `FAIL`, or `BLOCKED`; do not mark incomplete work as pass.

- [ ] Python environment works and Python version is recorded.
- [ ] Docker is installed and running.
- [ ] FalkorDB container starts successfully.
- [ ] FalkorDB connection smoke test passes.
- [ ] Installed GraphRAG SDK version is recorded.
- [ ] Provider/model configuration is documented and secrets are not committed.
- [ ] A real sample document is ingested through the GraphRAG SDK.
- [ ] The persisted graph contains inspectable artifacts.
- [ ] The graph can be queried after ingestion.
- [ ] Source/document provenance can be identified in the actual schema.
- [ ] Repeated run behavior is understood and safe.
- [ ] Automated tests pass.
- [ ] README contains reproducible Windows setup/run instructions.
- [ ] `reports/day1-smoke-test.md` accurately records outcomes, versions, commands, and blockers.

### Required smoke-test report

Create `reports/day1-smoke-test.md` with:

- Date and environment.
- Python, Docker, image, GraphRAG SDK, and client versions.
- Files created/changed.
- Commands actually executed.
- PASS / FAIL / BLOCKED checklist.
- Actual graph labels and relationship types observed.
- A small example query and a concise result.
- Any API/provider costs or configuration caveats.
- Known issues and exact next steps for Day 2.
- No secrets, tokens, or personally identifying credentials.

## 14. Git hygiene

If Git is initialized:

```powershell
git status --short
git diff --check
```

Review changes before committing. If the project owner has authorized commits, create a focused commit such as:

```text
chore: add Company Brain Day 1 smoke test
```

Do not commit `.env`, credentials, generated private data, or large dataset archives. Do not create a commit if the owner has asked to review changes first or if unrelated existing work is present.

## 15. Explicitly out of scope for Day 1

Do not implement:

- Full EnterpriseRAG-Bench ingestion.
- Slack, Gmail, GitHub, Jira, or live enterprise connectors.
- React frontend or graph visualization.
- General autonomous agent framework.
- Unrestricted natural-language-to-Cypher generation.
- Full tenant administration, SSO, or production security.
- Change Impact Radar.
- Redis, Kafka, Kubernetes, or unnecessary infrastructure.
- A substitute database or mocked end-to-end result.

## 16. Final response expected from Claude Code

At the end of the task, provide a concise implementation summary containing:

1. What was implemented.
2. Exact commands the owner should run.
3. Actual PASS / FAIL / BLOCKED results.
4. Installed versions.
5. Observed graph schema and a real sample query/result.
6. Files created or changed.
7. Any manual action still required from the owner.
8. The three highest-priority Day 2 tasks.

**Do not say “complete” if real SDK ingestion into local FalkorDB has not been demonstrated.** If blocked, preserve the working pieces and report the precise blocker and shortest path to resolution.

---

## Owner's final validation

Before moving to Day 2, I should personally verify:

- [ ] The FalkorDB container is running.
- [ ] The smoke ingestion script exits successfully.
- [ ] The resulting graph is visible through a real query.
- [ ] The document/chunk/entity provenance is understandable.
- [ ] The report does not claim anything that was not actually tested.

**Day 1 outcome:** a small but real, repeatable integration between Python, FalkorDB, and the FalkorDB GraphRAG SDK—not a scaffold that only looks complete.
