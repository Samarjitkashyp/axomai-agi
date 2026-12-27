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
        self._active_runs: Dict[str, str] = {}
        self._executor: Optional[Callable[[Dict[str, Any]], str]] = None
        if not self.jobs_file.exists():
            self._init_default_jobs()

    def set_executor(self, executor_fn: Optional[Callable[[Dict[str, Any]], str]]) -> None:
        """Registers a callback that executes a job's action via MasterOrchestrator."""
        with self._lock:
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
        with self._lock:
            try:
                if self.jobs_file.exists():
                    with open(self.jobs_file, "r", encoding="utf-8") as f:
                        return json.load(f)
            except Exception as exc:
                logger.warning("Failed to load Chronos jobs from %s: %s", self.jobs_file, exc)
            return []

    def _save_jobs(self, jobs: List[Dict[str, Any]]) -> None:
        try:
            self.jobs_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.jobs_file.with_suffix(".tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(jobs, f, indent=2)
            tmp_path.replace(self.jobs_file)
        except Exception as exc:
            logger.error("Failed to persist Chronos jobs to %s: %s", self.jobs_file, exc)
            raise

    def list_jobs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._load_jobs()

    def add_job(
        self,
        title: str,
        schedule_human: str,
        target_agent: str,
        action: str,
        cron_expression: str = "0 9 * * *",
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        next_run_dt = self._compute_next_run(cron_expression, now)
        with self._lock:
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
                "next_run": next_run_dt.isoformat(),
            }
            jobs.append(new_job)
            self._save_jobs(jobs)
            return new_job

    @staticmethod
    def _parse_cron_field(field: str, min_val: int, max_val: int, wrap_seven_to_zero: bool = False) -> set[int]:
        values: set[int] = set()
        for part in field.split(","):
            part = part.strip()
            if not part:
                raise ValueError(f"Empty cron token in '{field}'")
            step = 1
            if "/" in part:
                base, step_str = part.split("/", 1)
                if not step_str.isdigit() or int(step_str) <= 0:
                    raise ValueError(f"Invalid cron step '{part}'")
                step = int(step_str)
            else:
                base = part
            if base == "*":
                start, end = min_val, max_val
            elif "-" in base:
                s_str, e_str = base.split("-", 1)
                if not (s_str.isdigit() and e_str.isdigit()):
                    raise ValueError(f"Invalid cron range '{part}'")
                start, end = int(s_str), int(e_str)
            elif base.isdigit():
                val = int(base)
                if wrap_seven_to_zero and val == 7:
                    val = 0
                if val < min_val or val > max_val:
                    raise ValueError(f"Cron value {val} out of bounds [{min_val}, {max_val}]")
                values.add(val)
                continue
            else:
                raise ValueError(f"Invalid cron token '{part}'")
            if start < min_val or end > max_val or start > end:
                raise ValueError(f"Cron range [{start}, {end}] out of bounds [{min_val}, {max_val}]")
            for v in range(start, end + 1, step):
                values.add(0 if (wrap_seven_to_zero and v == 7) else v)
        if not values:
            raise ValueError(f"Empty cron field '{field}'")
        return values

    @classmethod
    def _compute_next_run(cls, cron_expression: str, now: datetime) -> datetime:
        """Computes the exact next UTC wall-clock run datetime for a standard 5-field cron expression."""
        parts = (cron_expression or "").strip().split()
        if len(parts) != 5:
            raise ValueError(f"Invalid 5-field cron expression: '{cron_expression}'")
        minutes = cls._parse_cron_field(parts[0], 0, 59)
        hours = cls._parse_cron_field(parts[1], 0, 23)
        doms = cls._parse_cron_field(parts[2], 1, 31)
        months = cls._parse_cron_field(parts[3], 1, 12)
        dows = cls._parse_cron_field(parts[4], 0, 7, wrap_seven_to_zero=True)
        dom_star = parts[2] == "*"
        dow_star = parts[4] == "*"

        base = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
        candidate = base.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = candidate + timedelta(days=366)
        while candidate <= limit:
            if candidate.month not in months:
                # Jump to 1st of next month
                if candidate.month == 12:
                    candidate = candidate.replace(year=candidate.year + 1, month=1, day=1, hour=0, minute=0)
                else:
                    candidate = candidate.replace(month=candidate.month + 1, day=1, hour=0, minute=0)
                continue
            cron_dow = (candidate.weekday() + 1) % 7
            day_match = (
                (candidate.day in doms and cron_dow in dows)
                if (dom_star or dow_star)
                else (candidate.day in doms or cron_dow in dows)
            )
            if not day_match:
                candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if candidate.hour not in hours:
                candidate = (candidate + timedelta(hours=1)).replace(minute=0)
                continue
            if candidate.minute not in minutes:
                candidate = candidate + timedelta(minutes=1)
                continue
            return candidate
        raise ValueError(f"No matching run found within 366 days for cron '{cron_expression}'")

    def _execute_job_action(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Runs registered orchestrator executor if present and annotates job metadata."""
        with self._lock:
            executor = self._executor
        if executor is not None:
            try:
                output = executor(job) or ""
                job["last_result_preview"] = str(output)[:240]
                job["execution_mode"] = "ORCHESTRATOR_LIVE"
            except Exception as exc:
                job["last_result_preview"] = f"Execution error: {exc}"[:240]
                job["execution_mode"] = "ORCHESTRATOR_ERROR"
        else:
            job["execution_mode"] = "SCHEDULE_UPDATED"
        return job

    @staticmethod
    def _is_claim_stale(job: Dict[str, Any], now: datetime, ttl_seconds: int = 3600) -> bool:
        """Returns True if a persisted RUNNING claim is older than ttl_seconds."""
        claimed_at_str = job.get("claimed_at")
        if not claimed_at_str:
            return False
        try:
            claimed_dt = datetime.fromisoformat(claimed_at_str)
            if claimed_dt.tzinfo is None:
                claimed_dt = claimed_dt.replace(tzinfo=timezone.utc)
            return (now - claimed_dt).total_seconds() > ttl_seconds
        except ValueError:
            return False

    def _claim_job_locked(self, job: Dict[str, Any], now: datetime) -> Optional[str]:
        """Atomically claims a job under self._lock; returns run_id or None if already running."""
        job_id = job["job_id"]
        if job_id in self._active_runs:
            return None
        if job.get("status") == "RUNNING" and not self._is_claim_stale(job, now):
            return None
        run_id = uuid.uuid4().hex
        self._active_runs[job_id] = run_id
        job["status"] = "RUNNING"
        job["active_run_id"] = run_id
        job["claimed_at"] = now.isoformat()
        return run_id

    def _release_claim_locked(self, job_id: str, run_id: str) -> None:
        """Releases an in-memory run claim if it still belongs to run_id."""
        if self._active_runs.get(job_id) == run_id:
            self._active_runs.pop(job_id, None)

    def trigger_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        target_job: Optional[Dict[str, Any]] = None
        run_id: Optional[str] = None
        now = datetime.now(timezone.utc)
        with self._lock:
            jobs = self._load_jobs()
            for j in jobs:
                if j["job_id"] == job_id:
                    run_id = self._claim_job_locked(j, now)
                    if run_id is None:
                        return {**j, "skipped_duplicate": True}
                    self._save_jobs(jobs)
                    target_job = dict(j)
                    break
        if target_job is None or run_id is None:
            return None

        try:
            target_job = self._execute_job_action(target_job)
        finally:
            finish_now = datetime.now(timezone.utc)
            with self._lock:
                self._release_claim_locked(job_id, run_id)
                jobs = self._load_jobs()
                for j in jobs:
                    if j["job_id"] == job_id and j.get("active_run_id") == run_id:
                        exec_mode = target_job.get("execution_mode", "SCHEDULE_UPDATED")
                        j["last_run"] = finish_now.isoformat()
                        j["next_run"] = self._compute_next_run(j.get("cron_expression") or "0 9 * * *", finish_now).isoformat()
                        if exec_mode == "ORCHESTRATOR_ERROR":
                            j["status"] = "FAILED"
                        elif exec_mode == "SCHEDULE_UPDATED":
                            j["status"] = "SCHEDULE_UPDATED"
                        else:
                            j["status"] = "COMPLETED_SUCCESSFULLY"
                        j["execution_mode"] = exec_mode
                        j.pop("active_run_id", None)
                        j.pop("claimed_at", None)
                        if "last_result_preview" in target_job:
                            j["last_result_preview"] = target_job["last_result_preview"]
                        self._save_jobs(jobs)
                        return dict(j)
        return None

    def run_due_jobs(self) -> List[Dict[str, Any]]:
        """Checks active jobs whose next_run <= now, claims them atomically, executes them, and updates schedules."""
        now = datetime.now(timezone.utc)
        due_jobs: List[Dict[str, Any]] = []
        claimed_runs: Dict[str, str] = {}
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
                    run_id = self._claim_job_locked(j, now)
                    if run_id is not None:
                        claimed_runs[j["job_id"]] = run_id
                        due_jobs.append(dict(j))
            if due_jobs:
                self._save_jobs(jobs)

        if not due_jobs:
            return []

        executed: List[Dict[str, Any]] = []
        try:
            for dj in due_jobs:
                executed.append(self._execute_job_action(dj))
        finally:
            finish_now = datetime.now(timezone.utc)
            exec_map = {d["job_id"]: d for d in executed}
            with self._lock:
                for jid, rid in claimed_runs.items():
                    self._release_claim_locked(jid, rid)
                jobs = self._load_jobs()
                for j in jobs:
                    jid = j["job_id"]
                    if jid in claimed_runs and j.get("active_run_id") == claimed_runs[jid]:
                        res = exec_map.get(jid)
                        if res is not None:
                            exec_mode = res.get("execution_mode", "SCHEDULE_UPDATED")
                            j["last_run"] = finish_now.isoformat()
                            j["next_run"] = self._compute_next_run(j.get("cron_expression") or "0 9 * * *", finish_now).isoformat()
                            j["status"] = "ERROR" if exec_mode == "ORCHESTRATOR_ERROR" else "ACTIVE"
                            j["execution_mode"] = exec_mode
                            if "last_result_preview" in res:
                                j["last_result_preview"] = res["last_result_preview"]
                        else:
                            j["status"] = "ERROR"
                        j.pop("active_run_id", None)
                        j.pop("claimed_at", None)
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

