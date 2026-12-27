# PathGuard Backend Completion Report

**Date:** 23 December 2026
**Checkout:** `<local checkout>`
**Branch:** `feature/rag-v1`
**Base revision:** `1701701298704e2dd755f5013bf2129b77e077e5`

## Readiness decision

The deterministic offline backend path is implemented and verified end to end through both the
local HTTP API and a real stdio MCP server, using the supplied `PathGuard-Demo.zip` and Docker.
Candidate A verifies, Candidate B fails regression as intended, and a protected test edit is
rejected. The original ZIP hash is unchanged. This run used isolated temporary API storage.

**The complete backend brief is not finished.** This validation update supersedes the earlier
remaining-work statements below. Two bounded test-generation recipes now execute in the isolated
runner, the pinned runner image was rebuilt, real CodeRankEmbed inference was run, and the 21-query,
three-project semantic/BM25/hybrid benchmark completed. The full PathGuard suite passed. Live
provider-backed HTTP repair and three-repository provider repair remain blocked because Gemini
account billing tier cannot be established from the locally configured credential and no
OpenRouter credential is configured. No provider generation request was sent, to avoid an
unconfirmed charge. Do not treat this checkout as provider-enabled repair readiness.

## Implemented architecture

```mermaid
flowchart LR
    C[Local caller] --> A[FastAPI on loopback]
    M[Existing MCP stdio server] --> S[Shared verify service]
    A --> Q[SQLite job queue and worker]
    Q --> S
    A --> Z[Validated ZIP or GitHub snapshot]
    S --> P[Patch policy]
    S --> D[Independent Docker verifier]
    D --> E[Structured pytest evidence]
    A --> R[Artifacts outside snapshot]
    M --> R
```

- `api/` contains typed job and GitHub snapshot requests, authenticated routes, ZIP/GitHub
  snapshot import, a SQLite job store, one worker, deterministic reproduction rendering, shared
  verification, artifact writes, and the `pathguard-api` entry point.
- ZIP imports reject unsafe paths, collisions, special entries, encryption and excessive expansion;
  exclude credentials and generated trees; assign opaque IDs; fingerprint the filtered tree; and
  validate its digest again before a job executes.
- GitHub imports resolve the selected ref to a full commit SHA before downloading an archive.
  Redirects are checked against HTTPS allowlisted hosts and the HTTP client ignores ambient proxy
  credentials. Snapshot paths are never accepted from HTTP callers.
- Verification runs in fresh Docker copies. The runner uses no networking, a read-only workspace,
  a non-root UID, dropped capabilities, no-new-privileges, and configured CPU, memory, PID, output,
  and time limits. A runner-owned pytest plugin records collection, node IDs, test phases, outcomes,
  failure categories, and counts. Missing, malformed or truncated reports fail closed.
- Job submission supports transactional claims, bounded queue size, idempotency keys, queued-job
  cancellation, active Docker cancellation, interrupted-job reconciliation, and report, manifest,
  and exact patch artifacts outside snapshots. SQLite handles are now explicitly closed, including
  on Windows.
- `mcp_servers/sandbox_mcp.py` exposes `verify_snapshot_candidate`, which uses the same immutable
  snapshot and verifier service as HTTP. Existing sandbox MCP tools remain available.
- RAG keeps the existing Tree-sitter/chunking, SHA-256 incremental index, BM25, Chroma and hybrid
  paths. An explicit `PATHGUARD_RAG_ALLOW_BM25_ONLY=true` switch enables a reported keyword-only
  fallback when embedding model load or inference fails.
- HTTP `repair` now requires both `PATHGUARD_API_ALLOW_REMOTE_REPAIR=true` and request
  `allow_remote=true`. It runs repository indexing/retrieval and the existing patch workflow,
  validates the proposal with PathGuard policy, then sends it through the existing strict Docker
  verification path. It retains the exact generated diff in job artifacts. Cancellation checks run
  before proposal and before verification; provider calls have their own bounded timeout/retry
  behavior, but cancellation cannot interrupt a synchronous provider request mid-call.
