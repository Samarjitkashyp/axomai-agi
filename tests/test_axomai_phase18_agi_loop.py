import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.api.app import app
from axomai.cognition.cognitive_core import CognitiveCore
from axomai.learning.prediction_engine import PredictionEngine
from axomai.learning.trajectory_collector import TrajectoryCollector
from axomai.supervision.sovereign_governor import SovereignGovernor


class TestAxomAIPhase18AGILoop(unittest.TestCase):
    def test_prediction_engine_calibration_adjusts_overconfident_domain(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pe = PredictionEngine()
            pe.storage_path = Path(tmp) / "preds.jsonl"
            pe.all_predictions.clear()
            for idx in range(4):
                p = pe.emit_prediction("z13", f"ent_{idx}", "price up", "UP", confidence=0.90)
                pe.evaluate_prediction(p.prediction_id, "DOWN" if idx < 3 else "UP", is_correct=(idx == 3))
            cal = pe.get_calibrated_confidence("z13", 0.90)
            self.assertLess(cal, 0.50)
            rep = pe.get_calibration_report()
            self.assertIn("z13", rep["domain_calibration"])
            self.assertEqual(rep["domain_calibration"]["z13"]["count"], 4)

    def test_trajectory_collector_scrubs_pii_and_counts_sft_dpo(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tc = TrajectoryCollector(path=Path(tmp) / "traj.jsonl")
            rec1 = tc.record_trajectory(
                prompt="Email user@example.com about solar",
                chosen_response="Verified solar yield",
                agent_id="y2",
                verified=True,
                reward=1.0,
            )
            self.assertNotIn("user@example.com", rec1["prompt"])
            tc.record_trajectory(
                prompt="Check tea price",
                chosen_response="Verified 240 INR/kg",
                rejected_response="Guessed 999",
                agent_id="z13",
                verified=True,
                reward=0.9,
            )
            stats = tc.get_stats()
            self.assertEqual(stats["total_records"], 2)
            self.assertEqual(stats["verified_records"], 2)
            self.assertEqual(stats["dpo_pairs"], 1)
            self.assertEqual(stats["sft_records"], 1)

    def test_sovereign_governor_enforces_hourly_budget_cap(self) -> None:
        gov = SovereignGovernor()
        gov.max_missions_per_hour = 2
        self.assertTrue(gov.check_mission_budget()["allowed"])
        gov.record_mission_usage(100)
        gov.record_mission_usage(100)
        b = gov.check_mission_budget()
        self.assertFalse(b["allowed"])
        self.assertEqual(b["missions_last_hour"], 2)

    def test_cognitive_core_blocks_high_risk_auto_execution(self) -> None:
        core = CognitiveCore()
        with patch.object(
            core.goal_formation,
            "deliberate_and_formulate_goals",
            return_value=[{"goal_id": "g_hi", "title": "Drop DB", "risk_tier": "HIGH_RISK", "priority_score": 0.9}],
        ):
            res = core.deliberate_and_act(auto_execute_top_mission=True)
            # Either metacognitive policy blocks or risk-tier gate blocks with APPROVAL_REQUIRED
            if res["active_mission"] is not None:
                self.assertEqual(res["active_mission"]["status"], "APPROVAL_REQUIRED")

    def test_agi_telemetry_endpoint_returns_live_metrics(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with TestClient(app) as client:
                resp = client.get("/api/cognition/agi-telemetry")
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertIn("calibration", data)
                self.assertIn("trajectory_flywheel", data)
                self.assertIn("budget_governance", data)


if __name__ == "__main__":
    unittest.main()
