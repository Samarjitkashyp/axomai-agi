"""Tests for Phase 12: Persistent WorldModel 2.0 (OLS + SQLite WAL) and Multi-Strategy ReasoningController."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from axomai.cognition.cognitive_core import CognitiveCore
from axomai.cognition.world_model import WorldModel
from axomai.reasoning.reasoning_controller import ReasoningController


class TestAxomAIPhase12Research(unittest.TestCase):
    """Verify persistent WorldModel time-series, OLS trend uncertainty, and ReasoningController."""

    def test_world_model_persists_across_restarts_and_honest_storage_fallback(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "wm.db"
            wm1 = WorldModel(db_path=db)
            wm1.register_entity("assam_tea_hub", {"status": "ACTIVE"})
            for idx, val in enumerate([100.0, 110.0, 120.0, 130.0]):
                wm1.record_metric_sample("tea_price", val, timestamp=1000.0 + idx * 3600.0)

            wm2 = WorldModel(db_path=db)
            self.assertIn("assam_tea_hub", wm2.entities)
            self.assertEqual(len(wm2.metric_trajectories.get("tea_price", [])), 4)
            trend = wm2.predict_trend("tea_price", horizon_hours=2.0)
            self.assertTrue(trend["forecast_available"])
            self.assertAlmostEqual(trend["slope_per_hour"], 10.0, places=2)
            self.assertAlmostEqual(trend["projected_value"], 150.0, places=1)
            self.assertIn("uncertainty", trend)

            with patch("shutil.disk_usage", side_effect=OSError("disk error")):
                wm2.discover_environment()
                self.assertEqual(wm2.entities["storage_telemetry"]["status"], "UNAVAILABLE")
                self.assertIsNone(wm2.entities["storage_telemetry"]["total_disk_gb"])

    def test_reasoning_controller_modes_and_cognitive_core_trace(self) -> None:
        rc = ReasoningController()
        self.assertEqual(rc.select_reasoning_mode("Compute NPV and 12% IRR"), "MATHEMATICAL")
        self.assertEqual(rc.select_reasoning_mode("Why did tea margin decrease because of FX?"), "CAUSAL")
        res = rc.reason("Why did tea margin decrease?", context={"evidence": ["fx_up", "freight_up"]})
        self.assertEqual(res["reasoning_mode"], "CAUSAL")
        self.assertEqual(len(res["hypotheses"]), 3)
        self.assertGreater(res["confidence"], 0.5)

        core = CognitiveCore()
        out = core.deliberate_and_act(signals=[{"domain": "tea", "value": 250.0}], auto_execute_top_mission=False)
        self.assertIn("reasoning_trace", out)


if __name__ == "__main__":
    unittest.main()
