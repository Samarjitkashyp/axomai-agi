"""Phase 17 unit tests for API system-health, Chronos scheduler concurrency, and agent audit fixes."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from axomai.api.app import app
from axomai.api.routes import get_db
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler


class TestPhase17AgentsAndAPI(unittest.TestCase):
    """Regression and reliability tests for Phase 17 agents & API audit."""

    def test_system_health_reports_real_db_failure(self) -> None:
        broken_db = MagicMock()
        broken_db.execute.side_effect = RuntimeError("connection refused")

        def override_get_db():
            yield broken_db

        app.dependency_overrides[get_db] = override_get_db
        try:
            with patch("axomai.api.routes.llm_brain") as mock_llm, patch(
                "axomai.api.routes.agent_watchdog.get_telemetry",
                return_value={"quarantined_agents": []},
            ):
                mock_llm.model_name = "gpt-4o"
                mock_llm.is_available = True
                mock_llm.openai_client = object()
                mock_llm.gemini_client = None

                with TestClient(app) as client:
                    resp = client.get("/api/system-health")
                    self.assertEqual(resp.status_code, 200)
                    data = resp.json()
                    self.assertEqual(data["status"], "DEGRADED")
                    self.assertEqual(data["database"]["postgresql"]["status"], "DISCONNECTED")
                    self.assertIn("connection refused", data["database"]["postgresql"]["error"])
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_system_health_reports_llm_unavailability_and_quarantine(self) -> None:
        healthy_db = MagicMock()
        healthy_db.query.return_value.count.return_value = 3

        def override_get_db():
            yield healthy_db

        app.dependency_overrides[get_db] = override_get_db
        try:
            with patch("axomai.api.routes.llm_brain") as mock_llm, patch(
                "axomai.api.routes.agent_watchdog.get_telemetry",
                return_value={"quarantined_agents": ["z2"]},
            ):
                mock_llm.model_name = "gpt-4o"
                mock_llm.is_available = False
                mock_llm.openai_client = None
                mock_llm.gemini_client = None

                with TestClient(app) as client:
                    resp = client.get("/api/system-health")
                    self.assertEqual(resp.status_code, 200)
                    data = resp.json()
                    self.assertEqual(data["status"], "DEGRADED")
                    self.assertFalse(data["llm_readiness"]["available"])
                    agents_by_id = {a["id"]: a for a in data["active_agents"]}
                    self.assertEqual(agents_by_id["z2"]["status"], "QUARANTINED")
                    self.assertEqual(agents_by_id["z1"]["status"], "DEGRADED")
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_system_health_operational_when_db_llm_and_agents_ready(self) -> None:
        healthy_db = MagicMock()
        healthy_db.query.return_value.count.return_value = 5

        def override_get_db():
            yield healthy_db

        app.dependency_overrides[get_db] = override_get_db
        try:
            with patch("axomai.api.routes.llm_brain") as mock_llm, patch(
                "axomai.api.routes.agent_watchdog.get_telemetry",
                return_value={"quarantined_agents": []},
            ):
                mock_llm.model_name = "gpt-4o"
                mock_llm.is_available = True
                mock_llm.openai_client = object()
                mock_llm.gemini_client = None

                with TestClient(app) as client:
                    resp = client.get("/api/system-health")
                    self.assertEqual(resp.status_code, 200)
                    data = resp.json()
                    self.assertEqual(data["status"], "OPERATIONAL")
                    self.assertEqual(data["database"]["postgresql"]["status"], "CONNECTED")
                    self.assertTrue(data["llm_readiness"]["available"])
                    agents_by_id = {a["id"]: a for a in data["active_agents"]}
                    self.assertEqual(agents_by_id["z1"]["status"], "ONLINE")
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_chronos_trigger_job_prevents_concurrent_duplicate_runs(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sched = TaskScheduler()
            sched.jobs_file = Path(tmp) / "jobs.json"
            job = sched.add_job("Concurrent Test", "Every hour", "Z2", "run check", cron_expression="0 * * * *")

            started = threading.Event()
            release = threading.Event()
            call_count = 0
            count_lock = threading.Lock()

            def slow_executor(_job):
                nonlocal call_count
                with count_lock:
                    call_count += 1
                started.set()
                release.wait(timeout=3.0)
                return "ok"

            sched.set_executor(slow_executor)

            results = []
            t1 = threading.Thread(target=lambda: results.append(sched.trigger_job(job["job_id"])))
            t1.start()
            self.assertTrue(started.wait(timeout=2.0))

            dup_res = sched.trigger_job(job["job_id"])
            self.assertIsNotNone(dup_res)
            self.assertTrue(dup_res.get("skipped_duplicate"))
            self.assertEqual(dup_res.get("status"), "RUNNING")

            release.set()
            t1.join(timeout=3.0)

            self.assertEqual(call_count, 1)
            self.assertEqual(results[0]["status"], "COMPLETED_SUCCESSFULLY")

    def test_chronos_run_due_jobs_prevents_concurrent_duplicate_runs(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sched = TaskScheduler()
            sched.jobs_file = Path(tmp) / "jobs.json"
            job = sched.add_job("Due Test", "Every hour", "Z3", "audit", cron_expression="0 * * * *")
            jobs = sched._load_jobs()
            jobs[0]["next_run"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
            sched._save_jobs(jobs)

            started = threading.Event()
            release = threading.Event()
            call_count = 0
            count_lock = threading.Lock()

            def slow_executor(_job):
                nonlocal call_count
                with count_lock:
                    call_count += 1
                started.set()
                release.wait(timeout=3.0)
                return "done"

            sched.set_executor(slow_executor)

            res_t1 = []
            t1 = threading.Thread(target=lambda: res_t1.append(sched.run_due_jobs()))
            t1.start()
            self.assertTrue(started.wait(timeout=2.0))

            res_t2 = sched.run_due_jobs()
            self.assertEqual(res_t2, [])

            release.set()
            t1.join(timeout=3.0)

            self.assertEqual(call_count, 1)
            self.assertEqual(len(res_t1[0]), 1)
            self.assertEqual(res_t1[0][0]["job_id"], job["job_id"])

    def test_chronos_releases_claim_on_executor_exception(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sched = TaskScheduler()
            sched.jobs_file = Path(tmp) / "jobs.json"
            job = sched.add_job("Fail Test", "Every hour", "Z2", "fail", cron_expression="0 * * * *")

            def failing_executor(_job):
                raise RuntimeError("boom")

            sched.set_executor(failing_executor)
            res = sched.trigger_job(job["job_id"])
            self.assertEqual(res["status"], "FAILED")
            self.assertNotIn(job["job_id"], sched._active_runs)

            sched.set_executor(lambda _j: "recovered")
            res2 = sched.trigger_job(job["job_id"])
            self.assertEqual(res2["status"], "COMPLETED_SUCCESSFULLY")

    def test_z2_bravo_logger_and_z1_alpha_import(self) -> None:
        import axomai.agents.z2_bravo.agent as z2_agent_mod
        from axomai.agents.z1_alpha import z1_alpha_agent

        self.assertTrue(hasattr(z2_agent_mod, "logger"))
        self.assertTrue(hasattr(z1_alpha_agent, "process_file"))


if __name__ == "__main__":
    unittest.main()
