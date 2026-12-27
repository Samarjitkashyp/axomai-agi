"""Tests for Phase 15 reliability & hardening fixes."""

import hashlib
import math
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from axomai.agents.z3_echo.tools.db_connector import DatabaseConnector
from axomai.agents.z4_nexus.tools.computer_operator import ComputerOperator
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler
from axomai.agents.z_sentinel.agent import ZSentinelAgent
from axomai.cognition.world_model import WorldModel
from axomai.memory.semantic_graph_memory import SemanticGraphMemory
from axomai.supervision.capability_guard import Capability, CapabilityGuard


class TestAxomAIPhase15Hardening(unittest.TestCase):
    """Verify Phase 15 fixes across DB approval, ComputerOperator, CapabilityGuard, Sentinel, Chronos, WorldModel, and Memory."""

    def test_db_connector_persists_approvals_and_requires_hash(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "demo.sqlite"
            db1 = DatabaseConnector(demo_db_path=db_path)
            db1._save_pending_action(
                "act_persist_1",
                {
                    "sql": "SELECT 1;",
                    "sql_hash": "hash_123",
                    "expires_at": 9999999999.0,
                    "proposal": {"table": "orders", "affected_rows_count": 1},
                },
            )
            db2 = DatabaseConnector(demo_db_path=db_path)
            missing_hash = db2.execute_approved_action("act_persist_1", approved=True)
            self.assertEqual(missing_hash["status"], "HASH_REQUIRED")

    def test_computer_operator_blocks_unittest(self) -> None:
        res = ComputerOperator().run_workspace_command("python -m unittest discover -s tests")
        self.assertEqual(res["exit_code"], 403)

    def test_capability_guard_requires_caller_agent_id_and_resource_scope(self) -> None:
        guard = CapabilityGuard()
        unscoped = guard.issue_token(agent_id="z1_alpha", capabilities=[Capability.READ])
        self.assertFalse(guard.verify_capability(unscoped, Capability.READ, resource_target="docs/a.pdf", caller_agent_id="z1_alpha"))

        scoped = guard.issue_token(agent_id="z1_alpha", capabilities=[Capability.READ], allowed_resources=["docs"])
        self.assertFalse(guard.verify_capability(scoped, Capability.READ, resource_target="docs/a.pdf"))
        self.assertTrue(guard.verify_capability(scoped, Capability.READ, resource_target="docs/a.pdf", caller_agent_id="z1_alpha"))

    def test_sentinel_does_not_force_96_on_autonomous_correction(self) -> None:
        sentinel = ZSentinelAgent()
        with patch(
            "axomai.agents.z_sentinel.agent.hallucination_detector.evaluate_grounding",
            side_effect=[
                {"grounding_score": 40.0, "is_grounded": False, "hallucinated_claims": ["fake claim"], "verified_claims": []},
                {"grounding_score": 72.0, "is_grounded": True, "hallucinated_claims": [], "verified_claims": [{"claim": "ok"}]},
            ],
        ), patch(
            "axomai.agents.z_sentinel.agent.self_healer.heal",
            return_value=("healed text", {"healed": True, "action": "AUTONOMOUS_CORRECTION_APPLIED"}),
        ):
            res = sentinel.audit_response("raw", "ctx", "q")
            self.assertEqual(res["grounding_score"], 72.0)

    def test_chronos_cron_parser_and_error_status(self) -> None:
        now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(int((TaskScheduler._compute_next_run("*/15 * * * *", now) - now).total_seconds()), 900)
        self.assertEqual(int((TaskScheduler._compute_next_run("0 */4 * * *", now) - now).total_seconds()), 14400)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sched = TaskScheduler()
            sched.jobs_file = Path(tmp) / "jobs.json"
            sched._save_jobs([{"job_id": "j1", "title": "Err", "cron_expression": "0 */4 * * *", "schedule_human": "4h", "target_agent": "Z2", "action": "x", "status": "ACTIVE"}])
            sched.set_executor(lambda _j: (_ for _ in ()).throw(RuntimeError("boom")))
            res = sched.trigger_job("j1")
            self.assertEqual(res["status"], "FAILED")

    def test_world_model_rejects_nan_and_computes_95_interval(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wm = WorldModel(db_path=Path(tmp) / "wm15.db")
            bad = wm.record_metric_sample("m1", float("nan"))
            self.assertFalse(bad["persisted"])
            wm.record_metric_sample("m1", 10.0, timestamp=1000.0)
            wm.record_metric_sample("m1", 20.0, timestamp=4600.0)
            trend = wm.predict_trend("m1", horizon_hours=1.0)
            self.assertIn("prediction_interval_95", trend)
            bad_h = wm.predict_trend("m1", horizon_hours=-5.0)
            self.assertFalse(bad_h["forecast_available"])

    def test_semantic_memory_cache_is_model_aware(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem15.db")
            h_gem = hashlib.sha256(b"text-embedding-004:assam").hexdigest()
            mem._save_cached_embedding(h_gem, "text-embedding-004", [0.9, 0.1])
            with patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "sk-test"}, clear=False):
                with patch("openai.OpenAI", side_effect=RuntimeError("offline")):
                    self.assertIsNone(mem._embed_text_neural("assam"))


if __name__ == "__main__":
    unittest.main()
