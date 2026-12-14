import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Callable, List, Optional, Tuple

import schedule

from .logger import setup_logger
from .memory_store import resolve_tess_home

logger = setup_logger("Scheduler")


class TessScheduler:
    """
    Persistent, thread-safe, strictly idempotent scheduler for TESS.
    Supports recurring daily jobs ('daily') and one-shot reminders ('once').
    Guarantees via SQLite UNIQUE idempotency keys that a slot never executes twice
    across retries or restarts.
    """

    def __init__(
        self,
        brain=None,
        runner: Optional[Callable[[str, str], str]] = None,
        db_path: Optional[str] = None,
    ):
        self.brain = brain
        self.runner = runner
        self._lock = threading.Lock()
        self.scheduler = schedule.Scheduler()
        self.jobs = {}  # name -> {schedule_type, run_at, task, enabled, job_ref}
        self.running = False
        self.thread = None

        if db_path is None:
            db_path = os.path.join(resolve_tess_home(), "scheduler.db")
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)

        self._init_db()
        self._load_schedules()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    name TEXT PRIMARY KEY,
                    schedule_type TEXT NOT NULL,
                    run_at TEXT NOT NULL,
                    task TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS executions (
                    idempotency_key TEXT PRIMARY KEY,
                    job_name TEXT NOT NULL,
                    scheduled_slot TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result TEXT,
                    executed_at TEXT NOT NULL
                )
                """
            )

    def _load_schedules(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name, schedule_type, run_at, task FROM jobs WHERE enabled = 1"
            ).fetchall()
        for row in rows:
            if row["schedule_type"] == "daily":
                self.add_job(row["name"], row["run_at"], row["task"], save=False)
            elif row["schedule_type"] == "once":
                self.jobs[row["name"]] = {
                    "schedule_type": "once",
                    "run_at": row["run_at"],
                    "task": row["task"],
                    "enabled": 1,
                    "job_ref": None,
                }
        if rows:
            logger.info(f"Loaded {len(rows)} saved schedules from SQLite.")

    def _execute_task(self, name: str, task_description: str) -> str:
        if self.runner is not None:
            return str(self.runner(task_description, name))
        if self.brain is not None:
            with self._lock:
                return str(self.brain.generate_command(task_description))
        return f"No runner/brain configured for '{name}'."

    def run_job_idempotent(self, name: str, scheduled_slot: str) -> Tuple[bool, str]:
        """
        Execute job `name` for `scheduled_slot` at most once.
        Returns (executed: bool, message_or_result: str).
        """
        job = self.jobs.get(name)
        if not job:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT name, schedule_type, run_at, task, enabled FROM jobs WHERE name = ?",
                    (name,),
                ).fetchone()
            if not row:
                return False, f"Job '{name}' not found."
            job = dict(row)

        idem_key = f"{name}:{scheduled_slot}"
        now_iso = datetime.now().isoformat()

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO executions
                    (idempotency_key, job_name, scheduled_slot, status, result, executed_at)
                VALUES (?, ?, ?, 'running', '', ?)
                """,
                (idem_key, name, scheduled_slot, now_iso),
            )
            if cur.rowcount == 0:
                return False, f"Skipped duplicate execution for {idem_key}"

        status = "done"
        try:
            result = self._execute_task(name, job["task"])
        except Exception as e:
            status = "failed"
            result = f"Scheduler Error: {e}"
            logger.error(f"Job '{name}' failed: {e}")

        with self._connect() as conn:
            conn.execute(
                "UPDATE executions SET status = ?, result = ? WHERE idempotency_key = ?",
                (status, str(result)[:1000], idem_key),
            )
            if job.get("schedule_type") == "once":
                conn.execute("UPDATE jobs SET enabled = 0 WHERE name = ?", (name,))
                if name in self.jobs:
                    self.jobs[name]["enabled"] = 0

        return True, result

    def add_job(self, name: str, time_str: str, task_description: str, save: bool = True) -> str:
        """Schedule a recurring daily task (HH:MM)."""
        try:
            parts = time_str.split(":")
            hour, minute = int(parts[0]), int(parts[1])
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError("out of range")
            time_norm = f"{hour:02d}:{minute:02d}"
        except Exception:
            return "Invalid time format. Use HH:MM (e.g., 08:00)"

        if name in self.jobs and self.jobs[name].get("job_ref") is not None:
            self.scheduler.cancel_job(self.jobs[name]["job_ref"])

        def job_callback():
            slot = datetime.now().strftime("%Y-%m-%d") + f"T{time_norm}"
            self.run_job_idempotent(name, slot)

        job_ref = self.scheduler.every().day.at(time_norm).do(job_callback)
        self.jobs[name] = {
            "schedule_type": "daily",
            "run_at": time_norm,
            "task": task_description,
            "enabled": 1,
            "job_ref": job_ref,
        }

        if save:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO jobs (name, schedule_type, run_at, task, enabled, created_at)
                    VALUES (?, 'daily', ?, ?, 1, ?)
                    ON CONFLICT(name) DO UPDATE SET
                        schedule_type='daily', run_at=excluded.run_at,
                        task=excluded.task, enabled=1
                    """,
                    (name, time_norm, task_description, datetime.now().isoformat()),
                )

        logger.info(f"Scheduled '{name}' daily at {time_norm}: {task_description}")
        return f"✅ Scheduled '{name}' daily at {time_norm}: \"{task_description}\""

    def add_reminder(self, name: str, run_at_iso: str, task_description: str) -> str:
        """Schedule a one-shot reminder at ISO datetime string (e.g. 2026-12-15T09:00:00)."""
        try:
            dt = datetime.fromisoformat(str(run_at_iso))
            norm_iso = dt.isoformat(timespec="seconds")
        except Exception:
            return "Invalid datetime format. Use ISO format (e.g., 2026-12-15T09:00:00)"

        if name in self.jobs and self.jobs[name].get("job_ref") is not None:
            self.scheduler.cancel_job(self.jobs[name]["job_ref"])

        self.jobs[name] = {
            "schedule_type": "once",
            "run_at": norm_iso,
            "task": task_description,
            "enabled": 1,
            "job_ref": None,
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (name, schedule_type, run_at, task, enabled, created_at)
                VALUES (?, 'once', ?, ?, 1, ?)
                ON CONFLICT(name) DO UPDATE SET
                    schedule_type='once', run_at=excluded.run_at,
                    task=excluded.task, enabled=1
                """,
                (name, norm_iso, task_description, datetime.now().isoformat()),
            )
        return f"✅ Reminder '{name}' set for {norm_iso}: \"{task_description}\""

    def run_due_reminders(self, now: Optional[datetime] = None) -> List[Tuple[str, bool, str]]:
        """Execute all enabled one-shot reminders whose run_at <= now."""
        now_dt = now or datetime.now()
        now_iso = now_dt.isoformat(timespec="seconds")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name, run_at FROM jobs WHERE schedule_type = 'once' AND enabled = 1 AND run_at <= ?",
                (now_iso,),
            ).fetchall()
        results = []
        for row in rows:
            executed, msg = self.run_job_idempotent(row["name"], f"once:{row['run_at']}")
            results.append((row["name"], executed, msg))
        return results

    def run_pending(self, now: Optional[datetime] = None):
        self.scheduler.run_pending()
        return self.run_due_reminders(now=now)

    def remove_job(self, name: str) -> str:
        """Cancel and remove a scheduled job or reminder."""
        if name not in self.jobs:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM jobs WHERE name = ?", (name,))
            if cur.rowcount == 0:
                return f"No schedule named '{name}' found."
            return f"🗑️ Cancelled schedule: {name}"

        job_ref = self.jobs[name].get("job_ref")
        if job_ref is not None:
            self.scheduler.cancel_job(job_ref)
        del self.jobs[name]
        with self._connect() as conn:
            conn.execute("DELETE FROM jobs WHERE name = ?", (name,))
        return f"🗑️ Cancelled schedule: {name}"

    def list_jobs(self) -> str:
        """List all active schedules and reminders."""
        active = {k: v for k, v in self.jobs.items() if v.get("enabled", 1)}
        if not active:
            return "No active schedules."
        lines = ["📋 Active Schedules:"]
        for name, info in active.items():
            lines.append(f"  • {name} ({info['schedule_type']}) → {info['run_at']} → \"{info['task']}\"")
        return "\n".join(lines)

    def list_executions(self, limit: int = 20) -> List[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT idempotency_key, job_name, scheduled_slot, status, result, executed_at FROM executions ORDER BY executed_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def start(self):
        """Start the scheduler background thread."""
        if self.running:
            return
        self.running = True

        def run_loop():
            while self.running:
                self.run_pending()
                time.sleep(30)

        self.thread = threading.Thread(target=run_loop, daemon=True)
        self.thread.start()
        logger.info("Scheduler started.")

    def stop(self):
        """Stop the scheduler cleanly."""
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
