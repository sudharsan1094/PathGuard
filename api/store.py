from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class JobStore:
    """Small SQLite queue with transactional claims and payload idempotency."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL, request_json TEXT NOT NULL,
                request_digest TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL,
                result_json TEXT, error_code TEXT, created REAL NOT NULL, updated REAL NOT NULL,
                idempotency_key TEXT UNIQUE
            );
            CREATE INDEX IF NOT EXISTS jobs_state_created ON jobs(state, created);
            CREATE TABLE IF NOT EXISTS snapshots (
                id TEXT PRIMARY KEY, path TEXT NOT NULL, digest TEXT NOT NULL,
                source_json TEXT NOT NULL, created REAL NOT NULL
            );
            """)
            # A prior process cannot safely resume an in-flight Docker or provider call.
            db.execute("UPDATE jobs SET state='failed',stage='interrupted',error_code='process_interrupted',updated=? WHERE state='running'",
                       (time.time(),))

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def connection(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    def save_snapshot(self, value: dict) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?)", (
                value["snapshot_id"], value["path"], value["digest"],
                json.dumps(value, sort_keys=True), time.time()))

    def get_snapshot(self, snapshot_id: str) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT source_json FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def delete_snapshot(self, snapshot_id: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM snapshots WHERE id=?", (snapshot_id,))

    def submit(self, snapshot_id: str, request: dict, digest: str,
               idempotency_key: str | None, queue_limit: int) -> tuple[dict, bool]:
        now = time.time()
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if idempotency_key:
                prior = db.execute("SELECT * FROM jobs WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if prior:
                    if prior["request_digest"] != digest:
                        raise ValueError("idempotency_conflict")
                    db.execute("COMMIT")
                    return dict(prior), False
            active = db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]
            if active >= queue_limit:
                db.execute("ROLLBACK")
                raise OverflowError("queue_full")
            job_id = "job_" + uuid.uuid4().hex
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                job_id, snapshot_id, json.dumps(request, sort_keys=True), digest,
                "queued", "queued", None, None, now, now, idempotency_key))
            db.execute("COMMIT")
            return self.get(job_id), True

    def claim(self) -> dict | None:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:
                db.execute("COMMIT")
                return None
            db.execute("UPDATE jobs SET state='running',stage='starting',updated=? WHERE id=? AND state='queued'",
                       (time.time(), row["id"]))
            db.execute("COMMIT")
        return self.get(row["id"])

    def update(self, job_id: str, *, stage: str | None = None, state: str | None = None,
               result: dict | None = None, error_code: str | None = None) -> None:
        fields, args = [], []
        for name, value in (("stage", stage), ("state", state), ("result_json", json.dumps(result) if result is not None else None),
                            ("error_code", error_code)):
            if value is not None:
                fields.append(f"{name}=?"); args.append(value)
        fields.append("updated=?"); args.extend((time.time(), job_id))
        with self.connection() as db:
            db.execute(f"UPDATE jobs SET {','.join(fields)} WHERE id=?", args)

    def get(self, job_id: str) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return None
        value = dict(row)
        value["request"] = json.loads(value.pop("request_json"))
        value["result"] = json.loads(value.pop("result_json")) if value["result_json"] else None
        value.pop("result_json", None)
        return value

    def cancel(self, job_id: str) -> tuple[bool, str]:
        with self.connection() as db:
            row = db.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                return False, "missing"
            if row["state"] in {"completed", "failed", "cancelled"}:
                return True, row["state"]
            if row["state"] == "queued":
                db.execute("UPDATE jobs SET state='cancelled',stage='cancelled',updated=? WHERE id=?",
                           (time.time(), job_id))
                return True, "cancelled"
            return True, "running"
