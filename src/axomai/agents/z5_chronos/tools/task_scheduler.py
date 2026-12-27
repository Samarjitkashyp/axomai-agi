"""
Z5 Chronos - Autonomous Task Scheduler & Recurring Workflow Engine.
Schedules, tracks, and triggers background jobs (cron, intervals, one-shot)
with persistent state in local storage.
"""

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Any, List, Optional
from axomai.config import settings

logger = logging.getLogger(__name__)

class TaskScheduler:
    """Enterprise workflow scheduler and background task registry."""

    def __init__(self):
        self.jobs_file = settings.STORAGE_DIR / "chronos_jobs.json"
        self.jobs_file.parent.mkdir(parents=True, exist_ok=True)
        self._stop_event = threading.Event()
        self._daemon_thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._executor: Optional[Callable[[Dict[str, Any]], str]] = None
        if not self.jobs_file.exists():
            self._init_default_jobs()

    def set_executor(self, executor_fn: Optional[Callable[[Dict[str, Any]], str]]) -> None:
        """Registers a callback that executes a job's action via MasterOrchestrator."""
        self._executor = executor_fn

    def _init_default_jobs(self):
        default_jobs = [
            {
                "job_id": "job_morning_briefing",
                "title": "Daily Executive Market & Sales Briefing",
                "cron_expression": "0 8 * * *",
                "schedule_human": "Every day at 8:00 AM",
                "target_agent": "Tri-Agent Swarm",
                "action": "Compile internal sales and live competitor pricing into PDF dossier",
                "status": "ACTIVE",
                "last_run": (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(),
                "next_run": (datetime.now(timezone.utc) + timedelta(hours=7)).isoformat()
            },
            {
                "job_id": "job_price_monitor",
                "title": "Competitor Price & Market Share Pulse",
                "cron_expression": "0 */4 * * *",
                "schedule_human": "Every 4 hours",
                "target_agent": "Z2 Bravo",
                "action": "Crawl live web for EV scooters and AI chip market price variances",
                "status": "ACTIVE",
                "last_run": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                "next_run": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
            },
            {
                "job_id": "job_db_integrity",
                "title": "Database Anomaly & Schema Integrity Audit",
                "cron_expression": "0 0 * * 0",
                "schedule_human": "Every Sunday at Midnight",
                "target_agent": "Z3 Echo",
                "action": "Scan relational warehouse for negative balances and orphaned rows",
                "status": "ACTIVE",
                "last_run": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
                "next_run": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
            }
        ]
        self._save_jobs(default_jobs)

    def _load_jobs(self) -> List[Dict[str, Any]]:
        try:
            if self.jobs_file.exists():
                with open(self.jobs_file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return []

    def _save_jobs(self, jobs: List[Dict[str, Any]]):
        try:
            with open(self.jobs_file, "w", encoding="utf-8") as f:
                json.dump(jobs, f, indent=2)
        except Exception:
            pass

    def list_jobs(self) -> List[Dict[str, Any]]:
        return self._load_jobs()

    def add_job(
        self,
        title: str,
        schedule_human: str,
        target_agent: str,
        action: str,
        cron_expression: str = "0 9 * * *",
    ) -> Dict[str, Any]:
        jobs = self._load_jobs()
        new_job = {
            "job_id": f"job_{uuid.uuid4().hex[:8]}",
            "title": title,
            "cron_expression": cron_expression,
            "schedule_human": schedule_human,
            "target_agent": target_agent,
            "action": action,
            "status": "ACTIVE",
            "last_run": "Never",
            "next_run": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        }
        jobs.append(new_job)
        self._save_jobs(jobs)
        return new_job

    @staticmethod
    def _compute_next_run(cron_expression: str, now: datetime) -> datetime:
        """Computes next run datetime from standard 5-field cron (supports */N min/hr, daily, weekly)."""
        parts = (cron_expression or "").strip().split()
        if len(parts) == 5:
            minute_f, hour_f, _dom, _mon, dow_f = parts
            if minute_f.startswith("*/") and minute_f[2:].isdigit():
                return now + timedelta(minutes=max(1, int(minute_f[2:])))
            if hour_f.startswith("*/") and hour_f[2:].isdigit():
                return now + timedelta(hours=max(1, int(hour_f[2:])))
            if dow_f != "*":
                return now + timedelta(days=7)
        return now + timedelta(hours=24)

    def _execute_job_action(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Runs registered orchestrator executor if present and annotates job metadata."""
        if self._executor is not None:
            try:
                output = self._executor(job) or ""
                job["last_result_preview"] = str(output)[:240]
                job["execution_mode"] = "ORCHESTRATOR_LIVE"
            except Exception as exc:
                job["last_result_preview"] = f"Execution error: {exc}"[:240]
                job["execution_mode"] = "ORCHESTRATOR_ERROR"
        else:
            job["execution_mode"] = "SCHEDULE_UPDATED"
        return job

    def trigger_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        target_job: Optional[Dict[str, Any]] = None
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j["job_id"] == job_id:
                    target_job = dict(j)
                    break
        if target_job is None:
            return None

        target_job = self._execute_job_action(target_job)
        now = datetime.now(timezone.utc)
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j["job_id"] == job_id:
                    exec_mode = target_job.get("execution_mode", "SCHEDULE_UPDATED")
                    j["last_run"] = now.isoformat()
                    j["next_run"] = self._compute_next_run(j.get("cron_expression", ""), now).isoformat()
                    j["status"] = "FAILED" if exec_mode == "ORCHESTRATOR_ERROR" else "COMPLETED_SUCCESSFULLY"
                    j["execution_mode"] = exec_mode
                    if "last_result_preview" in target_job:
                        j["last_result_preview"] = target_job["last_result_preview"]
                    self._save_jobs(jobs)
                    return dict(j)
        return None

    def run_due_jobs(self) -> List[Dict[str, Any]]:
        """Checks active jobs whose next_run <= now, executes them, and updates schedules."""
        now = datetime.now(timezone.utc)
        due_jobs: List[Dict[str, Any]] = []
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j.get("status") not in ("ACTIVE", "COMPLETED_SUCCESSFULLY"):
                    continue
                next_run_str = j.get("next_run")
                if not next_run_str:
                    continue
                try:
                    next_run_dt = datetime.fromisoformat(next_run_str)
                    if next_run_dt.tzinfo is None:
                        next_run_dt = next_run_dt.replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if next_run_dt <= now:
                    due_jobs.append(dict(j))

        if not due_jobs:
            return []

        executed: List[Dict[str, Any]] = []
        for dj in due_jobs:
            executed.append(self._execute_job_action(dj))

        exec_map = {d["job_id"]: d for d in executed}
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j["job_id"] in exec_map:
                    res = exec_map[j["job_id"]]
                    exec_mode = res.get("execution_mode", "SCHEDULE_UPDATED")
                    j["last_run"] = now.isoformat()
                    j["next_run"] = self._compute_next_run(j.get("cron_expression", ""), now).isoformat()
                    j["status"] = "ERROR" if exec_mode == "ORCHESTRATOR_ERROR" else "ACTIVE"
                    j["execution_mode"] = exec_mode
                    if "last_result_preview" in res:
                        j["last_result_preview"] = res["last_result_preview"]
            self._save_jobs(jobs)

        logger.info("Chronos daemon triggered %d due job(s).", len(executed))
        return executed

    def start_background_daemon(self, poll_interval_seconds: int = 60) -> None:
        """Starts the background scheduler daemon thread if not already running."""
        if self._daemon_thread and self._daemon_thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.wait(timeout=max(1, poll_interval_seconds)):
                try:
                    self.run_due_jobs()
                except Exception as exc:
                    logger.warning("Chronos daemon poll error: %s", exc)

        self._daemon_thread = threading.Thread(
            target=_loop,
            name="chronos-scheduler-daemon",
            daemon=True,
        )
        self._daemon_thread.start()

    def stop_background_daemon(self) -> None:
        """Signals the background scheduler daemon thread to stop."""
        self._stop_event.set()
        if self._daemon_thread and self._daemon_thread.is_alive():
            self._daemon_thread.join(timeout=2.0)

task_scheduler = TaskScheduler()