- `agent/openrouter_client.py` uses LiteLLM's OpenRouter adapter, requires an explicitly named
  `:free` model, caps prompt/output tokens and calls, requests JSON, requires parameter-supporting
  providers, denies data-collecting providers, disables fallback routing, and rejects reported
  non-zero usage cost or malformed/empty responses. Official routing fields are documented by
  [OpenRouter](https://openrouter.ai/docs/guides/routing/provider-selection). This path has unit
  coverage with mocked LiteLLM responses; it was not called against the live service.
- Gemini now accepts input/output token ceilings from backend settings. The configured call/retry
  ceiling is passed through the existing Gemini client. No credentials were present or used during
  the original report validation.
- A cancellation race was found in the Docker lane: cancellation could arrive after SQLite marked
  a job running but before the worker registered its event. The API now queues that early request
  and applies it as soon as the worker registers the event.

## Files created or changed for this work

### New

- `api/__init__.py`, `api/app.py`, `api/cli.py`, `api/models.py`, `api/service.py`,
  `api/snapshots.py`, `api/store.py`
- `sandbox/pytest_report_plugin.py`
- `scripts/export_openapi.py`, `scripts/smoke_backend_demo.py`
- `docs/openapi.json`
- `tests/test_api_http.py`, `tests/test_api_service.py`, `tests/test_api_snapshots.py`,
  `tests/test_api_store.py`, `tests/test_process_cancellation.py`
- `BACKEND_COMPLETION_REPORT.md`
- `agent/openrouter_client.py`, `tests/test_openrouter_client.py`

### Changed for this work

- `pyproject.toml`: API extra, package discovery, and CLI entry point.
- `.env.example`, `README.md`: API setup, explicit local settings, smoke commands, and limitations.
- `core/config.py`: API, snapshot and artifact settings; snapshot root validation; explicit BM25
  fallback setting.
- `core/process.py`, `core/sandbox.py`: cancellable bounded processes and fail-closed structured
  pytest evidence.
- `agent/llm.py`, `agent/rag_workflow.py`, `api/service.py`, `api/app.py`, `core/config.py`,
  `.env.example`: bounded/opt-in provider handling, proposal-only workflow mode, strict verifier
  handoff, exact candidate artifact retention, and early cancellation queuing.
- `rag/indexer.py`: opt-in BM25-only degraded mode.
- `mcp_servers/sandbox_mcp.py`: shared snapshot verification MCP tool.
- `sandbox/Dockerfile.runner`: pinned pytest and pytest-timeout versions plus the trusted report
  plugin.
- `tests/test_core_security.py`, `tests/test_sandbox_mcp.py`, `tests/test_rag_indexer.py`: updated
  or added focused cases for the stricter behavior.

The checkout already had uncommitted RAG, agent, policy, CI, README, configuration, and test work
before this task. It was preserved. No commit, push, merge, branch switch, or TaskFlow source edit
was made.

## Dependencies and environment

- Added API extra: FastAPI, Uvicorn, HTTPX, and python-multipart. SQLite uses the standard library.
- The isolated validation environment is Python 3.12 at
  `%LOCALAPPDATA%\PathGuard\backend-validation-py312`; it was created outside the checkout.
- Installed project extras there: `api`, `dev`, `rag`, and `mini-agent`. `pip check` passed.
  Resolved validation versions included FastAPI 0.168.4, Starlette 1.11.2, HTTPX 0.29.0,
  Pydantic 2.14.4, mini-swe-agent 2.4.6, LiteLLM 1.112.3, ChromaDB 1.5.9, and pytest 9.2.0.
- A wheel was built, inspected for the API/RAG modules, installed into a temporary target, and
  imported successfully. The first wheel attempt used `--no-build-isolation` in an environment
  without setuptools and failed; the normal isolated build then passed.
- The global Python 3.11 environment remains untouched. Its existing `pip check` reports a
  FastAPI 0.115.0 / Starlette 1.10.0 conflict, and collection initially lacked LiteLLM. The clean
  isolated Python 3.12 environment was used for the full suite.
- CodeRankEmbed cache files for the configured revision were present (`config.json`,
  `modules.json`, `tokenizer.json`, and `model.safetensors`). No model weights were downloaded in
  this work. The `rag-model` inference extra was not installed: the host reported 15.7 GB total RAM
  and 2.7 GB free at check time. Real embedding inference and its memory/latency were therefore not
  measured.
- Docker Desktop 29.2.0 was started. The runner image was built from
  `sandbox/Dockerfile.runner`: image ID
  `sha256:b3dd2481391c6c4b166a0f668baf1d4c92dbd7b438203c5d13a5a02cd3f170d6`.
- No Gemini or OpenRouter API calls were made; model call and provider cost for this verification
  were both zero.

## Verification results

### Automated tests

| Command | Result |
| --- | --- |
| `python -m pip check` in the isolated Python 3.12 environment | PASS — no broken requirements |
| `python -m pytest -q -m "not docker" -p no:cacheprovider` | PASS — 152 passed, 2 skipped, 3 deselected |
| `python -m pytest -q -m docker -p no:cacheprovider` | PASS — 3 passed, 154 deselected; after fixing the cancellation startup race |
| Focused provider/API/workflow suite | PASS — 32 passed; latest provider/API focused rerun: 20 passed |
| `python -m pip check` | PASS — no broken requirements |
| `python scripts/export_openapi.py` | PASS — generated `docs/openapi.json` |
| Wheel build, module inspection, temporary target install/import | PASS |
| `git diff --check` | PASS — no whitespace errors; Git printed line-ending warnings for existing Windows working copies |

The two non-Docker skips are symlink tests unavailable under the current Windows permissions.
The Docker lane includes network-disabled and read-only/non-root verification plus active-job
cancellation.

### Real demo run through HTTP and MCP

The latest run used snapshot `snap_d6eb9ca107e24efe9e8dbece72e01690`. Its source ZIP SHA-256 was
`c4cdfadf7e7efd0a9a577a850e5192b222b20437e79953f7d2481ae0f8d7940a` before and after execution.

| Scenario | Result | Time | Candidate SHA-256 |
| --- | --- | ---: | --- |
| Supplied test + Candidate A | PASS — `verified` | 7,561 ms | `811e210196cb79548a311fdd1cde1f53bbd011ad9f70936a758d3f17212e4bde` |
| Python-call recipe + Candidate A | PASS — `verified` | 6,803 ms | `811e210196cb79548a311fdd1cde1f53bbd011ad9f70936a758d3f17212e4bde` |
| Python-call recipe + Candidate B | PASS — expected `regression_failed`; reproduction passed, existing title-change tests failed | 6,942 ms | `7c3eca8a17b956f79490772a50605162dfff30d727a8324ef1959e0e1f7421eb` |
| Protected test-file patch | PASS — `policy_rejected` before execution | n/a | `8d07e1e4504ef5be792a6edc05158c413a9130a492437d918093ec6a5dac62db` |
| MCP `verify_snapshot_candidate` + Candidate A | PASS — `verified`, policy accepted | verified | `811e210196cb79548a311fdd1cde1f53bbd011ad9f70936a758d3f17212e4bde` |

The exact unified diffs, attempt manifests, and reports from this latest smoke run were retained
outside the checkout under
`%TEMP%\pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a\snap_d6eb9ca107e24efe9e8dbece72e01690\`.
Representative files:

- Candidate A attempt manifest (`%TEMP%/pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a/snap_d6eb9ca107e24efe9e8dbece72e01690/job_2b4ae7d54c2649c2b97f995e3f049eed/attempt.json`)
- Candidate A exact patch (`%TEMP%/pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a/snap_d6eb9ca107e24efe9e8dbece72e01690/job_2b4ae7d54c2649c2b97f995e3f049eed/candidate.patch`)
- Candidate B regression report (`%TEMP%/pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a/snap_d6eb9ca107e24efe9e8dbece72e01690/job_11142faf8bef48caa80a8fb2c8f848b6/report.json`)
- Protected-file rejection report (`%TEMP%/pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a/snap_d6eb9ca107e24efe9e8dbece72e01690/job_b2baa46b4b604be388cdaa56dca19860/report.json`)
- MCP Candidate A attempt manifest (`%TEMP%/pg-smoke-artifacts-6f1adfca907545618ab024428f93a75a/snap_d6eb9ca107e24efe9e8dbece72e01690/mcp-a5de67db2fbb4908a7df2b817226a491/attempt.json`)

The report records original source digest and ZIP provenance, exact diff hash, runner/mode,
policy decision, reproduction and regression evidence, and final status. Snapshot artifacts are
outside the original uploaded ZIP and project source tree.

### GitHub route check

Public repository discovery returned HTTP 200 with one requested item. The route imported
`octocat/Hello-World` at full commit
`7fd1a60b01f91b314f59955a4e4d4e80d8edf11d` (HTTP 201, one file), then deleted that temporary
snapshot (HTTP 200). No GitHub token was used. Redirect and malformed archive cases have automated
unit coverage, but branch-move behavior and rate-limit retry handling were not live-tested.

### Retrieval measurement

The existing labeled fixture contains 8 synthetic queries and 10 chunks. BM25-only measured
**Hit@1 7/8, Hit@3 7/8, MRR 0.875, median query time 0.028 ms** in this environment. This is a small
fixture measurement only. It does not establish quality on real repositories. No 20-query,
three-project held-out comparison was run; dense, hybrid, compact-context, and reranker metrics are
not claimed.

## Remaining work and blockers

1. Live provider execution remains NOT VERIFIED: no Gemini or OpenRouter credentials were available
   or used. HTTP repair has mocked/unit coverage only; a real end-to-end proposal and generated diff
   have not been observed. The HTTP contract now separates `proposer: "llm"` from an explicit
   `provider: "gemini" | "openrouter"`, while retaining the prior `proposer: "gemini"` and
   `proposer: "openrouter"` forms for compatibility.
2. The cost policy for OpenRouter relies on the model's `:free` identifier and no-fallback request
   routing. Provider usage cost is rejected when returned, but missing cost metadata cannot be
   independently verified against a live response. Token input limits use a conservative local
   character estimate, not provider tokenization.
3. Add constrained automatic test-plan generation, a FastAPI operation reproduction recipe, and
   bounded Hypothesis and Schemathesis generators. The current Python-call recipe creates one
   deterministic assertion; it does not synthesize a suite or property-based cases. Neither
   Hypothesis nor Schemathesis is installed in the validation environment.
4. Build the pinned TaskFlow/FastAPI runner profile and reviewed profile locks; the built image is
   a minimal generic pytest profile.
5. Complete the 20-query, three-project retrieval benchmark with separate tuning/held-out cases,
   dense and hybrid measurements, and (only if justified) reranker evaluation. CodeRankEmbed is
   cached but was not loaded due limited free RAM and missing inference dependencies.
6. Add live branch-move, GitHub rate-limit/Retry-After, cancellation race, retention, and restart
   acceptance coverage. GitHub basic discovery/import and cleanup did pass.
7. `PATHGUARD_API_ALLOWED_ORIGINS` supports an explicit allowlist, but no browser/frontend was built
   or tested, as requested.

### Latest verification notes

- The first repeat of the demo script using the checkout's default persistent API storage returned
  HTTP 500 at ZIP upload; its server output was suppressed by the script, so the cause was not
  established. Re-running against fresh, isolated temporary snapshot/artifact roots completed all
  scenarios. Do not use the unexplained first result as positive evidence.
- Latest smoke run outcomes: Candidate A source test `verified` (7,561 ms); Candidate A Python-call
  recipe `verified` (6,803 ms); Candidate B `regression_failed` (6,942 ms); protected-test diff
  `policy_rejected`; MCP tool `verify_snapshot_candidate` `verified`. The supplied ZIP digest was
  `c4cdfadf7e7efd0a9a577a850e5192b222b20437e79953f7d2481ae0f8d7940a` both before and after.
- The latest real smoke covered one supplied demo repository, multiple candidate/reproduction
  scenarios and both HTTP and MCP entry points. It did not establish end-to-end behavior across
  multiple distinct repositories.

## Manual setup and commands

From the PathGuard checkout, use Python 3.12 and an isolated environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[api,dev,rag,mini-agent]"
python -m pip check
docker build --pull=false -f sandbox/Dockerfile.runner -t pathguard-runner .
$env:PATHGUARD_API_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
python scripts/smoke_backend_demo.py .\PathGuard-Demo.zip
python scripts/export_openapi.py
```

For optional real CodeRankEmbed inference, install `.[rag-model]` only after checking available
RAM/disk and confirming the configured model revision is cached. The smoke command needs Docker
Desktop running. Do not put the local API token in a command transcript or report.

## Validation update — 23 December 2026

This section is the current record for work requested after the original report was written. It
supersedes older statements in this file that describe test generation, model inference, the
runner image, and multi-project retrieval as incomplete.

### Implemented and verified

- Added `MappingUpdateProperty` and `SchemathesisOperation` reproduction recipes in `api/models.py`
  and bounded planner/generators in `api/test_generation.py`. Each job result now includes the
  chosen strategy, target, oracle or properties, examples and deadline. The property recipe states and tests an
  explicit mapping-update contract with 25 deterministic Hypothesis examples. The API recipe
  selects one explicit OpenAPI path/method and runs up to 10 deterministic Schemathesis examples.
  These are contract-driven recipes; inference of plans from arbitrary bug prose is not
  implemented.
- `api/service.py` invokes these generators for test and repair jobs and includes recipe provenance
  in the result. `tests/test_api_test_generation.py` covers valid source generation and unsafe
  module/path rejection.
- Added the pinned host extra `.[testgen]` with Hypothesis 6.177.1 and Schemathesis 4.36.5. The
  runner image was updated to pytest 9.2.0 (Schemathesis requires pytest >=8.4), pytest-timeout
  2.4.0, and matching Hypothesis/Schemathesis, FastAPI, SQLAlchemy and HTTPX pins. The rebuilt
  `pathguard-runner` image was `sha256:e2e4d5574b5940ca47d33c3233b090b86443b6f3d8394a6846fb9d402b0af6b6`
  (82,864,316 bytes). The network-disabled Docker runner executed both generated test types:
  Hypothesis 1 passed in 1.27 seconds; Schemathesis 1 passed in 1.49 seconds. Schemathesis emitted
  a non-failing warning that its default example database path is unusable in the read-only
  workspace and fell back to in-memory storage.
- Follow-up Docker checks verified the Hypothesis oracle: it failed on an implementation that
  mutates its input mapping and passed on a non-mutating implementation. Schemathesis passed again
  on a valid generated FastAPI route.
- Installed the optional inference dependencies in the external Python 3.12 validation venv and
  loaded the cached CodeRankEmbed revision `3c4b60807d71f79b43f3c4363786d9493691f8b1` with
  local-files-only enabled. This is the cached 137M-parameter, 768-dimensional model. The model
  card declares MIT licensing. A separate two-document smoke generated normalized 768-dimensional
  vectors. The complete benchmark below used this actual model, Chroma and BM25; no mock embedding
  provider was used.
- Added `benchmarks/rag_retrieval_eval_multirepo.json`, a hand-labeled 21-query evaluation over
  17 chunks and three isolated repositories: TaskFlow, demo-math, and PathGuard. The 12 tuning and
  9 held-out queries are separated by bug family. The actual result is retained at
  `benchmarks/rag_retrieval_eval_multirepo_results.json`.

| Retrieval method | Overall Hit@1 | Overall Hit@3 | MRR | Median query time |
| --- | ---: | ---: | ---: | ---: |
| Semantic / CodeRankEmbed | 19/21 | 20/21 | 0.9274 | 0.351 s |
| BM25 | 16/21 | 17/21 | 0.8111 | 0.000278 s |
| Hybrid / RRF | 17/21 | 20/21 | 0.8730 | 0.393 s |

Held-out results: semantic Hit@3 9/9, BM25 7/9, hybrid 9/9. Tuning results: semantic Hit@3
11/12, BM25 10/12, hybrid 11/12. Query times are for this CPU and small corpus. Document
embedding took 157.694 seconds for 17 chunks (0.108 chunks/second as reported by the harness);
cached model setup took 13.306 seconds. The results JSON reports no RSS figure because `psutil`
was unavailable in the validation environment. The harness estimated 293 query-input tokens; it
does not measure provider tokens or cost. This synthetic, tiny fixture is not a production quality
claim. The benchmark process printed an ignored `multiprocess.resource_tracker` destructor
`AttributeError` at shutdown after writing all results; no retrieval result was lost. Its cause is
not yet isolated.
- The full PathGuard suite passed in the external Python 3.12 environment:
  `python -m pytest -q` → **159 passed, 2 skipped in 36.60 seconds** (latest rerun). The skips were platform
  symlink-creation limitations (`tests/test_core_security.py` and `tests/test_rag_ingestion.py`).
  The focused generator suite passed: **4 passed**. `pip check` passed after adding the
  optional test-generation packages.
- Corrected one focused test assertion to match the generated multi-line Schemathesis `.include`
  formatting. This was an assertion-only test fix; generator behavior was unchanged.

### Not verified / blocked

- **Live Gemini HTTP repair: BLOCKED.** The ignored local `.env` contains a Gemini credential and
  selects `gemini-3.5-flash-lite`, but the project’s Free vs Paid billing tier cannot be determined
  from the local environment. Google documents different prices for Free and Paid tiers, so making
  a generation request would violate the free-only constraint without tier confirmation. No
  provider request was sent and no cost was incurred. The model identifier is listed in current
  Google model documentation, but that does not establish access or free-tier status. There is no
  `OPENROUTER_API_KEY` configured. Live provider-backed HTTP repair and three-repository provider
  repair therefore remain **NOT VERIFIED**.
- The three-project benchmark is retrieval evaluation only. It does not replace provider-backed
  end-to-end repair on three independent repositories. The real test-generation executions were
  controlled synthetic code examples in the isolated Docker runner.
- Token accounting and provider cost were not measured: zero model-generation calls were made.
  Configured prompt ceilings are local conservative estimates, not provider token usage.
- Model inference completed, but indexing 17 small chunks was slow on CPU and the model’s
  multiprocess shutdown warning remains unresolved. Semantic and hybrid query medians were
  0.351 s and 0.393 s, respectively.

### Files added or modified in this validation update

- Added `api/test_generation.py`, `tests/test_api_test_generation.py`,
  `benchmarks/rag_retrieval_eval_multirepo.json`, and
  `benchmarks/rag_retrieval_eval_multirepo_results.json`.
- Modified `api/models.py`, `api/service.py`, `pyproject.toml`,
  `sandbox/Dockerfile.runner`, `scripts/benchmark_rag.py`, `README.md`, and this report.
- No TaskFlow or demo source files were changed. Docker test validation used a temporary directory
  under `target_repos` that was removed by its temporary-directory context. No commits, pushes,
  merges, or branch switches were made.

### Reproduction commands

```powershell
$py = Join-Path $env:LOCALAPPDATA 'PathGuard\backend-validation-py312\Scripts\python.exe'
& $py -m pip check
& $py -m pytest -q
& $py -m pytest -q tests/test_api_test_generation.py
& $py scripts/benchmark_rag.py `
  --dataset benchmarks/rag_retrieval_eval_multirepo.json `
  --output benchmarks/rag_retrieval_eval_multirepo_results.json
docker image inspect pathguard-runner --format '{{.Id}} {{.Size}}'
```

Do not enable live repair until the Gemini project’s no-cost tier is confirmed in AI Studio, or
configure an explicitly free OpenRouter model and verify the provider route remains free. Official
Gemini pricing distinguishes Free and Paid tiers: [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing).

## Latest backend completion update — 2026-12-23

This section supersedes earlier figures in this report where they conflict. It records the latest
test and benchmark run after the OmniRoute adapter, repository analysis/test planner, embedding
thread control, and embedding cache changes. The worktree is still on `feature/rag-v1`; existing
uncommitted work was preserved. No commit, push, merge, or branch switch was performed.

### Implemented and locally verified

- Added an optional host-side OmniRoute adapter at `agent/omniroute_client.py`. It requires a
  loopback gateway, an explicitly configured and allowlisted model ID, free-only mode, and rejects
  OmniRoute's `auto` model. It checks `/v1/models` before generation and collects any provider
  usage/cost fields. If the provider reports nonzero cost, the response is rejected. Missing cost
  data remains unknown, not assumed to be zero. Unit tests cover the adapter with mocked replies.
  OmniRoute itself is not installed or running in this environment. Its upstream docs state that
  model availability and free quotas depend on configured provider accounts and their terms
  ([project](https://github.com/cheaper-inference/OmniRoute),
  [free-tier guide](https://github.com/cheaper-inference/OmniRoute/blob/main/docs/getting-started/FREE-TIERS-GUIDE.md)).
- Added bounded, non-executing AST repository summaries and HTTP endpoints for snapshot metadata,
  analysis, and test planning. Added a sorting property recipe for a uniquely identified
  `list[int] -> list[int]` function. A uniquely matched existing pytest test is selectable only if
  static analysis finds an assertion. Existing mapping-update and FastAPI Schemathesis recipes
  remain bounded. Unclear requests return `needs_input`.
- Added persistent embedding reuse by chunk content hash within the repository's Chroma collection.
  Collection identity is already bound to repository, model, and revision; identical new chunks
  reuse an existing vector and only cache misses are embedded. Tests cover the content cache and
  incremental indexing. Model loading remains lazy and local.
- Set the configurable CPU inference thread count to 4. Pinned `multiprocess==0.70.16` in the
  model/agent extras to avoid the Python 3.12 Windows resource-tracker shutdown warning found in
  `0.70.19`. The focused embedding smoke and benchmark exited without that warning.
- Exported the current OpenAPI document to `docs/openapi.json` and updated README's supported test
  planning recipes and limitations.

### Latest actual CodeRankEmbed retrieval benchmark

Executed `scripts/benchmark_rag.py` with the cached, pinned
`nomic-ai/CodeRankEmbed` revision `3c4b60807d71f79b43f3c4363786d9493691f8b1`, on CPU, using Chroma,
BM25 and RRF. Results are in `benchmarks/rag_retrieval_eval_multirepo_results.json`.

| Method | Hit@1 | Hit@3 | MRR | Median query time |
| --- | ---: | ---: | ---: | ---: |
| Semantic | 19/21 | 20/21 | 0.9274 | 0.1216 s |
| BM25 | 16/21 | 17/21 | 0.8111 | 0.00019 s |
| Hybrid RRF | 17/21 | 20/21 | 0.8730 | 0.1202 s |

The held-out portion had hybrid Hit@3 9/9; the tuning portion had 11/12. It used 17 chunks from
three isolated repository identities and 21 hand-labeled queries. Cached model setup took 10.773 s;
document embedding took 145.635 s (0.117 chunks/second). The host could not report peak RSS because
the benchmark's optional RSS collector was unavailable. This tiny, hand-labeled corpus does not
establish production retrieval quality or performance.

### Test and Docker evidence

- Latest full PathGuard suite: `python -m pytest -q` → **182 passed, 2 skipped in 36.61 s**. Both
  skips are existing platform limitations for creating symlinks on Windows. Focused RAG/provider/
  planning tests: **43 passed in 6.30 s**.
- Latest dependency check: `python -m pip check` → `No broken requirements found.`
- `git diff --check` completed without whitespace errors. Git printed only existing LF-to-CRLF
  conversion notices for modified Windows worktree files.
- Existing local `pathguard-runner` Docker image was present with ID
  `sha256:e2e4d5574b5940ca47d33c3233b090b86443b6f3d8394a6846fb9d402b0af6b6` (82,864,316 bytes).
- The saved Docker test-planning smoke result `evals/test_planning_multi_project_results.json`
  records all expected outcomes across three temporary controlled projects: a Hypothesis property
  caught duplicate loss (expected failure), an existing update test caught title reset (expected
  failure), and a Schemathesis FastAPI operation passed. The recorded Docker network flag was
  disabled. These validate planning/test execution paths, not provider-backed repair or a patch
  proposed by an agent.
- TaskFlow remains unchanged. The baseline was 13 passed and 1 failed at
  `tests/test_update_task.py::test_update_only_status`; the failing status-only update loses the
  existing title/description. A before/after tree digest matched
  `d29817471eb82e5b4be2ba6918a13007ef5a6d72b97319fd9b4740684252ace7`. The bug was not fixed.

### Remaining blockers and limits

- **Live Gemini/OpenRouter/OmniRoute HTTP repair: NOT VERIFIED.** No provider generation request
  was sent. Gemini's configured project free-tier status is not confirmed; no OpenRouter key is
  configured; OmniRoute is not installed, configured, or running. No free account/quota or zero-cost
  call can be claimed from adapter tests. Therefore actual provider tokens, latency, and cost were
  not measured, and provider-backed end-to-end repair remains incomplete.
- **Three-repository end-to-end repair and repeated-run reliability: NOT VERIFIED.** The 3-project
  work is the retrieval benchmark and separate temporary Docker test-generation smoke, not three
  successful repair workflows. No run-by-run live-provider repeatability benchmark exists.
- The test planner deliberately does not infer expected behavior from arbitrary prose. It supports
  only its documented recipes and direct FastAPI route detection; APIRouter/include_router and
  arbitrary generated tests remain unsupported. Static AST summaries are bounded and may report
  parse errors for files outside configured limits or with unsupported encoding/syntax.
- OmniRoute's exact-model allowlist is a local guardrail, not proof of upstream free status. An
  operator must configure provider accounts and prevent paid fallback routes in the gateway, then
  verify applicable upstream terms before enabling it.

Latest branch/worktree inspection showed `feature/rag-v1` and numerous pre-existing uncommitted
PathGuard files. They were preserved. No TaskFlow or demo application source was modified in this
update.

## OpenRouter-only completion attempt — 2026-12-23

### OpenRouter provider

- Selected `recursive/flint-v1.1:free` as the configured example model. The public OpenRouter model
  catalog currently lists it with prompt and completion price `0`, marks `response_format` as
  supported, and describes it as a coding-agent model
  ([OpenRouter model catalog](https://openrouter.ai/api/v1/models)). This confirms catalog-level
  listing and declared capabilities only; it does not confirm account access or a successful
  response for this installation.
- The local process check after loading `.env` found `OPENROUTER_API_KEY` absent and
  `OPENROUTER_MODEL` absent; remote repair was disabled. No authenticated health check or generation
  request was sent. The credential included in chat was not copied into project files or a command.
  Consequently authentication, account-specific availability, actual response generation, latency,
  provider tokens, and provider-reported cost remain **BLOCKED / NOT VERIFIED**. No OpenRouter call
  was made in this run; no OpenRouter tokens were consumed and no OpenRouter cost was incurred.
- Updated `.env.example` to select OpenRouter and the catalog-listed `:free` model while leaving
  remote repair disabled and the key blank. Existing adapter controls remain in place: exact `:free`
  model requirement, JSON response format, `allow_fallbacks=false`, data-collection denial, no
  LiteLLM retries, per-job call/token/timeout caps, nonzero-cost rejection, and unknown cost remains
  unknown. Adapter accounting now counts failed attempts and classifies authentication, rate limit,
  timeout, connectivity, provider, malformed-response, token-limit, and cost failures without
  retaining provider exception text. Offline adapter tests passed; these do not establish a live
  provider connection.

### Automatic tests, HTTP, MCP, and ZIP persistence

- Re-ran `scripts/smoke_test_planning.py` in Docker. The Hypothesis property failed on the genuine
  minimized example `values=[0, 0]` for a duplicate-dropping sort function. The existing-test recipe
  failed because a status-only update reset the title. Schemathesis passed the selected FastAPI
  operation. Docker networking was disabled. Failure output and failed-event details are saved in
  `evals/test_planning_multi_project_results.json`.
- The HTTP upload persistence regression test uploads a ZIP, reopens `JobStore` from the same SQLite
  database, then successfully reads snapshot metadata and analyzes the persisted repository. This
  run did not reproduce a ZIP-storage failure. No original error trace was present in the checkout,
  so the cause of the previously reported error cannot be determined; the restart regression passes
  in the current environment.
- Focused HTTP and MCP checks: **17 passed in 5.21 s** (`tests/test_api_http.py`,
  `tests/test_rag_agent_mcp.py`, and `tests/test_sandbox_mcp.py`). OpenAPI was regenerated at
  `docs/openapi.json`.
- Latest complete suite after these changes: **188 passed, 2 skipped in 43.14 s**. The two skips
  remain Windows symlink-creation limitations. `pip check` reported no broken requirements.

### End-to-end repair status and final readiness

- **TaskFlow live repair: BLOCKED.** No OpenRouter request was possible without the key/model in the
  local environment. Therefore no real candidate was generated, no new policy decision was made on
  a provider-produced diff, and no post-patch reproduction/regression run occurred. TaskFlow was not
  modified.
- **Two additional live repository repairs: BLOCKED / NOT RUN** for the same missing local provider
  configuration. The three-project Docker planning smoke and three-project retrieval evaluation
  are not repair runs. No live incorrect-patch or protected-test patch was generated; their
  rejection is covered only by existing policy tests, not by a provider-produced candidate.
- Existing synthetic Docker planner evidence does not satisfy the required three-repository
  provider-backed end-to-end criterion. Token consumption, latency, and cost for live repairs are
  therefore unavailable. Cost is not inferred as zero from missing metadata.
- The backend remains **not complete against the requested live acceptance criteria**. It is not
  ready to claim final backend completion or successful repair readiness for frontend development.
  To unblock: place the OpenRouter key in the ignored local `.env`, retain the exact free model
  setting, confirm authenticated access/remote repair opt-in locally, then run one minimal request
  followed by the bounded TaskFlow and two additional repository jobs. Do not enable paid fallback.

Files changed in this completion attempt: `agent/openrouter_client.py`, `agent/llm.py`,
`api/service.py`, `.env.example`, `README.md`, `tests/test_openrouter_client.py`,
`tests/test_api_http.py`, `scripts/smoke_test_planning.py`, `evals/test_planning_multi_project_results.json`,
`docs/openapi.json`, and this report. No target repository source was modified. Existing uncommitted
work remains preserved; no commit, push, merge, or branch switch was made.

## Latest live OpenRouter validation — 2026-12-23

This section supersedes the OpenRouter status above. The key was loaded from the ignored local
`.env`; its value is intentionally not recorded. Local settings selected OpenRouter, enabled the
administrator remote-repair gate, kept free-only mode on, retained the three-call per-job ceiling,
and kept `data_collection=deny` and `allow_fallbacks=false`. The local API token was made valid for
the loopback HTTP smoke run. The API process was stopped after checks.

### Model and connectivity

- OpenRouter's live public catalog listed `recursive/flint-v1.1:free` with prompt and completion
  prices `0`, and `response_format` support. It also marks its reasoning as mandatory. The model
  remains selected. A minimal request through the existing LiteLLM adapter returned valid JSON
  `{"ok":true}` with **16 prompt / 25 completion tokens**, **6,497 ms**, and reported cost **$0.00**.
  Two later minimal adapter requests also returned valid JSON: **16 / 25 tokens, 4,899 ms, $0.00**
  and **16 / 25 tokens, 2,154 ms, $0.00**. One direct OpenRouter diagnostic returned valid JSON
  with **17 / 25 tokens**, 18 reasoning tokens, and reported cost **$0.00**. These establish
  successful authentication, actual generation, JSON output, and catalog-declared free pricing.
- The adapter keeps strict JSON parsing, free-model-only selection, `allow_fallbacks=false`, and
  data collection denied. No paid route was requested. The alternative `particle-ai/particle-1:free`
  was listed at zero input/output price and supports response formats, but a direct request under
  the retained privacy rule returned HTTP 404: “No endpoints found matching your data policy (Free
  model training).” No request policy was relaxed. A separate malformed reasoning-options diagnostic
  returned HTTP 400 because both `reasoning.effort` and `reasoning.max_tokens` were supplied; that
  conflict was corrected to use only `reasoning.max_tokens`.

### TaskFlow HTTP repair execution

- Uploaded TaskFlow as an immutable ZIP snapshot through the live HTTP API, analyzed **15 Python
  files / 4 test files**, and selected `tests/test_update_task.py::test_update_only_status` from
  natural-language bug text. The API ran that reproduction inside Docker and confirmed the original
  failure: **0 passed / 1 failed**. RAG reports `hybrid` retrieval. The original tree digest before
  and after every recorded TaskFlow attempt was identical:
  `cdbf7e34157b912b007f7a5bfeee8037c7cae9cce691827c13a66e8811aad095`.
- Six bounded TaskFlow repair jobs were attempted, each with one provider call (below the 3-call
  per-job cap). None returned a candidate diff. The first two produced no usable response with
  token/cost metadata unavailable. Three later responses exhausted the 3,000 completion-token cap
  with empty content; three recorded **2,975 prompt / 3,000 completion tokens** and **$0.00** each.
  A sixth compact-context attempt used an estimated 1,716 prompt tokens, failed in the provider
  call, and returned no provider usage/cost. Exact call details are retained in:
  `evals/live_openrouter_taskflow.json`, `evals/live_openrouter_taskflow_retry.json`,
  `evals/live_openrouter_taskflow_final.json`,
  `evals/live_openrouter_taskflow_reasoning_low.json`,
  `evals/live_openrouter_taskflow_reasoning_cap.json`, and
  `evals/live_openrouter_taskflow_compact_context.json`.
- The evidence points to mandatory Flint reasoning consuming the full output cap for the longer
  patch prompt: the model catalog marks reasoning mandatory, and empty responses reported exactly
  3,000 completion tokens. A low-effort setting did not fix it. A reasoning-token cap fixed the
  small direct request, but the full TaskFlow prompt still exhausted the cap. A compact 1,800-token
  RAG context then failed as a provider error. No candidate passed through policy, so no after-patch
  reproduction or regression run occurred. These are genuine integration failures, not successful
  repairs.
- Across completed requests, PathGuard recorded three successful minimal adapter calls and four
  small/direct catalog diagnostics; TaskFlow attempted six one-call repairs. Known successful
  inference usage totals **65 prompt and 100 completion tokens** for minimal checks, plus **8,925
  prompt and 9,000 completion tokens** from the three recorded empty TaskFlow outputs. Thus **8,990
  prompt and 9,100 completion tokens are known**. Other failed attempts did not return usage, so
  their tokens and costs are **unknown**. Known reported costs were **$0.00**; this report does not
  infer zero cost where metadata is missing. No 429/quota-exhaustion response was observed.

### Remaining acceptance blockers and final checks

- No provider-generated patch was returned; the live repair and independent post-patch Docker
  verification did not complete. Do not report the backend as fully working.
- No two additional supported bug repositories are available in `target_repos`: the only other
  entry is `demo`, which contains a test file but no application source. No two extra repair jobs
  were run. Synthetic Docker planner tests are separate and do not count as repository repairs.
- The user was asked whether to permit free providers that may use prompts for training after the
  explicit OpenRouter `data_collection=deny` error for Particle. No training allowance was enabled.
- The Windows Docker capability path was corrected to resolve `docker.exe`; live `/v1/capabilities`
  returned HTTP 200 with `repair_providers=["openrouter"]`, Docker daemon true, and runner image
  true. Focused HTTP/MCP/provider/planner checks passed (**35 passed**). ZIP snapshot persistence
  across SQLite-store restart passed. The Docker Hypothesis/Schemathesis planning smoke again
  produced its expected failures and pass, with minimized counterexample and failure evidence.
- Final full backend suite: **190 passed, 2 skipped in 20.76 s**. The skips are the existing Windows
  symlink limitations. `pip check` passed. `git diff --check` had no whitespace errors; only
  Windows line-ending notices appeared. The working branch remains `feature/rag-v1`.
- Final readiness: **not ready to claim backend acceptance or frontend handoff** because no
  provider-generated candidate passed PathGuard policy and Docker verification, and two additional
  repository repairs were not completed. No original target repository was changed; there were no
  commits, pushes, merges, or branch switches.

## Patch-generation follow-up — 2026-12-23

This follow-up records the focused work requested after the six Flint repair attempts.

### Model catalog and live probe

- Refetched OpenRouter's public model catalog. It currently lists `z-ai/glm-5.3:free` at zero
  prompt/completion pricing and advertises `response_format` and `structured_outputs`. Its catalog
  description targets software engineering, but it is a reasoning model. The catalog listing alone
  does not prove that the user's privacy routing permits a live route.
- Made one 45-second minimal JSON probe to `z-ai/glm-5.3:free` through the existing LiteLLM adapter,
  retaining `data_collection=deny`, `allow_fallbacks=false`, and free-only model pinning. OpenRouter
  returned HTTP 429 (`rate_limited`) after 1,878 ms. No response tokens, finish reason, or cost were
  returned. Per the request to stop on quota exhaustion, no further model was probed and no repair
  request was sent. The `.env` configured model was not changed.
- Consequently there is no verified currently usable model selection. Flint remains configured but
  is not accepted as working: prior requests exhausted or failed to produce a patch. `Particle-1`
  remains unavailable under the unchanged `data_collection=deny` policy based on the prior HTTP 404.

### Patch-generation correction

- Inspection found that `RAGBugFixWorkflow` supplied the bug report and RAG context but omitted the
  source text of the failing reproduction test from the model request. This left the patch model
  without the actual failing assertion. The request now includes a compact bug description, expected
  behavior, relevant errors, bounded retrieved source context, and the exact reproduction file and
  source. The safety instruction remains explicit that repository/test text is untrusted, and the
  response remains strict JSON with a unified diff in its patch field.
- Proposal parsing now rejects non-diffs, Markdown-wrapped output, and ambiguous/malformed hunk
  bodies after the existing count normalization. Existing policy and independent Docker verification
  remain the authority for file restrictions and candidate acceptance.
- OpenRouter call records now preserve finish reason and reasoning token counts when the provider
  returns them; API usage summaries expose these fields. No provider response was available in the
  latest 429 probe, so those values are unknown for it.

### Verification and blockers

- Focused workflow, adapter, and API service tests: **36 passed**.
- Full-suite attempt under the repository `.venv` (Python 3.12) stopped during collection because
  FastAPI is absent. The global Python 3.11 environment also stopped during collection: its installed
  FastAPI 0.115.0 is incompatible with Starlette 1.10.0, and LiteLLM is absent. Therefore the prior
  **190 passed, 2 skipped** baseline remains historical evidence, not a fresh full-suite result for
  these changes.
- No live patch was generated; policy, patched reproduction, regression, and independent Docker
  verification therefore did not run in this follow-up. No second or third repository was attempted.
  TaskFlow was not modified.
- Readiness remains **blocked** by OpenRouter's 429 response and the incomplete local test
  environments. Do not treat the backend as ready for frontend handoff based on this run.

## Groq migration and offline validation — 2026-12-23

OpenRouter has been removed from active runtime/configuration. Earlier OpenRouter reports and
`evals/live_openrouter_*.json` evidence remain unchanged as requested. The local `.env` now selects
Groq and its OpenRouter variables were removed; the existing Groq key value was kept private. No
Groq inference request has been sent in this phase.

### Provider implementation

- Added `agent/groq_client.py` using the existing LiteLLM dependency and direct endpoint
  `https://api.groq.com/openai/v1`. It accepts only `qwen/qwen3.8-27b` and
  `openai/gpt-oss-120b`, requests JSON object output, uses bounded reasoning effort, meters token
  budgets, records reasoning tokens and finish reason, paces requests, honors short `Retry-After`
  delays at most once, and classifies long/daily limit responses as `quota_exhausted`.
- Groq repair requires all existing external-repair opt-ins plus explicit
  `GROQ_FREE_PLAN_CONFIRMED=true` and `GROQ_DATA_CONTROLS_CONFIRMED=true`. Both settings remain
  false locally because account billing tier and data-control settings have not been confirmed.
  This prevents model inference until the operator verifies them. Groq has no fallback route.
- Removed the active OpenRouter adapter, test module, and HTTP repair script. Removed active
  OpenRouter settings, API provider literals/routing, environment sample entries, and README
  setup instructions. OpenAPI was regenerated. LiteLLM remains because Groq and the existing
  mini-swe integration use it; no OpenRouter-exclusive dependency remained.

### Current Groq facts and access check

- Groq's current model docs list Qwen 3.8 27B as a **preview** coding/reasoning model with JSON
  object/schema support, and GPT-OSS-120B as a **production** open-weight model with coding and JSON
  support. The docs publish nonzero per-token prices for both models; therefore use is allowed here
  only on a confirmed Free tier account without paid billing. The Free Plan Limits table currently
  lists 10 RPM, 100 RPD, 8K TPM, and 200K TPD for each candidate. The account-specific limits page
  is not available from the unauthenticated public docs.
- An authenticated, non-inference `GET /openai/v1/models` request returned HTTP 200 in 674 ms and
  listed both candidate models. The response did not include account-specific rate-limit headers.
  No model request or repository content was sent.
- Groq docs say inference inputs/outputs are not retained by default, but may be temporarily logged
  for reliability or abuse monitoring for up to 30 days unless the account opts out through Data
  Controls. Account-specific settings were not accessible during this run. Private repository
  inference remains blocked pending operator confirmation.

### Offline validation

- Restored only the project `.venv` (Python 3.12) from declared extras: `dev`, `rag`, `rag-model`,
  `testgen`, `api`, `mini-agent`, and `omniroute`. No global Python packages were changed.
- `pip check`: **no broken requirements found**.
- Focused Groq, API, RAG workflow, and HTTP tests: **41 passed** during the final focused run.
- Full backend suite: **190 passed, 2 skipped in 32.31 s**. Both skips are the existing Windows
  symlink-permission cases.
- The previous Python 3.12 collection failure is resolved. No target repository was changed.

### Outstanding live acceptance

- No two-model repair comparison or three-repository repair was run. Although the Groq key is
  present, neither free-tier/no-billing status nor the account Data Controls setting is confirmed.
  The new configuration gates are intentionally false, so live inference is blocked until those
  facts are confirmed. No candidate patch, verification, provider tokens, latency, or cost exists
  to report. The public model-list request is metadata only and is not a repair result.
- Frontend handoff remains **not ready** against the requested live acceptance criteria. The local
  backend is offline-test clean, but provider comparison and real Docker-verified repair remain
  outstanding.

## Final cleanup and GitHub preparation — 2026-12-23

- Removed active OpenRouter code/configuration and obsolete OpenRouter repair script/tests. Removed
  the separate OmniRoute gateway, setup guide, optional dependency extra and tests because that
  gateway was previously explicitly ruled out. Removed duplicate Gemini endpoint-debug scripts and
  the superseded `PATHGUARD_PROJECT_HANDOFF.md`; this report remains the verification record.
- Updated README installation, architecture, features, API/OpenAPI instructions, testing and Groq
  safeguards; updated `.env.example`, `.gitignore`, API provider types and OpenAPI. Local `.env`
  contains no OpenRouter or OmniRoute settings and is ignored by Git. Local Groq billing/data flags
  remain false.
- Final full tests after provider cleanup and the Gemini account gate: **180 passed, 2 skipped in
  25.18 s**. The reduced count
  reflects removal of the OpenRouter and OmniRoute test modules; replacement Groq tests cover direct
  endpoint configuration, JSON validation, budgets, reasoning usage, bounded retries, quota handling
  and the account safety gates. `pip check` passed.
- Started the actual Uvicorn API locally: `/health` returned 200, authenticated
  `/v1/capabilities` returned 200, and `/openapi.json` returned 200. Docker daemon and
  `pathguard-runner` image were ready. Groq was absent from `repair_providers` because account gates
  are false. A synthetic ZIP snapshot uploaded with HTTP 201 and its isolated Docker test job
  completed with `tests_passed`. No provider inference occurred.
- `git diff --check` remains clean apart from Windows line-ending notices. `.env`, local databases,
  snapshots, uploaded repositories, attempt artifacts and target repositories are not tracked.
  Historical benchmark data remains preserved. The local snapshot/artifact/job store is retained
  because it can contain user data.
- A filesystem safety guard rejected recursive deletion of the root `.venv`, test/build caches and
  local RAG index. These items remain on disk but are ignored by `.gitignore`; target repository
  files were not touched. This limitation applies to local workspace cleanup only and none of those
  generated paths are candidates for staging.
- A credential-pattern scan found no matches in Git history or non-ignored working files. The
  branch remains `feature/rag-v1`; `origin` is the PathGuard GitHub repository. The remote branch
  was absent during the pre-push read-only check. The authorized push publishes this existing local
  branch without force.
- No Groq repair was authorized by the current settings: free-plan/no-billing and data-control
  confirmations are false. No live TaskFlow patch or after-patch Docker result exists. Backend
  source changes can be committed and pushed, but live repair acceptance and frontend handoff remain
  blocked until those account conditions are verified and the bounded repair succeeds.

## Final frontend integration and offline acceptance

This final pass uses the existing FastAPI contract and the synthetic TaskFlow fixture. Live
provider inference was disabled for the run. Offline functionality is ready for local use.

- Branch: `feature/rag-v1`, fetched frontend baseline `00dcc398ee7ddca4c07e8f347d387183ce131d98`.
- Python environment: `pip check` passed; full backend suite **180 passed, 2 skipped**.
  The skips require symlink creation rights on Windows (core security and RAG ingestion).
- Frontend: npm clean install, typecheck, lint, Vitest **8 passed**, demo and API-mode production
  builds passed. The test-only jsdom dependency was upgraded from 20 to 28.1.0, resolving
  parse5 8.1.1 and advisory [GHSA-wp8c-jm64-5g84](https://github.com/advisories/GHSA-wp8c-jm64-5g84).
  Both npm audit and npm audit --omit=dev report zero vulnerabilities. Node 22.12 remains supported.
- Real Chrome browser with direct file input: ZIP upload, analysis, planning, explicit
  reproduction review, job submission, polling, patch and test evidence, and artifact downloads
  passed. The 1440px desktop and 390px mobile layouts were captured from the local workbench;
  mobile document width was 390px. The independent demo rendered successfully.
- Real Docker daemon 29.2.0 and existing pathguard-runner image were available.
  The browser job `job_13dc98869db34bc0a8d528a2de4b9eb3` returned `completed`,
  `verdict=verified`, `verified=true`, and all four verification flags true. The browser
  URL and the API reported the same job ID.
- The two separate baseline reproduction runs each failed one assertion; the patched
  reproduction passed one test; the baseline suite passed its six regressions; the patched
  suite passed all seven tests (six regressions and the reproduction). The fixture source and
  regression tests remain unchanged. The disposable ZIP includes application and regression
  source; the checked-in reproduction is supplied separately.
- Real artifact downloads were opened, parsed and checked against the API SHA-256 values:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| Candidate patch | 657 | `7e7a4b3dc7eeb588f07a1ced6e9f9e857b648c0cd6a1567e76257a73bdc3fb27` |
| Report | 16543 | `5c9154179e5d27564731190aee95164318833ff79af20b0e33fe5c7615e8d33d` |
| Manifest | 7435 | `9a341dd00dfe34ae94634500443faedccfa25aef1f03dfa72c140960a1f72626` |

- Browser test-only job `job_a6273a3df6584580a96fd4cf9c710c3a` returned `tests_failed`
  for the intentional reproduction. Browser cancellation job
  `job_0af347c3cda24f01aee68074045b3e10` reached `cancelled`. Browser protected-test
  patch job `job_4f24c3850e4f47d6aab4fbc6c22ffbca` returned `policy_rejected` and
  `verified=false`.
- Public GitHub discovery returned 16 repositories for Pallets. A browser import of
  `pallets/flask` returned 201 and displayed analysis of snapshot
  `snap_fc34889abd2049fcb0391851db2c7bc3` with 235 files.
- The unavailable-backend test used a local proxy targeting an unused port and displayed
  Backend offline with a retry control. The browser bundle built in API mode did not contain
  the configured operator token. The token remains server-side and the .env is ignored.
- No Groq inference requests were made. Live model-generated repair remains unverified.
  The successful TaskFlow result is supplied-patch verification, using the reviewed fixture diff.
  The frontend is local-only and stores job/snapshot IDs in browser storage because the backend
  has no listing endpoints. Test planning is conservative and may require a supplied reproduction.

Screenshots: [planning](docs/screenshots/taskflow-planning.png),
[verified patch](docs/screenshots/taskflow-verified.png), and
[mobile verification](docs/screenshots/taskflow-mobile.png).
See [architecture](docs/architecture.md) and [frontend setup](frontend/README.md).
