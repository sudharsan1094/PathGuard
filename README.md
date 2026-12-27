# PathGuard

PathGuard turns a bug report into a candidate source patch and checks it in an isolated Docker
copy. It requires the original reproduction to fail, the patched reproduction to pass, and the
regression suite to pass before it reports a repair as verified. It never applies a candidate to
the original repository.

## Repair workbench

The React workbench connects to the local FastAPI service. Import a ZIP or a public GitHub
repository, inspect the snapshot, describe the bug, review the suggested test plan, and run a
test or verify a supplied unified diff. The job view shows the patch, test evidence, logs and
verification checks. Completed jobs expose downloadable patch, report and manifest artifacts.
The independent bundled demo is also available without a backend.

See the [architecture diagrams](docs/architecture.md), [frontend guide](frontend/README.md),
[API contract](docs/openapi.json) and [verification record](BACKEND_COMPLETION_REPORT.md).

### Start on Windows

Prerequisites are Python 3.12 (3.11 also supported), Git, Node.js 22.12 or newer, npm and Docker
Desktop set to Linux containers. From the checkout root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[api,rag,testgen,groq,dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker build -f sandbox/Dockerfile.runner -t pathguard-runner .
python -m pip check
```

Replace the example operator token in the ignored `.env` with a private random value of at
least 24 characters. Offline verification needs no model API key or embedding download.
Start the backend with remote repair disabled:

```powershell
$env:PATHGUARD_API_ALLOW_REMOTE_REPAIR = 'false'
pathguard-api
```

In a second PowerShell window from the checkout root:

```powershell
cd frontend
npm ci
$line = Get-Content ..\.env | Where-Object { $_ -match '^PATHGUARD_API_TOKEN=' } | Select-Object -First 1
if (-not $line) { throw 'PATHGUARD_API_TOKEN is absent' }
$env:PATHGUARD_API_TOKEN = $line.Substring($line.IndexOf('=') + 1).Trim().Trim('"').Trim("'")
$env:PATHGUARD_FRONTEND_MODE = 'api'
npm run dev -- --host 127.0.0.1 --port 5173
```

Open [the workbench](http://127.0.0.1:5173/repositories). In a fresh terminal, run
`npm run dev -- --host 127.0.0.1 --port 5174` from `frontend/` without the API-mode setting
to open the [demo](http://127.0.0.1:5174). The token stays in the local proxy process.

### Reproduce the TaskFlow verification

The checked-in synthetic fixture contains the intentional application bug, six regression tests,
a separate failing reproduction, and a reviewed candidate diff. Create a disposable ZIP containing
the application and original regression suite. Supply the reproduction separately so its expected
baseline failure does not enter the clean regression baseline.

```powershell
python -c "from pathlib import Path; from zipfile import ZipFile; r=Path('frontend/src/lib/pathguard/fixtures/taskflow'); z=ZipFile('TaskFlow.zip','w'); [z.write(p,p.relative_to(r)) for p in r.rglob('*.py') if p.name!='test_reproduction.py']; z.close()"
```

1. Upload `TaskFlow.zip` under Repositories and expand Repository analysis.
2. Describe the status-only update bug and expected title preservation. Click Plan reproduction.
3. Review the plan. For this scenario, supply the contents of
   [test_reproduction.py](frontend/src/lib/pathguard/fixtures/taskflow/tests/test_reproduction.py)
   in the reproduction source field.
4. Paste the [reviewed diff](frontend/src/lib/pathguard/fixtures/taskflow/status-update-title.patch)
   and click Verify supplied patch. Polling finishes when the job reaches a terminal state.
5. Check the failed baseline, passing patched reproduction and passing regression suite, then
   download the three evidence artifacts.

The expected result is two baseline failures, one passing patched reproduction, six passing original
regressions and seven passing tests in the patched suite. Live model-generated repair remains
unverified.

![Synthetic TaskFlow import and planning](docs/screenshots/taskflow-planning.png)
![Verified supplied TaskFlow patch and independent checks](docs/screenshots/taskflow-verified.png)
![TaskFlow verification at a 390px mobile viewport](docs/screenshots/taskflow-mobile.png)

### Frontend checks and troubleshooting

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

- Backend offline: check `pathguard-api` and the matching token in the frontend server environment.
- Docker unavailable: start Docker Desktop, wait for `docker info` and build the runner image.
- Planning needs input: specify the expected behavior or paste a focused pytest reproduction.
- Missing test dependencies: build a runner with the required pinned dependencies.
- A rejected or failed patch is evidence of unsuccessful verification. Inspect the job logs and report.
- Live repair unavailable: offline test and verification jobs remain supported. The optional Groq
  account and administrative gates must be satisfied before provider calls.

API mode is for a trusted local operator. A remotely hosted frontend needs an authenticated
server-side gateway. Browser-local history tracks imported snapshots and jobs, and an existing job
can be opened by ID.

## Features

- FastAPI and MCP interfaces for repository import, analysis, test planning, verification and repair.
- Local code indexing with Tree-sitter, CodeRankEmbed, persistent ChromaDB, BM25 and Reciprocal Rank
  Fusion retrieval.
- Bounded automatic reproduction planning with existing pytest tests, Hypothesis and Schemathesis.
- Unified-diff generation, strict parsing, patch policy enforcement and independent Docker testing.
- SQLite-backed jobs, persistent snapshots, cancellation and evidence artifacts.
- Direct Groq integration with no provider fallback. External repair remains opt-in and account
  confirmation gates default to disabled.

## Architecture and stack

`api/` owns authenticated HTTP routes and job orchestration. `rag/` ingests source, builds repository
indexes and assembles compact evidence. `agent/` calls the selected model and parses a candidate.
`core/` validates paths and patches, then `sandbox/` runs reproduction and regression tests in a
network-disabled Docker container. `mcp_servers/` exposes repository, sandbox and repair tools.

The backend uses Python, FastAPI, Pydantic, SQLite, ChromaDB, Tree-sitter, Sentence Transformers,
LiteLLM, Hypothesis, Schemathesis, pytest and Docker.

## Requirements and installation

- Python 3.11 or 3.12, Git and Docker Desktop.
- A local embedding model download for semantic RAG (BM25-only mode is available by explicit setting).
- A Groq account and API key for provider inference. Live inference is blocked until its Free tier
  and data controls are verified; no key is needed for offline tests.

From the project root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[api,rag,rag-model,testgen,groq,mini-agent,dev]"
Copy-Item .env.example .env
```

Set a private `PATHGUARD_API_TOKEN` and `GROQ_API_KEY` in `.env`. Keep both Groq account-confirmation
flags false until the account is verified. Build the runner and check local dependencies:

```powershell
docker build -f sandbox/Dockerfile.runner -t pathguard-runner .
python -m pip check
pathguard doctor
```

The sandbox image contains pytest and pytest-timeout. If a target repository needs extra test
dependencies, build a local runner image with `--build-arg EXTRA_REQS="package==version"` and set
`PATHGUARD_DOCKER_IMAGE` to its tag.

## Local code indexing and retrieval (RAG Phases 2 and 3)

The optional indexing package reads source files only from repositories allowed by
`PATHGUARD_TARGET_REPOS`. It uses Tree-sitter grammars for Python, JavaScript, TypeScript/TSX, Go,
Rust, Java, C and C++. It skips unsupported and generated files, common secret-bearing paths,
binary files, excluded directories and files containing high-confidence credential patterns. It
does not execute repository code.

Install the parser and persistent-store extras to use indexing and run its tests:

```powershell
python -m pip install -e ".[rag,dev]"
```

The RAG extra remains optional for runtime-only PathGuard installations. It provides the
Tree-sitter parsers and ChromaDB. Unit tests use mocked embeddings and do not download a model.

Create or incrementally update the local index and search it:

```python
from core.config import get_settings
from rag.indexer import RepositoryRAGIndexer

settings = get_settings()
repository = settings.target_repos / "my-repository"
index = RepositoryRAGIndexer(repository, settings=settings)
update = index.index_repository()
print(update.added_files, update.modified_files, update.deleted_files, update.unchanged_files)
for result in index.search("where is the access token signature checked?"):
    print(result.file_path, result.start_line, result.end_line, result.symbol_name)
```

The default local embedding model is `nomic-ai/CodeRankEmbed`, pinned to a model revision. The
model is loaded lazily and cached by Hugging Face; the first indexing or non-empty semantic search
downloads the model unless it is already cached. Its model card identifies the model as MIT licensed
and describes a 137M-parameter code retriever. The loader uses the pinned revision and safetensors.
Install the separate model extra to enable local inference:

```powershell
# On a CPU-only Windows machine, install the CPU wheel to avoid CUDA packages.
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[rag,rag-model]"
```

The provider defaults to CPU and an embedding batch size of 4. Configure its model, revision,
device, batch size, model-cache policy, persistent index path, top-k limits and RRF constant with
the `PATHGUARD_RAG_*` environment variables in `core/config.py`. No paid embedding service is used.
The model extra keeps Transformers on the 4.x line because CodeRankEmbed's pinned custom model
implementation calls a Transformers API removed in version 5.
The first call to `index_repository()` embeds only new or SHA-256-modified chunks. Later calls reuse
unchanged chunks and delete stale chunks for modified or removed files. ChromaDB stores each
repository under a separate hashed collection in `.pathguard/rag-index` by default. BM25 indexes
chunk source, identifiers, symbols and paths in memory and is restored from Chroma on startup.
Hybrid search combines semantic and BM25 ranks using Reciprocal Rank Fusion. An optional reranker
interface is available, but no reranking model is downloaded or enabled.

The Phase 3 `RAGBugFixWorkflow` composes local retrieval, a bounded context builder, the existing
provider-neutral `LLMClient` interface, and `core.verify.verify_patch`. The LLM receives the bug
report and retrieved repository context in separate JSON fields. The prompt marks both as untrusted
data, and retrieved source cannot replace the system instructions. The workflow requests a patch
proposal, checks it with PathGuard's existing patch policy, then requires a supplied reproduction
test to fail on the original snapshot, pass with the patch in a disposable Docker copy, and pass the
regression suite. The patch is returned as a proposal; it is never applied to the original
repository. Repository code is not executed during indexing or retrieval.

Context defaults to at most 10 chunks and an estimated budget of 6,000 tokens. The estimate uses a
conservative character-based heuristic; provider usage metadata is reported separately. Both limits and the number
of surrounding source lines can be configured in `core/config.py`. You can call the workflow from
Python or start its MCP server:

```powershell
python -m mcp_servers.agent_mcp
```

The `fix_bug_with_rag` tool accepts the repository path, a bug description, exact optional errors,
stack traces, file paths, symbols and technical terms, plus a caller-supplied pytest reproduction
file and its source. Groq proposals require `GROQ_API_KEY` plus the two verified account settings
described below. Tests use mock LLMs and do not make provider calls.

Index limits can be set with `PATHGUARD_RAG_MAX_FILE_BYTES` (1,000,000 bytes),
`PATHGUARD_RAG_MAX_REPO_BYTES` (100,000,000 bytes), `PATHGUARD_RAG_MAX_FILES` (20,000) and
`PATHGUARD_RAG_MAX_CHUNK_BYTES` (8,000 bytes).

Run the small local code-search evaluation after the model extra is installed and the model has
been downloaded or the machine can access Hugging Face:

```powershell
python scripts/benchmark_rag.py --output benchmarks/rag_retrieval_eval_results.json
```

The evaluation dataset is a small, synthetic set for smoke-level comparison; it is not a substitute
for measuring recall and latency on representative PathGuard target repositories.

## Run tests

```powershell
python -m pytest -q
```

Docker-specific isolation checks are marked `docker` and can be run after building the image:

```powershell
python -m pytest -m docker -q
```

## Run the MCP servers

Each server uses stdio transport. Start the appropriate command through an MCP host, with the
working directory set to this project:

```powershell
python -m mcp_servers.repo_mcp
python -m mcp_servers.sandbox_mcp
python -m mcp_servers.agent_mcp
```

Repository inspection tools are `search_files`, `read_file`, `git_log`, and `git_diff`. Sandbox
tools are `run_repro_test`, `run_regression_suite`, `apply_patch_dry_run`, and
`verify_candidate_patch`.

The agent server exposes `fix_bug_with_rag`, which builds a repository-scoped retrieval index,
generates a candidate patch, and invokes the same isolated verification workflow. It requires a
caller-provided reproduction test and an explicitly configured proposal provider. It returns a
patch proposal and verification evidence without editing the target repository.

`verify_candidate_patch` takes `repo_path`, `repro_file`, `repro_source`, and a unified-diff
`patch`. For example, provide `repro_file="tests/test_repro_pathguard.py"` and a Python test as
`repro_source`; the patch must change application source and cannot edit tests, CI, dependency, or
build files. Its result includes `policy_ok`, `reproduced_before`, `repro_passes_after`,
`regression_green`, `verified`, a failure reason, and each stage's bounded execution result.

## Configuration

All repositories passed to MCP tools must be directories under `target_repos`. Configure paths and
runtime limits with these environment variables:

```text
PATHGUARD_TARGET_REPOS
PATHGUARD_DOCKER_IMAGE
PATHGUARD_API_TOKEN
PATHGUARD_API_HOST
PATHGUARD_API_PORT
PATHGUARD_API_ALLOWED_ORIGINS
PATHGUARD_API_MAX_UPLOAD_BYTES
PATHGUARD_SNAPSHOT_ROOT
PATHGUARD_ARTIFACT_ROOT
PATHGUARD_API_QUEUE_LIMIT
GEMINI_API_KEY
GEMINI_MODEL
GROQ_API_KEY
GROQ_MODEL
GROQ_REASONING_EFFORT
GROQ_FREE_PLAN_CONFIRMED
GROQ_DATA_CONTROLS_CONFIRMED
GROQ_MIN_REQUEST_INTERVAL_S
GROQ_MAX_RETRY_AFTER_S
PATHGUARD_API_ALLOW_REMOTE_REPAIR
PATHGUARD_LLM_PROVIDER
PATHGUARD_REPAIR_MAX_CALLS
PATHGUARD_REPAIR_MAX_INPUT_TOKENS
PATHGUARD_REPAIR_MAX_OUTPUT_TOKENS
PATHGUARD_REPAIR_TOTAL_TOKEN_BUDGET
PATHGUARD_REPAIR_TIMEOUT_S
PATHGUARD_RAG_INDEX_DIR
PATHGUARD_RAG_EMBEDDING_MODEL
PATHGUARD_RAG_EMBEDDING_REVISION
PATHGUARD_RAG_DEVICE
PATHGUARD_RAG_EMBEDDING_BATCH_SIZE
PATHGUARD_RAG_ALLOW_BM25_ONLY
PATHGUARD_RAG_MODEL_LOCAL_FILES_ONLY
PATHGUARD_RAG_TRUST_REMOTE_CODE
PATHGUARD_RAG_TOP_K
PATHGUARD_RAG_CANDIDATE_K
PATHGUARD_RAG_RRF_CONSTANT
PATHGUARD_RAG_MAX_QUERY_CHARS
PATHGUARD_RAG_CONTEXT_TOKEN_BUDGET
PATHGUARD_RAG_CONTEXT_MAX_CHUNKS
PATHGUARD_RAG_CONTEXT_SURROUNDING_LINES
PATHGUARD_RAG_MAX_FILE_BYTES
PATHGUARD_RAG_MAX_REPO_BYTES
PATHGUARD_RAG_MAX_FILES
PATHGUARD_RAG_MAX_CHUNK_BYTES
```

Original repositories are only inspected. Sandbox copies exclude Git metadata and environment
files, reject symlinks, and are removed after each run. Candidate patches are applied only inside
these temporary copies. Docker runs without network access, as UID 1000, with read-only workspace,
memory, CPU, process, timeout, and output limits.

Use the provider-neutral `LLMClient` interface in `agent.llm`; Groq is the configured default,
Gemini remains an explicit optional provider, and `MockLLM` provides deterministic offline replies.

### mini-swe-agent proposal mode

Install the pinned integration with `python -m pip install -e ".[mini-agent,rag-model]"` and select
it with `PATHGUARD_AGENT_BACKEND=mini-swe-agent`. This is an explicit Gemini-backed alternate; it is
never used as a fallback for Groq. LiteLLM uses `GEMINI_API_KEY` in the PathGuard host process; no
credentials are forwarded to Docker. `PATHGUARD_AGENT_MODEL` accepts a LiteLLM model name and
defaults to the configured `GEMINI_MODEL`.

The agent operates on a disposable repository snapshot mounted at `/workspace`. It runs as UID 1000
with networking disabled, a read-only container root, a temporary filesystem, dropped capabilities,
and configured CPU, RAM, PID, step, wall-time and per-call limits. Set
`PATHGUARD_AGENT_DOCKER_IMAGE` to an image containing a shell, Python, pytest and the target's test
dependencies. PathGuard extracts the snapshot's Git diff, enforces the existing patch policy, then
uses the existing independent Docker verifier. Agent-reported success is never accepted as
verification.

## Local HTTP backend

Install the API, RAG, Groq and development dependencies in the project environment:

```powershell
python -m pip install -e ".[api,dev,rag,rag-model,testgen,groq]"
```

Set `PATHGUARD_API_TOKEN` to a private random value of at least 24 characters, then start one
loopback-only worker:

```powershell
$env:PATHGUARD_API_TOKEN = 'replace-with-a-private-random-token'
pathguard-api
```

The token is required at startup; keep it in the operator's environment or ignored `.env` file.
The service binds to `127.0.0.1` by default and requires bearer authentication for every `/v1`
route. `GET /health` is the liveness check. `GET /v1/capabilities` reports Docker readiness without
calling a model provider. The OpenAPI document is [docs/openapi.json](docs/openapi.json); live docs
are available at `http://127.0.0.1:8765/docs`. Regenerate the spec with
`python scripts/export_openapi.py`.

The implemented offline flow accepts a ZIP snapshot, creates an opaque immutable copy, submits a
test or supplied-diff verification job, polls its state, and downloads a report or exact candidate
diff. Python-call reproduction is rendered as a deterministic pytest assertion and executes only in
the Docker runner. ZIP paths are checked for traversal, Windows special paths, collisions, links,
encryption and expansion limits; repository secrets and generated directories are excluded. GitHub
discovery/import is available through the public read-only API. User supplied paths, shell commands
and image names are not accepted.

The local embedding provider remains CodeRankEmbed at the configured pinned revision. Its model
files must be available in the Hugging Face cache and the optional inference packages can be added
with `python -m pip install -e ".[rag-model]"`. This downloads large inference dependencies if they
are not already present. With `PATHGUARD_RAG_ALLOW_BM25_ONLY=true`, indexing and retrieval can use
BM25 when local model loading or inference fails; results report `retrieval_mode: "bm25"`.

Example request flow (the token below is only a placeholder):

```powershell
$token = $env:PATHGUARD_API_TOKEN
$headers = @{ Authorization = "Bearer $token" }
$upload = curl.exe -sS -H "Authorization: Bearer $token" `
  -F "file=@.\PathGuard-Demo.zip" http://127.0.0.1:8765/v1/snapshots/zip | ConvertFrom-Json
$job = @{
  snapshot_id = $upload.snapshot_id; mode = 'verify'; runner = 'python-pytest'
  bug_description = 'A status-only update resets the original title.'
  reproduction = @{ kind = 'python_call'; module = 'task'; function = 'update_task'
    args = @(@{ title = 'Learn Java'; status = 'open' }, @{ status = 'done' })
    expected = @{ title = 'Learn Java'; status = 'done' } }
  candidate_patch = '<exact unified diff text>'; allow_remote = $false
} | ConvertTo-Json -Depth 12
$created = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/jobs `
  -Headers $headers -ContentType 'application/json' -Body $job
Invoke-RestMethod -Uri ("http://127.0.0.1:8765" + $created.status_url) -Headers $headers
```

Run the deterministic HTTP and MCP acceptance scenario with:

```powershell
python scripts/smoke_backend_demo.py .\PathGuard-Demo.zip
```

It checks both Candidate A reproductions, Candidate B regression failure, a protected test patch,
artifact hashes, and the shared MCP snapshot verifier. Run target code only with Docker Desktop
running and the reviewed `pathguard-runner` image built.
Docker verification is independent of the agent. HTTP `repair` uses RAG retrieval and the existing
proposal workflow, then sends the candidate through the same policy and independent Docker verifier.
Remote repair is disabled by default: set `PATHGUARD_API_ALLOW_REMOTE_REPAIR=true` and submit a job
with `allow_remote=true` to authorize a provider call. Gemini uses `GEMINI_API_KEY` and
`GEMINI_MODEL`; Groq uses `GROQ_API_KEY` and one explicit model ID: `qwen/qwen3.8-27b` or
`openai/gpt-oss-120b`. PathGuard calls Groq's direct OpenAI-compatible API. It never falls back to
Gemini or another provider. The Groq docs publish per-token prices for these models; use is permitted
only after the operator confirms the account is on its free plan with billing disabled by setting
`GROQ_FREE_PLAN_CONFIRMED=true`. Repository context is also blocked until the operator verifies the
account's Data Controls and sets `GROQ_DATA_CONTROLS_CONFIRMED=true`. Both gates default to false.
The provider requires the existing administrator and per-job remote-repair opt-ins as well. Groq
requests are paced, bounded by `PATHGUARD_REPAIR_MAX_CALLS` and token limits, and use one bounded
`Retry-After` retry for short rate limits. Daily quota exhaustion returns an explicit status. Keep
provider keys in the host environment; they are not passed to Docker. Provider response content and
credentials are not written to logs. Missing usage-cost metadata remains unknown.

Automatic test planning and generation currently support three explicit bounded recipes: a
Hypothesis property for a uniquely identified `list[int] -> list[int]` sorting function (40
examples), a deterministic mapping-update property (25 examples), and a selected direct FastAPI
operation tested with Schemathesis (10 examples). A uniquely relevant existing pytest test can be
selected only when static analysis finds an assertion in it. Job results include each plan's target,
strategy, oracle/properties and bounds. Planning uses bounded AST summaries and never imports or
executes target code. APIRouter/include_router discovery and arbitrary test synthesis are not
supported; ambiguous requests return `needs_input`. These tests run inside `pathguard-runner`.
Install the pinned host dependencies with
`python -m pip install -e ".[testgen]"`. The runner image includes the pinned Hypothesis,
Schemathesis, FastAPI, SQLAlchemy and HTTPX versions. Rebuild it after changing those pins:

```powershell
docker build --pull=false -f sandbox/Dockerfile.runner -t pathguard-runner .
```

The multi-project retrieval evaluation is checked in as
`benchmarks/rag_retrieval_eval_multirepo.json`; it contains 21 labeled queries across PathGuard,
TaskFlow and the demo project. Run the real CodeRankEmbed semantic, BM25 and RRF hybrid benchmark
with a cached model using:

```powershell
python scripts/benchmark_rag.py `
  --dataset benchmarks/rag_retrieval_eval_multirepo.json `
  --output benchmarks/rag_retrieval_eval_multirepo_results.json
```

The recorded CPU run hit the expected target in the hybrid top three for 20/21 queries overall and
9/9 held-out queries. This small hand-labeled corpus is an evaluation fixture, not a production
quality guarantee. Provider-backed HTTP repair remains gated by the administrator setting, a
per-job opt-in, and Groq account confirmations. No Groq repair request has been sent because the
account's Free tier and data controls have not been confirmed.
Active Docker cancellation and structured pytest hook evidence are implemented and tested. This is
for one trusted local operator, not a public arbitrary-code service.
