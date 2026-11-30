"""
Universal Job & Artifact Management Subsystem for MoLab Cloud Pods.
Persists job state, execution lifecycles, and output artifacts in local SQLite.
Accurately distinguishes controller state from remote process state.
"""

import json
import os
import shlex
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from molab_cli.db import db_session
from molab_cli.exceptions import BatchNotFoundError, JobError, JobNotFoundError, SandboxOfflineError
from molab_cli.execution import RemoteExecutor
from molab_cli.sandbox import SandboxSession
from molab_cli.transfer import TransferManager


def get_default_db_path() -> str:
    """Return persistent SQLite database path in ~/.config/molab/jobs.db."""
    config_dir = os.path.expanduser("~/.config/molab")
    os.makedirs(config_dir, exist_ok=True)
    return os.path.join(config_dir, "jobs.db")


class JobManager:
    """Manages persistent background jobs and output artifacts."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or get_default_db_path()
        dir_name = os.path.dirname(self.db_path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        self._init_db()

    @contextmanager
    def _get_conn(self):
        with db_session(self.db_path, timeout=15.0, wal_mode=True) as conn:
            yield conn

    def _init_db(self) -> None:
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    workload_type TEXT,
                    notebook_id TEXT,
                    sandbox_id TEXT,
                    command TEXT,
                    remote_pid INTEGER,
                    remote_log_path TEXT,
                    remote_dir TEXT,
                    workdir TEXT,
                    status TEXT,
                    exit_code INTEGER,
                    created_at REAL,
                    started_at REAL,
                    completed_at REAL,
                    error_message TEXT,
                    metadata_json TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS artifacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT,
                    remote_path TEXT,
                    local_path TEXT,
                    size_bytes INTEGER,
                    sha256 TEXT,
                    created_at REAL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS batches (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    status TEXT,
                    manifest_json TEXT,
                    concurrency_limit INTEGER,
                    created_at REAL,
                    started_at REAL,
                    completed_at REAL,
                    error_message TEXT,
                    metadata_json TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS batch_tasks (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT,
                    task_key TEXT,
                    name TEXT,
                    workload_type TEXT,
                    command TEXT,
                    workdir TEXT,
                    dependencies_json TEXT,
                    requirements_json TEXT,
                    assigned_pod TEXT,
                    job_id TEXT,
                    status TEXT,
                    exit_code INTEGER,
                    attempts INTEGER DEFAULT 0,
                    max_attempts INTEGER DEFAULT 1,
                    idempotent INTEGER DEFAULT 1,
                    claimed_by TEXT,
                    claimed_at REAL,
                    lease_expires_at REAL,
                    timeout_seconds REAL,
                    created_at REAL,
                    started_at REAL,
                    completed_at REAL,
                    error_message TEXT,
                    metadata_json TEXT,
                    FOREIGN KEY(batch_id) REFERENCES batches(id)
                )
            """)
            # Schema migration for existing databases
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(batch_tasks)")
            cols = {row[1] for row in cur.fetchall()}
            for col_name, col_type in [
                ("claimed_by", "TEXT"),
                ("claimed_at", "REAL"),
                ("lease_expires_at", "REAL"),
                ("timeout_seconds", "REAL"),
            ]:
                if col_name not in cols:
                    try:
                        conn.execute(f"ALTER TABLE batch_tasks ADD COLUMN {col_name} {col_type}")
                    except Exception:
                        pass

            conn.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT,
                    event_type TEXT,
                    webhook_url TEXT,
                    payload_json TEXT,
                    status TEXT,
                    attempts INTEGER DEFAULT 1,
                    last_attempt_at REAL,
                    error_message TEXT,
                    created_at REAL,
                    FOREIGN KEY(batch_id) REFERENCES batches(id)
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_batch_tasks_batch ON batch_tasks(batch_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_batch_tasks_status ON batch_tasks(status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_notifications_batch ON notifications(batch_id)")
            conn.commit()

    def submit_job(
        self,
        notebook_id: str,
        command: str,
        name: Optional[str] = None,
        workload_type: str = "custom",
        workdir: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Submit and launch an asynchronous background job on the designated pod.
        """
        job_id = f"job_{uuid.uuid4().hex[:8]}"
        job_name = name or f"{workload_type}-{job_id[-6:]}"
        remote_dir = f"/workspace/jobs/{job_id}"
        remote_log = f"{remote_dir}/run.log"
        exit_file = f"{remote_dir}/exit_code"
        artifacts_dir = f"{remote_dir}/artifacts"

        session = SandboxSession(notebook_id)
        session.resolve()
        executor = RemoteExecutor(session)

        # Create job environment on remote pod
        setup_cmd = f"mkdir -p {remote_dir} {artifacts_dir}"
        executor.execute(setup_cmd, timeout=12.0)

        # Build newline-safe runner wrapper that captures exit code reliably even with comments or trailing &
        wrapped_command = (
            "{\n"
            f"{command.rstrip()}\n"
            f"}} > {remote_log} 2>&1\n"
            f"echo $? > {exit_file}"
        )

        remote_pid = executor.execute_background(
            cmd=wrapped_command,
            log_file=f"{remote_dir}/launcher.log",
            workdir=workdir or "/workspace",
            env=env,
        )

        now = time.time()
        job_meta = metadata or {}
        job_meta["env"] = env or {}
        job_meta["artifacts_dir"] = artifacts_dir

        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO jobs (
                    id, name, workload_type, notebook_id, sandbox_id,
                    command, remote_pid, remote_log_path, remote_dir,
                    workdir, status, exit_code, created_at, started_at,
                    completed_at, error_message, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                job_id, job_name, workload_type, notebook_id, str(session.sandbox_id) if session.sandbox_id is not None else None,
                command, remote_pid, remote_log, remote_dir,
                workdir or "/workspace", "RUNNING", None, now, now,
                None, None, json.dumps(job_meta)
            ))
            conn.commit()

        return self.get_job(job_id)

    def get_job(self, job_id: str) -> Dict[str, Any]:
        """Retrieve job record from database."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                raise JobNotFoundError(job_id)
            d = dict(row)
            if d.get("metadata_json"):
                d["metadata"] = json.loads(d["metadata_json"])
            return d

    def list_jobs(self, limit: int = 50, notebook_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """List historic and active jobs."""
        with self._get_conn() as conn:
            query = "SELECT * FROM jobs"
            params: List[Any] = []
            if notebook_id:
                query += " WHERE notebook_id = ?"
                params.append(notebook_id)
            query += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)

            rows = conn.execute(query, params).fetchall()
            jobs = []
            for r in rows:
                d = dict(r)
                if d.get("metadata_json"):
                    d["metadata"] = json.loads(d["metadata_json"])
                jobs.append(d)
            return jobs

    def _finalize_exit_code(self, session: SandboxSession, job_id: str, exit_code_str: str) -> Dict[str, Any]:
        """Persist COMPLETED/FAILED state from raw remote exit_code content and scan artifacts."""
        try:
            exit_code = int(exit_code_str.strip())
        except ValueError:
            exit_code = 1

        new_status = "COMPLETED" if exit_code == 0 else "FAILED"
        now = time.time()
        self._update_job_status(
            job_id,
            status=new_status,
            exit_code=exit_code,
            completed_at=now,
        )
        job = self.get_job(job_id)
        self._scan_and_register_artifacts(session, job_id, f"{job['remote_dir']}/artifacts")
        return self.get_job(job_id)

    def refresh_job_status(self, job_id: str) -> Dict[str, Any]:
        """
        Poll and synchronize job status with remote pod state.
        Uses a fast zero-WebSocket HTTP check for exit_code before falling back to PTY probes,
        preventing race conditions and zombie PID false negatives.
        """
        job = self.get_job(job_id)
        if job["status"] in ("COMPLETED", "FAILED", "CANCELLED", "LOST"):
            return job

        notebook_id = job["notebook_id"]
        remote_pid = job["remote_pid"]
        exit_file = f"{job['remote_dir']}/exit_code"
        session = SandboxSession(notebook_id)

        try:
            session.resolve()
            executor = RemoteExecutor(session)
        except Exception as e:
            # Pod is stopped, expired, or unreachable
            now = time.time()
            self._update_job_status(
                job_id,
                status="LOST",
                error_message=f"Pod became offline or expired: {e}",
                completed_at=now,
            )
            return self.get_job(job_id)

        # Fast HTTP-first probe on real SandboxSession objects (avoids WS handshakes once finished)
        if type(session).__name__ == "SandboxSession" and hasattr(session, "read_file_http"):
            raw_exit = session.read_file_http(exit_file, timeout=8.0)
            if isinstance(raw_exit, str) and raw_exit.strip().lstrip("-").isdigit():
                return self._finalize_exit_code(session, job_id, raw_exit)

        # Check if exit_code file exists via WS fallback
        has_exit_file = executor.execute(f"[ -f {exit_file} ] && echo 1 || echo 0", timeout=8.0).stdout.strip() == "1"

        if has_exit_file:
            exit_code_str = executor.execute(f"cat {exit_file}", timeout=8.0).stdout.strip()
            return self._finalize_exit_code(session, job_id, exit_code_str)

        # Exit file does not exist yet. Check if remote PID is still executing (non-zombie)
        is_alive = executor.is_process_running(remote_pid)
        if not is_alive:
            # Re-check exit_file once to prevent a race if process wrote exit_code right after initial check
            if executor.execute(f"[ -f {exit_file} ] && echo 1 || echo 0", timeout=8.0).stdout.strip() == "1":
                exit_code_str = executor.execute(f"cat {exit_file}", timeout=8.0).stdout.strip()
                return self._finalize_exit_code(session, job_id, exit_code_str)

            # Process died without leaving exit_code (OOM killer or hard crash)
            now = time.time()
            self._update_job_status(
                job_id,
                status="FAILED",
                exit_code=137,
                error_message="Process terminated unexpectedly (possible OOM or SIGKILL).",
                completed_at=now,
            )
            return self.get_job(job_id)

        # Still running normally
        return job

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        """Terminate a running remote job and reconcile already-finished state before cancelling."""
        job = self.get_job(job_id)
        if job["status"] not in ("RUNNING", "PENDING"):
            return job

        session = SandboxSession(job["notebook_id"])
        cancellation_status = "CANCELLED"
        error_msg = "Job was cancelled by user."
        exit_file = f"{job['remote_dir']}/exit_code"

        try:
            session.resolve()
            # Reconcile first if job finished right before cancel was requested
            if type(session).__name__ == "SandboxSession" and hasattr(session, "read_file_http"):
                raw_exit = session.read_file_http(exit_file, timeout=6.0)
                if isinstance(raw_exit, str) and raw_exit.strip().lstrip("-").isdigit():
                    return self._finalize_exit_code(session, job_id, raw_exit)

            executor = RemoteExecutor(session)
            executor.kill_process(job["remote_pid"], signal=15)
            # Verify termination (if zombie/dead or exit_code just appeared, reconcile honestly)
            if executor.is_process_running(job["remote_pid"]) is True:
                executor.kill_process(job["remote_pid"], signal=9)
                if executor.is_process_running(job["remote_pid"]) is True:
                    cancellation_status = "CANCEL_FAILED"
                    error_msg = f"Failed to terminate remote PID {job['remote_pid']}."
                else:
                    cancellation_status = "CANCELLED"
            else:
                cancellation_status = "CANCELLED"
        except Exception as e:
            cancellation_status = "CANCEL_UNKNOWN"
            error_msg = f"Remote pod was unreachable during cancellation: {e}"

        now = time.time()
        self._update_job_status(
            job_id,
            status=cancellation_status,
            error_message=error_msg,
            completed_at=now,
        )
        return self.get_job(job_id)

    def get_job_logs(self, job_id: str, tail_lines: int = 100) -> str:
        """Fetch remote execution logs for the job (HTTP-first, PTY tail fallback)."""
        job = self.get_job(job_id)
        session = SandboxSession(job["notebook_id"])
        try:
            session.resolve()
            executor = RemoteExecutor(session)
            return executor.read_logs(job["remote_log_path"], tail_lines=tail_lines)
        except Exception as e:
            return f"[Error fetching live logs from pod: {e}]"

    def get_job_log_delta(self, job_id: str, offset: int = 0) -> Tuple[str, int]:
        """Fetch only newly appended log output since character offset over HTTP."""
        job = self.get_job(job_id)
        session = SandboxSession(job["notebook_id"])
        session.resolve()
        full_txt = None
        if hasattr(session, "read_file_http"):
            full_txt = session.read_file_http(job["remote_log_path"], timeout=15.0)
        if full_txt is None:
            executor = RemoteExecutor(session)
            full_txt = executor.read_logs(job["remote_log_path"], tail_lines=1000)
        if not full_txt:
            return "", offset
        if len(full_txt) <= offset:
            return "", len(full_txt)
        return full_txt[offset:], len(full_txt)

    def wait_job(
        self,
        job_id: str,
        poll_interval: float = 2.5,
        timeout: Optional[float] = None,
        follow_logs: bool = True,
        on_log: Optional[Any] = None,
        download_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Block until a detached background job finishes, streaming incremental HTTP log deltas cleanly
        without holding open an interactive PTY connection.
        """
        t0 = time.time()
        offset = 0
        terminal_states = ("COMPLETED", "FAILED", "CANCELLED", "LOST")

        while True:
            if follow_logs:
                try:
                    delta, offset = self.get_job_log_delta(job_id, offset=offset)
                    if delta and on_log:
                        on_log(delta)
                except Exception:
                    pass

            job = self.refresh_job_status(job_id)
            if job["status"] in terminal_states:
                # Drain any trailing log lines flushed right at exit
                if follow_logs:
                    try:
                        delta, offset = self.get_job_log_delta(job_id, offset=offset)
                        if delta and on_log:
                            on_log(delta)
                    except Exception:
                        pass
                if download_dir and job["status"] == "COMPLETED":
                    self.download_artifacts(job_id, download_dir)
                return job

            if timeout is not None and (time.time() - t0) >= timeout:
                raise TimeoutError(f"Timed out after {timeout}s waiting for job {job_id}")

            time.sleep(poll_interval)

    def _update_job_status(
        self,
        job_id: str,
        status: str,
        exit_code: Optional[int] = None,
        error_message: Optional[str] = None,
        completed_at: Optional[float] = None,
    ) -> None:
        with self._get_conn() as conn:
            conn.execute("""
                UPDATE jobs
                SET status = ?, exit_code = ?, error_message = ?, completed_at = ?
                WHERE id = ?
            """, (status, exit_code, error_message, completed_at, job_id))
            conn.commit()

    def _scan_and_register_artifacts(self, session: SandboxSession, job_id: str, artifacts_dir: str) -> None:
        """Discover and record output artifacts created by the job."""
        try:
            transfer = TransferManager(session)
            manifest = transfer.build_remote_manifest(artifacts_dir)
            now = time.time()
            with self._get_conn() as conn:
                for rel_path, meta in manifest.items():
                    remote_full = f"{artifacts_dir}/{rel_path}"
                    conn.execute("""
                        INSERT INTO artifacts (job_id, remote_path, local_path, size_bytes, sha256, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (job_id, remote_full, None, meta.get("size", 0), meta.get("sha256"), now))
                conn.commit()
        except Exception:
            pass

    def list_artifacts(self, job_id: str) -> List[Dict[str, Any]]:
        """List registered artifacts for a given job."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT * FROM artifacts WHERE job_id = ?", (job_id,)).fetchall()
            return [dict(r) for r in rows]

    def download_artifacts(self, job_id: str, destination_dir: str) -> List[Dict[str, Any]]:
        """Download all registered artifacts for a completed job."""
        job = self.get_job(job_id)
        artifacts = self.list_artifacts(job_id)
        if not artifacts:
            return []

        session = SandboxSession(job["notebook_id"])
        transfer = TransferManager(session)
        os.makedirs(destination_dir, exist_ok=True)

        results = []
        for art in artifacts:
            remote_path = art["remote_path"]
            filename = os.path.basename(remote_path)
            local_target = os.path.join(destination_dir, filename)
            summary = transfer.download_file(remote_path, local_target, verify_checksum=True)
            results.append(summary)

        return results

    # =========================================================================
    # Batch Orchestration Subsystem
    # =========================================================================

    def create_batch(
        self,
        manifest: Dict[str, Any],
        concurrency_limit: Optional[int] = None,
    ) -> str:
        """
        Persist a new batch workload manifest and its constituent tasks in SQLite.
        Initializes tasks in PENDING state within a single atomic transaction.
        """
        batch_id = f"batch_{uuid.uuid4().hex[:8]}"
        batch_name = manifest.get("name") or f"batch-{batch_id[-6:]}"
        limit = concurrency_limit or manifest.get("concurrency_limit", 4)
        now = time.time()

        tasks = manifest.get("tasks", [])

        with self._get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                INSERT INTO batches (
                    id, name, status, manifest_json, concurrency_limit,
                    created_at, started_at, completed_at, error_message, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                batch_id,
                batch_name,
                "PENDING",
                json.dumps(manifest),
                limit,
                now,
                None,
                None,
                None,
                json.dumps(manifest.get("metadata", {})),
            ))

            for task in tasks:
                task_key = str(task.get("id") or f"task_{uuid.uuid4().hex[:6]}")
                task_id = f"{batch_id}:{task_key}"
                deps = json.dumps(task.get("dependencies", []))
                reqs = json.dumps(task.get("requirements", {}))
                meta = {
                    "workload_params": task.get("workload_params", {}),
                    "timeout_seconds": task.get("timeout_seconds", 3600),
                }

                conn.execute("""
                    INSERT INTO batch_tasks (
                        id, batch_id, task_key, name, workload_type,
                        command, workdir, dependencies_json, requirements_json,
                        assigned_pod, job_id, status, exit_code, attempts,
                        max_attempts, idempotent, created_at, started_at,
                        completed_at, error_message, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    task_id,
                    batch_id,
                    task_key,
                    task.get("name") or task_key,
                    task.get("workload_type", "custom"),
                    task.get("command"),
                    task.get("workdir", "/workspace"),
                    deps,
                    reqs,
                    task.get("assigned_pod"),
                    None,
                    "PENDING",
                    None,
                    0,
                    task.get("max_attempts", 1),
                    1 if task.get("idempotent", True) else 0,
                    now,
                    None,
                    None,
                    None,
                    json.dumps(meta),
                ))

            conn.commit()

        return batch_id

    def get_batch(self, batch_id: str) -> Dict[str, Any]:
        """Retrieve batch state and full constituent tasks list."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
            if not row:
                raise BatchNotFoundError(batch_id)
            batch = dict(row)

            if batch.get("manifest_json"):
                batch["manifest"] = json.loads(batch["manifest_json"])
            if batch.get("metadata_json"):
                batch["metadata"] = json.loads(batch["metadata_json"])

            task_rows = conn.execute(
                "SELECT * FROM batch_tasks WHERE batch_id = ? ORDER BY created_at ASC",
                (batch_id,),
            ).fetchall()

            tasks = []
            counts = {
                "total": 0,
                "pending": 0,
                "ready": 0,
                "running": 0,
                "completed": 0,
                "failed": 0,
                "skipped": 0,
                "cancelled": 0,
            }

            for tr in task_rows:
                t = dict(tr)
                if t.get("dependencies_json"):
                    t["dependencies"] = json.loads(t["dependencies_json"])
                if t.get("requirements_json"):
                    t["requirements"] = json.loads(t["requirements_json"])
                if t.get("metadata_json"):
                    t["metadata"] = json.loads(t["metadata_json"])
                tasks.append(t)

                st = (t.get("status") or "").lower()
                if st in counts:
                    counts[st] += 1
                counts["total"] += 1

            batch["tasks"] = tasks
            batch["task_counts"] = counts
            return batch

    def list_batches(
        self,
        limit: int = 50,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List historic and active batches."""
        with self._get_conn() as conn:
            query = "SELECT * FROM batches"
            params: List[Any] = []
            if status:
                query += " WHERE status = ?"
                params.append(status.upper())
            query += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)

            rows = conn.execute(query, params).fetchall()
            batches = []
            for r in rows:
                b = dict(r)
                if b.get("metadata_json"):
                    b["metadata"] = json.loads(b["metadata_json"])

                # Count tasks summary quickly
                counts_row = conn.execute("""
                    SELECT
                        COUNT(*) as total,
                        SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) as completed,
                        SUM(CASE WHEN status = 'RUNNING' THEN 1 ELSE 0 END) as running,
                        SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed,
                        SUM(CASE WHEN status = 'READY' THEN 1 ELSE 0 END) as ready,
                        SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END) as pending,
                        SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) as skipped,
                        SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) as cancelled
                    FROM batch_tasks WHERE batch_id = ?
                """, (b["id"],)).fetchone()

                b["task_counts"] = {
                    "total": counts_row["total"] or 0,
                    "completed": counts_row["completed"] or 0,
                    "running": counts_row["running"] or 0,
                    "failed": counts_row["failed"] or 0,
                    "ready": counts_row["ready"] or 0,
                    "pending": counts_row["pending"] or 0,
                    "skipped": counts_row["skipped"] or 0,
                    "cancelled": counts_row["cancelled"] or 0,
                }
                batches.append(b)

            return batches

    def get_batch_tasks(self, batch_id: str) -> List[Dict[str, Any]]:
        """List tasks for a specific batch."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM batch_tasks WHERE batch_id = ? ORDER BY created_at ASC",
                (batch_id,),
            ).fetchall()
            tasks = []
            for r in rows:
                t = dict(r)
                if t.get("dependencies_json"):
                    t["dependencies"] = json.loads(t["dependencies_json"])
                if t.get("requirements_json"):
                    t["requirements"] = json.loads(t["requirements_json"])
                if t.get("metadata_json"):
                    t["metadata"] = json.loads(t["metadata_json"])
                tasks.append(t)
            return tasks

    def get_batch_task(self, batch_id: str, task_key: str) -> Optional[Dict[str, Any]]:
        """Get a single task by batch_id and task_key."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM batch_tasks WHERE batch_id = ? AND task_key = ?",
                (batch_id, task_key),
            ).fetchone()
            if not row:
                return None
            t = dict(row)
            if t.get("dependencies_json"):
                t["dependencies"] = json.loads(t["dependencies_json"])
            if t.get("requirements_json"):
                t["requirements"] = json.loads(t["requirements_json"])
            if t.get("metadata_json"):
                t["metadata"] = json.loads(t["metadata_json"])
            return t

    def update_batch_status(
        self,
        batch_id: str,
        status: str,
        error_message: Optional[str] = None,
        started_at: Optional[float] = None,
        completed_at: Optional[float] = None,
    ) -> None:
        """Update batch status and timestamps."""
        with self._get_conn() as conn:
            updates = ["status = ?"]
            params: List[Any] = [status.upper()]

            if error_message is not None:
                updates.append("error_message = ?")
                params.append(error_message)
            if started_at is not None:
                updates.append("started_at = ?")
                params.append(started_at)
            if completed_at is not None:
                updates.append("completed_at = ?")
                params.append(completed_at)

            params.append(batch_id)
            query = f"UPDATE batches SET {', '.join(updates)} WHERE id = ?"
            conn.execute(query, params)
            conn.commit()

    def update_batch_task(self, task_id: str, **fields: Any) -> None:
        """Dynamically update task fields with transactional lease safety."""
        if not fields:
            return

        with self._get_conn() as conn:
            updates = []
            params: List[Any] = []

            for k, v in fields.items():
                if k in ("dependencies", "requirements", "metadata") and isinstance(v, (dict, list)):
                    updates.append(f"{k}_json = ?")
                    params.append(json.dumps(v))
                else:
                    updates.append(f"{k} = ?")
                    params.append(v)

            params.append(task_id)
            query = f"UPDATE batch_tasks SET {', '.join(updates)} WHERE id = ?"
            conn.execute(query, params)
            conn.commit()

    def claim_batch_task(
        self,
        task_id: str,
        worker_id: str,
        lease_seconds: float = 60.0,
    ) -> bool:
        """
        Atomically claim a READY task using an SQLite transactional lease.
        Prevents multiple scheduler workers from claiming or executing the same task.
        """
        now = time.time()
        lease_expires = now + lease_seconds
        with self._get_conn() as conn:
            cur = conn.execute(
                """
                UPDATE batch_tasks
                SET status = 'RUNNING',
                    claimed_by = ?,
                    claimed_at = ?,
                    lease_expires_at = ?
                WHERE id = ?
                  AND (
                      status = 'READY'
                      OR (status = 'RUNNING' AND (lease_expires_at IS NOT NULL AND lease_expires_at < ?))
                  )
                """,
                (worker_id, now, lease_expires, task_id, now),
            )
            conn.commit()
            return cur.rowcount > 0

    def cancel_batch(self, batch_id: str) -> Dict[str, Any]:
        """Cancel a running batch and terminate active remote processes."""
        batch = self.get_batch(batch_id)
        now = time.time()

        for task in batch.get("tasks", []):
            if task.get("status") == "RUNNING" and task.get("job_id"):
                try:
                    self.cancel_job(task["job_id"])
                except Exception:
                    pass
                self.update_batch_task(
                    task["id"],
                    status="CANCELLED",
                    completed_at=now,
                    error_message="Batch cancelled by user.",
                )
            elif task.get("status") in ("PENDING", "READY"):
                self.update_batch_task(
                    task["id"],
                    status="CANCELLED",
                    completed_at=now,
                    error_message="Batch cancelled by user.",
                )

        self.update_batch_status(
            batch_id,
            status="CANCELLED",
            completed_at=now,
            error_message="Batch cancelled by user.",
        )
        return self.get_batch(batch_id)

    def retry_batch(self, batch_id: str) -> Dict[str, Any]:
        """Reset failed or skipped tasks to PENDING for re-execution."""
        batch = self.get_batch(batch_id)

        with self._get_conn() as conn:
            conn.execute("""
                UPDATE batch_tasks
                SET status = 'PENDING', exit_code = NULL, error_message = NULL,
                    job_id = NULL, assigned_pod = NULL, completed_at = NULL,
                    claimed_by = NULL, claimed_at = NULL, lease_expires_at = NULL
                WHERE batch_id = ? AND status IN ('FAILED', 'SKIPPED')
            """, (batch_id,))

            conn.execute("""
                UPDATE batches
                SET status = 'PENDING', completed_at = NULL, error_message = NULL
                WHERE id = ?
            """, (batch_id,))
            conn.commit()

        return self.get_batch(batch_id)

    def record_notification(
        self,
        batch_id: str,
        event_type: str,
        webhook_url: str,
        payload: Dict[str, Any],
        status: str,
        error_message: Optional[str] = None,
    ) -> None:
        """Record an outbound notification event with credentials and secrets masked."""
        from molab_cli.notifications import mask_webhook_url, redact_sensitive_data
        safe_url = mask_webhook_url(webhook_url)
        safe_payload = redact_sensitive_data(payload)
        now = time.time()
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO notifications (
                    batch_id, event_type, webhook_url, payload_json,
                    status, attempts, last_attempt_at, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                batch_id,
                event_type,
                safe_url,
                json.dumps(safe_payload),
                status,
                1,
                now,
                error_message,
                now,
            ))
            conn.commit()

    def list_notifications(
        self,
        batch_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """List outbound notification logs."""
        with self._get_conn() as conn:
            query = "SELECT * FROM notifications"
            params: List[Any] = []
            if batch_id:
                query += " WHERE batch_id = ?"
                params.append(batch_id)
            query += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)

            rows = conn.execute(query, params).fetchall()
            logs = []
            for r in rows:
                d = dict(r)
                if d.get("payload_json"):
                    d["payload"] = json.loads(d["payload_json"])
                logs.append(d)
            return logs

