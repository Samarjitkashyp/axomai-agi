"""Tests for Z5 Chronos orchestrator executor, Y5 OFAC SDN screening, and Ops Hub endpoints."""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.agents.y5_chanakya.tools.sanctions_screening import SanctionsScreeningEngine
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler
from axomai.api.app import app


class TestAxomAIOpsHubAndLiveExecution(unittest.TestCase):
    """Verify Chronos live executor, Y5 OFAC SDN screening, and Ops Hub REST endpoints."""

    def test_chronos_executor_invoked_on_trigger_and_due_jobs(self) -> None:
        scheduler = TaskScheduler()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            scheduler.jobs_file = Path(tmp) / "jobs.json"
            scheduler._save_jobs(
                [
                    {
                        "job_id": "job_exec_1",
                        "title": "Test Live Job",
                        "cron_expression": "0 * * * *",
                        "schedule_human": "Hourly",
                        "target_agent": "Z2 Bravo",
                        "action": "Check Assam tea auction rates",
                        "status": "ACTIVE",
                        "last_run": "Never",
                        "next_run": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(),
                    }
                ]
            )
            calls = []
            scheduler.set_executor(lambda j: (calls.append(j["job_id"]) or "Executed live auction check"))

            due_res = scheduler.run_due_jobs()
            self.assertEqual(len(due_res), 1)
            self.assertEqual(due_res[0]["execution_mode"], "ORCHESTRATOR_LIVE")
            self.assertIn("Executed live auction check", due_res[0]["last_result_preview"])
            self.assertEqual(calls, ["job_exec_1"])

            trig_res = scheduler.trigger_job("job_exec_1")
            self.assertIsNotNone(trig_res)
            self.assertEqual(trig_res["execution_mode"], "ORCHESTRATOR_LIVE")

    def test_y5_ofac_sdn_live_match_clean_and_offline_fallback(self) -> None:
        engine = SanctionsScreeningEngine()
        with patch.object(engine, "_fetch_ofac_sdn_names", return_value={"wagner group", "bank rossiya"}):
            blocked = engine.screen_entity("Wagner Group")
            self.assertEqual(blocked["ofac_sdn_status"], "CRITICAL_BLOCKED")
            self.assertEqual(blocked["statutory_clearing_verdict"], "TRANSACTION_PROHIBITED_IMMEDIATE_ASSET_FREEZE")

            cleared = engine.screen_entity("Assam Organic Exports Pvt Ltd")
            self.assertEqual(cleared["ofac_sdn_status"], "PASSED_OFAC_SDN_SCREENING")
            self.assertEqual(cleared["statutory_clearing_verdict"], "CLEARED_FOR_BANK_SETTLEMENT")

        with patch.object(engine, "_fetch_ofac_sdn_names", return_value=None):
            offline = engine.screen_entity("Unknown Counterparty Ltd")
            self.assertEqual(offline["ofac_sdn_status"], "UNVERIFIED_REQUIRES_MANUAL_CHECK")

    def test_ops_hub_endpoints_and_index_ui_present(self) -> None:
        import os
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with TestClient(app) as client:
                jobs_resp = client.get("/api/chronos/jobs")
                self.assertEqual(jobs_resp.status_code, 200)
                self.assertIn("jobs", jobs_resp.json())

                dash = client.get("/")
                self.assertEqual(dash.status_code, 200)
                self.assertIn("ops-hub-modal", dash.text)
                self.assertIn("synthesizeHermesAudio", dash.text)


if __name__ == "__main__":
    unittest.main()
