# PathGuard Repair Workbench

The frontend keeps a bundled TaskFlow demo and adds a local API mode for importing repositories, planning tests, submitting verification jobs, and reviewing backend evidence. The approved workbench layout is unchanged.

## Install and run the demo

Use Node.js 22.12 or newer from `frontend/`:

```sh
npm ci
npm run dev
```

Without `PATHGUARD_FRONTEND_MODE=api`, the bundled demo stays active and makes no backend or model-provider requests.

## Local API mode

Start FastAPI from the repository root after loading the local `.env` into its process:

```powershell
.\.venv\Scripts\python.exe -c "from dotenv import load_dotenv; load_dotenv(); import uvicorn; uvicorn.run('api.app:app', host='127.0.0.1', port=8765)"
```

In a second PowerShell window, run from `frontend/`. The operator token is passed only to the Vite server process; it is not a `VITE_*` variable and is not bundled into browser code.

```powershell
$line = Get-Content ..\.env | Where-Object { $_ -match '^PATHGUARD_API_TOKEN=' } | Select-Object -First 1
if (-not $line) { throw 'PATHGUARD_API_TOKEN is absent from local .env' }
$env:PATHGUARD_API_TOKEN = $line.Substring($line.IndexOf('=') + 1).Trim().Trim('"').Trim("'")
$env:PATHGUARD_FRONTEND_MODE = 'api'
npm run dev -- --host 127.0.0.1
```

The same-origin `/api` proxy forwards to `http://127.0.0.1:8765` and adds the bearer token on the server side. `PATHGUARD_API_URL` can override the backend address. API mode supports readiness, ZIP upload, public GitHub discovery/import, analysis, test planning, test jobs, supplied-diff verification, job lookup/polling/cancellation, and patch/report/manifest downloads. Provider repair remains gated by the backend’s administrator settings and per-job opt-in. The UI marks a job verified only when FastAPI returns `verified: true`.

The API has no snapshot or job listing endpoint. Imported snapshots and jobs created by the current browser are tracked in local storage, and the jobs page also accepts a job ID for lookup. Follow the [TaskFlow walkthrough](../README.md#reproduce-the-taskflow-verification) to verify the reviewed patch against a disposable ZIP with a separately supplied reproduction. The independent regression suite must remain clean on the original snapshot.

## Checks and production build

```sh
npm run typecheck
npm run lint
npm test
npm run build
npm run preview
```

A static deployment must route direct navigation such as `/jobs/<id>` back to `index.html`. Do not expose the FastAPI operator token or model-provider credentials to browser code. Remote deployments need an authenticated server-side gateway rather than this local development proxy.
