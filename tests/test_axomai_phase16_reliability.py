import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from axomai.agents.z3_echo.tools.db_connector import DatabaseConnector, create_demo_relational_database
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler
from axomai.agents.z_sentinel.agent import ZSentinelAgent
from axomai.cognition.cognitive_core import CognitiveCore
from axomai.cognition.world_model import WorldModel
from axomai.core.sandbox_runner import run_sandboxed_python
from axomai.memory.semantic_graph_memory import SemanticGraphMemory
from axomai.reasoning.reasoning_controller import reasoning_controller


class TestAxomAIPhase16Reliability(unittest.TestCase):
    def test_db_connector_rejects_ambiguous_product_and_missing_defaults(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = DatabaseConnector(demo_db_path=Path(tmp) / "p16.sqlite")
            create_demo_relational_database(db.demo_db_path)

            no_price = db.analyze_mutation_request("update product price")
            self.assertEqual(no_price["status"], "MISSING_PRICE")
            self.assertFalse(no_price["requires_approval"])

            ambig_prod = db.analyze_mutation_request("update product price to 999")
            self.assertEqual(ambig_prod["status"], "AMBIGUOUS_PRODUCT")
            self.assertFalse(ambig_prod["requires_approval"])

            no_disc = db.analyze_mutation_request("set customer discount")
            self.assertEqual(no_disc["status"], "MISSING_DISCOUNT")
            self.assertFalse(no_disc["requires_approval"])

            bad_disc = db.analyze_mutation_request("set customer discount 150%")
            self.assertEqual(bad_disc["status"], "INVALID_DISCOUNT")
            self.assertFalse(bad_disc["requires_approval"])

    def test_db_connector_preserves_token_on_wrong_hash_and_allows_retry(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = DatabaseConnector(demo_db_path=Path(tmp) / "p16_retry.sqlite")
            create_demo_relational_database(db.demo_db_path)
            proposal = db.analyze_mutation_request("set customer discount 20% for mid-market")
            self.assertTrue(proposal["requires_approval"])
            aid = proposal["action_id"]
            sql_hash = proposal["sql_hash"]

            # Missing or wrong hash must NOT consume the pending token
            miss = db.execute_approved_action(aid, approved=True, expected_sql_hash=None)
            self.assertEqual(miss["status"], "HASH_REQUIRED")
            wrong = db.execute_approved_action(aid, approved=True, expected_sql_hash="deadbeef")
            self.assertEqual(wrong["status"], "HASH_MISMATCH")

            # Retry with the real hash must succeed
            ok = db.execute_approved_action(aid, approved=True, expected_sql_hash=sql_hash, approved_by="tester")
            self.assertEqual(ok["status"], "COMMITTED")
            self.assertTrue(ok["success"])

            # Second use must fail (already consumed)
            replay = db.execute_approved_action(aid, approved=True, expected_sql_hash=sql_hash)
            self.assertFalse(replay["success"])

    def test_chronos_standard_cron_wall_clock_boundaries_and_validation(self) -> None:
        now = datetime(2026, 12, 27, 10, 7, tzinfo=timezone.utc)  # Sunday
        self.assertEqual(
            TaskScheduler._compute_next_run("*/15 * * * *", now),
            datetime(2026, 12, 27, 10, 15, tzinfo=timezone.utc),
        )
        self.assertEqual(
            TaskScheduler._compute_next_run("0 */4 * * *", now),
            datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            TaskScheduler._compute_next_run("0 8 * * *", now),
            datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            TaskScheduler._compute_next_run("0 0 * * 0", now),
            datetime(2027, 1, 3, 0, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(
            TaskScheduler._compute_next_run("30 9 1 * *", now),
            datetime(2027, 1, 1, 9, 30, tzinfo=timezone.utc),
        )
        with self.assertRaises(ValueError):
            TaskScheduler._compute_next_run("bad cron", now)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sched = TaskScheduler()
            sched.jobs_file = Path(tmp) / "jobs.json"
            job = sched.add_job("Daily", "8am", "Z2", "check", cron_expression="0 8 * * *")
            res = sched.trigger_job(job["job_id"])
            self.assertEqual(res["status"], "SCHEDULE_UPDATED")

    def test_sentinel_never_fabricates_verified_claims_or_compliant_status(self) -> None:
        sentinel = ZSentinelAgent()
        with patch(
            "axomai.agents.z_sentinel.agent.hallucination_detector.evaluate_grounding",
            return_value={"grounding_score": 25.0, "is_grounded": False, "verdict": "UNGROUNDED", "hallucinated_claims": ["unverified"], "verified_claims": []},
        ):
            res = sentinel.audit_response("unverified claim", "", "q")
            self.assertEqual(res["verification_audit"]["verified_claims"], [])
            self.assertEqual(res["verification_audit"]["security_status"], "UNVERIFIED_CONTENT")

    def test_cognitive_core_gates_capability_acquisition_on_autonomy_policy(self) -> None:
        core = CognitiveCore()
        with patch.object(core.acquisition_engine, "synthesize_and_acquire_for_goal") as mock_acq:
            res = core.deliberate_and_act(auto_execute_top_mission=False)
            self.assertEqual(res["acquired_tools_count"], 0)
            mock_acq.assert_not_called()

    def test_semantic_memory_provider_fallback_uses_independent_cache_keys(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem16.db")
            fake_oai = SimpleNamespace(
                embeddings=SimpleNamespace(create=lambda **_kw: SimpleNamespace(data=[SimpleNamespace(embedding=[0.2, 0.8])]))
            )
            with patch.dict(os.environ, {"GEMINI_API_KEY": "bad-gem", "OPENAI_API_KEY": "ok-oai"}, clear=False):
                with patch("google.genai.Client", side_effect=RuntimeError("gem down")):
                    with patch("openai.OpenAI", return_value=fake_oai):
                        vec = mem._embed_text_neural("Assam tea export")
            self.assertEqual(vec, [0.2, 0.8])
            # Subsequent Gemini call must NOT hit OpenAI's cached vector
            fake_gem = SimpleNamespace(
                models=SimpleNamespace(embed_content=lambda **_kw: SimpleNamespace(embeddings=[SimpleNamespace(values=[0.9, 0.1])]))
            )
            with patch.dict(os.environ, {"GEMINI_API_KEY": "good-gem", "OPENAI_API_KEY": "ok-oai"}, clear=False):
                with patch("google.genai.Client", return_value=fake_gem):
                    vec2 = mem._embed_text_neural("Assam tea export")
            self.assertEqual(vec2, [0.9, 0.1])

    def test_world_model_timestamp_validation_and_math_reasoning(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wm = WorldModel(db_path=Path(tmp) / "wm16.db")
            bad_ts = wm.record_metric_sample("m", 10.0, timestamp=float("nan"))
            self.assertFalse(bad_ts["persisted"])
            bad_unc = wm.record_metric_sample("m", 10.0, uncertainty=-0.5)
            self.assertFalse(bad_unc["persisted"])

            # Out-of-order timestamps must still sort chronologically before OLS
            wm.record_metric_sample("m", 120.0, timestamp=7200.0)
            wm.record_metric_sample("m", 100.0, timestamp=0.0)
            wm.record_metric_sample("m", 110.0, timestamp=3600.0)
            fc = wm.predict_trend("m", horizon_hours=2.0)
            self.assertAlmostEqual(fc["slope_per_hour"], 10.0, places=2)
            self.assertAlmostEqual(fc["projected_value"], 140.0, places=2)

        r = reasoning_controller.reason("Calculate 500 - 350 for operating profit")
        self.assertEqual(r["reasoning_mode"], "MATHEMATICAL")
        self.assertEqual(r["computed_result"], 150.0)

        huge = run_sandboxed_python("def f(x):\n return x", "f", [{"pad": "a" * 140000}])
        self.assertFalse(huge["success"])


if __name__ == "__main__":
    unittest.main()
