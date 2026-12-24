# PathGuard Repair Workbench

The frontend opens a labeled TaskFlow demo. Use the repair pipeline to jump to evidence, switch between split and unified diffs, filter execution logs by stage, and copy or download the sample patch.

```sh
npm ci
npm run dev
```

Run from `frontend/` with Node.js 22.12 or newer. Vite prints the local URL. Use `npm run build` for the static production bundle and `npm run preview` to serve it locally. A static deployment must route direct navigation to client-side paths such as `/jobs/<id>` back to `index.html`.

```sh
npm run typecheck
npm test
```

## Backend integration

The current frontend runs on bundled fixture data. It makes no PathGuard or model-provider requests. The checked-in [OpenAPI document](../docs/openapi.json), [HTTP implementation](../api/app.py), and [request models](../api/models.py) describe the backend reviewed for this handoff.

| Workflow                              | Frontend coverage                                                             | FastAPI connection                                                                                                                                                                                                            |
| ------------------------------------- | ----------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Check backend readiness               | Settings displays demo data source and live repair availability               | Read `GET /health` and `GET /v1/capabilities`. Use `docker_daemon`, `runner_image`, and `repair_available` to guide actions.                                                                                                  |
| Import and inspect repositories       | Demo repository list and detail                                               | Use ZIP upload `POST /v1/snapshots/zip` (multipart field `file`) or discover public GitHub repositories by user and import with `POST /v1/snapshots/github`. Read the snapshot and its `/analysis` by ID.                     |
| Plan and run tests                    | Demo reproduction and regression evidence                                     | Send the bug description and optional expected behavior to `POST /v1/snapshots/{snapshot_id}/test-plans`. Surface the bounded pytest, Hypothesis or Schemathesis plan and its `needs_input` state.                            |
| Submit, track or cancel jobs          | Demo job list and completed or not-started views                              | Submit `test`, `verify` or `repair` via `POST /v1/jobs`. Poll `GET /v1/jobs/{job_id}`; use `POST /v1/jobs/{job_id}/cancel` for cancellation and continue polling until terminal.                                              |
| Review code and verification evidence | Fixture diff, copy and download, checks, retrieved files, stage-filtered logs | Map job status, verdict, result, and nullable check outcomes. Download `candidate_patch`, `report`, or `manifest` when present via the job artifact endpoint. Render retrieved evidence only when the job result supplies it. |
| Manage snapshots and history          | Demo navigation                                                               | The API can delete snapshots by ID. It has no job or snapshot list endpoint. Track IDs created by the current client or provide manual lookup while retaining per-ID access.                                                  |

Start with `src/lib/pathguard/client.ts` and the read interface in `src/lib/pathguard/types.ts`. Add an HTTP adapter and extend the interface for import, planning, submission, and cancellation. Keep the fixture selectable independently. Start with ZIP → plan → test or supplied-patch verification, then wire provider-backed repair using the backend capability and existing opt-in rules.

Keep the FastAPI operator token on the server side. For a local run, use a loopback-only development proxy with the token read from its process environment. Keep the Groq key in the FastAPI environment. Never put either key in a `VITE_*` variable, the browser bundle, or Git. Use a server-side authenticated gateway if the frontend will have remote users.

The backend is authoritative for verification. Show `verified` only when the backend returns it, preserve nullable checks as pending or unrun, and distinguish test reproduction from successful repair.
