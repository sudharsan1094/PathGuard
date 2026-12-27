# PathGuard architecture

PathGuard's local workbench uses the FastAPI job and artifact API. The independent demo client serves bundled evidence. Repository source is imported into immutable snapshots, and the verifier applies candidate patches only inside disposable Docker workspaces.

## Components

```mermaid
flowchart LR
    Browser["Browser workbench"] --> Client["PathGuard data client"]
    Client -->|Demo mode| Fixture["Bundled synthetic fixture"]
    Client -->|API mode, same origin| Proxy["Vite local proxy"]
    Proxy -->|Server-side bearer token| API["FastAPI /v1"]
    API --> Snap["Immutable snapshot storage"]
    API <--> DB["SQLite job store"]
    API --> Planner["Static repository analysis and test planning"]
    API --> Worker["Job worker"]
    Worker -->|Test or supplied patch| Policy["Patch policy and independent verifier"]
    Worker -. Optional repair .-> RAG["Local RAG: hybrid retrieval"]
    RAG -. Authorized context .-> Groq["Optional Groq adapter"]
    Groq -. Candidate diff .-> Policy
    Policy --> Docker["Network-disabled Docker runner"]
    Worker --> Artifacts["Patch, report, manifest"]
    API --> Artifacts
```

The client boundary is in [frontend/src/lib/pathguard/client.ts](../frontend/src/lib/pathguard/client.ts), the proxy in [frontend/vite.config.ts](../frontend/vite.config.ts), and the routes and worker in [api/app.py](../api/app.py). [api/snapshots.py](../api/snapshots.py) and [api/store.py](../api/store.py) own snapshot and job persistence. [api/planner.py](../api/planner.py) uses static analysis, and [api/service.py](../api/service.py) dispatches test, verification and optional repair. The [Groq adapter](../agent/groq_client.py) and [RAG workflow](../agent/rag_workflow.py) are used only for explicitly authorized provider repair. The verifier uses the existing policy and Docker sandbox.

## Import through verification

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as Local proxy
    participant A as FastAPI
    participant S as Snapshot and job storage
    participant W as Job worker
    participant D as Docker verifier
    B->>P: POST ZIP or public GitHub import
    P->>A: Authenticated snapshot request
    A->>S: Validate and persist snapshot
    A-->>B: Snapshot ID (via proxy)
    B->>A: Analysis and test-plan requests (via proxy)
    A-->>B: Static analysis and reproduction recipe or needs_input
    Note over B: Review plan and supply reviewed diff
    B->>A: POST /v1/jobs mode=verify (via proxy)
    A->>S: Queue job
    A-->>B: Job ID
    W->>S: Claim job and validate snapshot
    W->>W: Validate candidate policy
    W->>D: Reproduce original bug twice
    W->>D: Run original regression suite
    W->>D: Test candidate reproduction and regressions
    W->>S: Persist result and evidence artifacts
    loop Until terminal state
        B->>A: GET job (via proxy)
        A-->>B: State, verdict, nullable checks, verified
    end
    B->>A: GET candidate_patch, report, manifest (via proxy)
    A-->>B: Actual stored artifacts
```

This sequence describes supplied-patch verification with a separately supplied reproduction. Test-only jobs run the selected pytest recipe. Optional provider repair first retrieves relevant code and generates a candidate, then uses independent verification. A cancellation request signals the worker and the browser polls until the job is terminal. Only FastAPI's `verified=true` marks a verified result.
