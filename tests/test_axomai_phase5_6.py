"""Tests for AxomAI Phases 5 & 6 fixes (Chronos daemon, AST sandbox, dynamic tools, wiring)."""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from axomai.agency.web_operator.browser_navigator import AutonomousBrowserNavigator
from axomai.agents.z4_nexus.tools.cloud_deployer import CloudDeployer
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler
from axomai.agents.z6_hermes.tools.voice_processor import VoiceProcessor
from axomai.agents.z8_apex.tools.compliance_checker import ComplianceChecker
from axomai.agents.z16_omni.tools.maritime_ais_tracker import MaritimeAISTracker
from axomai.api.app import app
from axomai.evolution.evolution_manager import EvolutionManager
from axomai.memory.procedural_memory import ProceduralMemory


class TestAxomAIPhases5And6(unittest.TestCase):
    """Verify Chronos daemon, sandbox hardening, dynamic tools, and API routes."""

    def test_chronos_run_due_jobs_and_daemon_lifecycle(self) -> None:
        scheduler = TaskScheduler()
        with tempfile.TemporaryDirectory() as tmp:
            scheduler.jobs_file = Path(tmp) / "jobs.json"
            scheduler._save_jobs(
                [
                    {
                        "job_id": "job_due_test",
                        "title": "Due Job",
                        "cron_expression": "0 * * * *",
                        "schedule_human": "Hourly",
                        "target_agent": "Z2 Bravo",
                        "action": "Check prices",
                        "status": "ACTIVE",
                        "last_run": "Never",
                        "next_run": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
                    }
                ]
            )
            triggered = scheduler.run_due_jobs()
            self.assertEqual(len(triggered), 1)
            self.assertEqual(triggered[0]["job_id"], "job_due_test")
            scheduler.start_background_daemon(poll_interval_seconds=60)
            self.assertIsNotNone(scheduler._daemon_thread)
            self.assertTrue(scheduler._daemon_thread.is_alive())
            scheduler.stop_background_daemon()

    def test_procedural_memory_ast_sandbox_blocks_dunders(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pm = ProceduralMemory(db_path=Path(tmp) / "mem.db")
            pm.register_skill(
                skill_name="unsafe_dunder_probe",
                category="TEST",
                description="Attempt dunder escape",
                code_snippet="def execute():\n    return ().__class__.__bases__\n",
                input_schema={},
                output_schema={},
            )
            res = pm.execute_skill("unsafe_dunder_probe")
            self.assertFalse(res["success"])
            self.assertIn("Disallowed dunder", res["error"])

    def test_compliance_checker_dynamic_scoring(self) -> None:
        checker = ComplianceChecker()
        weak = checker.evaluate_compliance("basic memo with no clauses")
        strong = checker.evaluate_compliance(
            "DPDP consent notice, AES encryption ISO 27001 audit, NDA IP survival, GDPR breach retention"
        )
        self.assertGreater(strong["governance_score"], weak["governance_score"])
        self.assertEqual(strong["compliance_verdict"], "COMPLIANT")

    def test_voice_processor_ssml_and_cloud_deployer(self) -> None:
        vp = VoiceProcessor()
        speech = vp.prepare_speech_script("## Hello **Assam**\n```python\nx=1\n```", language="as")
        self.assertEqual(speech["language_code"], "as-IN")
        self.assertIn("<speak", speech["ssml_script"])
        self.assertNotIn("```", speech["speech_text"])

        dep = CloudDeployer().prepare_deployment("Axom App", "FastAPI", "vercel")
        self.assertFalse(dep["deployed"])
        self.assertIn("suggested_domain", dep)

    def test_maritime_ais_deterministic_mmsi(self) -> None:
        t1 = MaritimeAISTracker().synthesize_vessel("brahmaputra_cargo")
        t2 = MaritimeAISTracker().synthesize_vessel("brahmaputra_cargo")
        self.assertEqual(t1["mmsi"], t2["mmsi"])
        self.assertIn("telemetry_source", t1)

    def test_evolution_manager_uses_hypotheses(self) -> None:
        res = EvolutionManager().run_self_evolution_cycle()
        self.assertGreaterEqual(res["hypotheses_considered"], 3)

    def test_browser_navigator_rejects_mock_scheme_and_governor_blocks_unsafe(self) -> None:
        nav = AutonomousBrowserNavigator()
        nav_res = nav.navigate_and_inspect("mock://discom.assam.gov.in")
        self.assertEqual(nav_res["status"], "UNSUPPORTED_SCHEME")

        form_res = nav.fill_and_submit_form(
            target_url="https://example.com",
            action_url="https://example.com/os.system",
            form_fields={"q": "1"},
        )
        self.assertEqual(form_res["status"], "BLOCKED_BY_AUTONOMY_GOVERNOR")

    def test_micro_swarm_dynamic_slices_endpoint(self) -> None:
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with TestClient(app) as client:
                resp = client.post(
                    "/api/sovereignty/micro-swarm",
                    params={"mission_title": "Assam Tea Logistics & FX Hedge", "target_count": 4},
                )
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                self.assertEqual(body["micro_workers_deployed"], 4)


if __name__ == "__main__":
    unittest.main()
