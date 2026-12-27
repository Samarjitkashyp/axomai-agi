"""Phase 22 unit tests for the closed-loop learning, evolution gate, and war-game wiring."""

import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from axomai.api.app import app, lifespan
from axomai.cognition.cognitive_core import CognitiveCore
from axomai.evaluation.regression_detector import RegressionDetector
from axomai.evolution.evolution_manager import EvolutionManager


class TestAxomAIPhase22LearningLoop(unittest.TestCase):
    """Verifies Phase 22 wiring across app.py, evolution/evaluation, and cognitive_core."""

    def test_ephemeral_doc_sweeper_calls_memory_consolidator_and_subconscious(self) -> None:
        wait_calls = {"count": 0}

        class FakeEvent(threading.Event):
            def wait(self, timeout: float | None = None) -> bool:
                if timeout == 120:
                    wait_calls["count"] += 1
                    return wait_calls["count"] > 15
                return super().wait(timeout=timeout)

        mock_subconscious = MagicMock()
        mock_consolidator = MagicMock()

        async def _exercise_lifespan() -> None:
            async with lifespan(app):
                await asyncio.sleep(0.05)

        with (
            patch("axomai.api.app.threading.Event", FakeEvent),
            patch("axomai.api.app.cleanup_expired_or_session_documents"),
            patch("axomai.api.app.task_scheduler"),
            patch("axomai.api.app.sync_engine"),
            patch("axomai.api.app.async_engine") as mock_async_engine,
            patch(
                "axomai.memory.subconscious_consolidation.subconscious_consolidation",
                mock_subconscious,
            ),
            patch(
                "axomai.memory.memory_consolidator.memory_consolidator",
                mock_consolidator,
            ),
        ):
            mock_async_engine.dispose = AsyncMock()
            asyncio.run(_exercise_lifespan())

        mock_subconscious.run_consolidation_cycle.assert_called_once_with(idle_mode=True)
        mock_consolidator.consolidate.assert_called_once_with()

    def test_regression_detector_logs_warnings_on_io_errors(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            bad_ledger = Path(tmp) / "corrupt_benchmarks.json"
            bad_ledger.write_text("{not-valid-json", encoding="utf-8")
            detector = RegressionDetector(ledger_path=bad_ledger)

            with self.assertLogs("axomai.evaluation.regression_detector", level="WARNING") as load_cm:
                history = detector.load_history()
            self.assertEqual(history, [])
            self.assertTrue(any("Failed to load benchmark history" in msg for msg in load_cm.output))

            with (
                patch("builtins.open", side_effect=OSError("disk full")),
                self.assertLogs("axomai.evaluation.regression_detector", level="WARNING") as save_cm,
            ):
                detector._save_record({"composite_axomiq": 90.0}, {"decision": "PROMOTE_TO_PRODUCTION"})
            self.assertTrue(any("Failed to save benchmark record" in msg for msg in save_cm.output))

    def test_evolution_manager_promotion_gate_passes_and_rejects(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ledger_path = Path(tmp) / "eval_gate.json"
            detector = RegressionDetector(ledger_path=ledger_path)
            mock_harness = MagicMock()
            manager = EvolutionManager(
                evaluation_harness=mock_harness,
                regression_detector=detector,
            )

            fake_exp_res = {
                "target_id": "evo_target_001",
                "domain": "general_algorithm",
                "promoted": True,
                "cognitive_version": "v4.1",
                "baseline_metrics": {"mean_latency_ms": 1.0, "accuracy_pct": 100.0},
                "candidates_evaluated": [{"candidate_id": "c1"}],
                "winner": {"candidate_id": "c1"},
                "latency_total_ms": 12.5,
            }

            # Case 1: Gate passes (CYBER_SECURITY = 100.0)
            mock_harness.run_benchmark.return_value = {
                "version": "v4.1",
                "composite_axomiq": 92.0,
                "pillars": {"CYBER_SECURITY": 100.0, "REASONING": 90.0},
            }
            with patch.object(manager.lab, "run_experiment", return_value=fake_exp_res):
                res_pass = manager.run_self_evolution_cycle()

            self.assertTrue(res_pass["promoted"])
            self.assertEqual(res_pass["status"], "HOT_PATCH_VERIFIED_AND_APPLIED")
            self.assertEqual(res_pass["regression_verdict"]["decision"], "PROMOTE_TO_PRODUCTION")
            self.assertIsNotNone(res_pass["evaluation_report"])

            # Case 2: Gate rejects (CYBER_SECURITY < 100.0) and rolls back lab version
            mock_harness.run_benchmark.return_value = {
                "version": "v4.2",
                "composite_axomiq": 95.0,
                "pillars": {"CYBER_SECURITY": 50.0, "REASONING": 98.0},
            }
            orig_version = manager.lab.cognitive_version
            orig_count = manager.lab.improvements_count
            manager.lab.cognitive_version = "v4.2"
            manager.lab.improvements_count = orig_count + 1
            manager.lab.improvement_history.append({
                "target_id": "evo_target_002",
                "baseline_version": orig_version,
                "promoted_version": "v4.2",
                "promoted": True,
            })

            fake_exp_res_2 = {**fake_exp_res, "target_id": "evo_target_002", "cognitive_version": "v4.2"}
            with patch.object(manager.lab, "run_experiment", return_value=fake_exp_res_2):
                res_fail = manager.run_self_evolution_cycle()

            self.assertFalse(res_fail["promoted"])
            self.assertEqual(res_fail["status"], "REVERTED_BY_REGRESSION_GATE")
            self.assertEqual(res_fail["regression_verdict"]["decision"], "REJECT_AND_ROLLBACK")
            self.assertEqual(manager.lab.cognitive_version, orig_version)
            self.assertEqual(manager.lab.improvements_count, orig_count)

    def test_cognitive_core_invokes_war_game_simulator_when_goals_exist(self) -> None:
        core = CognitiveCore()
        fake_goals = [
            {
                "goal_id": "goal_wg_1",
                "title": "Hedge Brahmaputra Logistics",
                "action_directive": "Run multi-modal resilience plan",
                "priority_score": 0.9,
                "risk_tier": "HIGH_RISK",
                "target_agent": "z4",
            }
        ]
        with (
            patch.object(core.goal_formation, "deliberate_and_formulate_goals", return_value=fake_goals),
            patch("axomai.cognition.cognitive_core.war_game_simulator.simulate_strategic_futures") as mock_wg,
        ):
            mock_wg.return_value = {
                "simulation_id": "wargame_0099",
                "strategic_goal": "Hedge Brahmaputra Logistics",
                "branches_evaluated_count": 5,
                "composite_resilience_index": 97.9,
                "projected_margin_retention_pct": 96.0,
                "optimal_battle_tested_path": "Use NW-2 inland waterways.",
            }
            res = core.deliberate_and_act(
                signals=[{"domain": "logistics", "value": 42.0}],
                auto_execute_top_mission=False,
            )

        mock_wg.assert_called_once_with(strategic_goal="Hedge Brahmaputra Logistics")
        self.assertIsNotNone(res["war_game_summary"])
        self.assertEqual(res["war_game_summary"]["simulation_id"], "wargame_0099")
        self.assertEqual(res["war_game_summary"]["composite_resilience_index"], 97.9)

        with (
            patch.object(core.goal_formation, "deliberate_and_formulate_goals", return_value=[]),
            patch("axomai.cognition.cognitive_core.war_game_simulator.simulate_strategic_futures") as mock_wg_empty,
        ):
            res_empty = core.deliberate_and_act(signals=[], auto_execute_top_mission=False)
        mock_wg_empty.assert_not_called()
        self.assertIsNone(res_empty["war_game_summary"])


if __name__ == "__main__":
    unittest.main()
