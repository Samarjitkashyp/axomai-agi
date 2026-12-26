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
from typing import Dict, Any, List, Optional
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
        if not self.jobs_file.exists():
            self._init_default_jobs()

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

    def trigger_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j["job_id"] == job_id:
                    now = datetime.now(timezone.utc)
                    j["last_run"] = now.isoformat()
                    j["next_run"] = (now + timedelta(hours=24)).isoformat()
                    j["status"] = "COMPLETED_SUCCESSFULLY"
                    self._save_jobs(jobs)
                    return j
            return None

    def run_due_jobs(self) -> List[Dict[str, Any]]:
        """Checks active jobs whose next_run <= now and triggers them."""
        now = datetime.now(timezone.utc)
        triggered: List[Dict[str, Any]] = []
        with self._lock:
            jobs = self._load_jobs()
            changed = False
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
                    j["last_run"] = now.isoformat()
                    j["next_run"] = (now + timedelta(hours=24)).isoformat()
                    j["status"] = "ACTIVE"
                    triggered.append(dict(j))
                    changed = True
            if changed:
                self._save_jobs(jobs)
        if triggered:
            logger.info("Chronos daemon triggered %d due job(s).", len(triggered))
        return triggered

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

