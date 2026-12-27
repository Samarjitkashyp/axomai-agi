"""Phase 29 unit tests for auto-verification of pending predictions and online Causal DAG."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from axomai.cognition.counterfactual_engine import CausalDAG, CounterfactualEngine
from axomai.learning.prediction_engine import PredictionEngine
from axomai.memory.subconscious_consolidation import SubconsciousConsolidationDaemon, UserPersonaTwin
from axomai.reasoning.reasoning_controller import ReasoningController


class TestAxomAIPhase29CausalOutcome(unittest.TestCase):
    """Verifies Phase 29 outcome verification and persistent online Causal DAG."""

    def test_auto_verify_pending_predictions_from_trajectories_and_missions(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            storage_dir = Path(tmp)
            with (
                patch("axomai.learning.prediction_engine.settings") as mock_settings,
                patch("axomai.learning.prediction_engine.self_model") as mock_self_model,
                patch("axomai.learning.prediction_engine.belief_manager"),
                patch("axomai.learning.prediction_engine.episodic_memory"),
            ):
                mock_settings.STORAGE_DIR = storage_dir
                mock_self_model.calibrate_domain.return_value = 0.85

                pe = PredictionEngine()
                p_traj_ok = pe.emit_prediction(
                    domain="performance",
                    target_entity="cache_hit_rate",
                    hypothesis="Cache hit rate will exceed 0.8",
                    predicted_outcome=">= 0.80",
                    confidence=0.85,
                )
                p_traj_fail = pe.emit_prediction(
                    domain="performance",
                    target_entity="error_rate",
                    hypothesis="Error rate will decrease",
                    predicted_outcome="decrease",
                    confidence=0.75,
                )
                p_mission = pe.emit_prediction(
                    domain="operations",
                    target_entity="mission_alpha",
                    hypothesis="Mission alpha succeeds",
                    predicted_outcome="success",
                    confidence=0.90,
                )
                p_unmatched = pe.emit_prediction(
                    domain="finance",
                    target_entity="unobserved_metric",
                    hypothesis="Remains pending",
                    predicted_outcome=">= 1.0",
                    confidence=0.60,
                )

                fake_world = SimpleNamespace(
                    metric_trajectories={
                        "cache_hit_rate": [{"value": 0.72}, {"value": 0.88}],
                        "error_rate": [{"value": 0.05}, {"value": 0.12}],
                    },
                    mission_outcomes=[
                        {"mission_id": "mission_alpha", "status": "completed_success", "reward_score": 0.92}
                    ],
                    entities={},
                )

                summary = pe.auto_verify_pending_predictions(fake_world)

                self.assertEqual(summary["checked_pending"], 4)
                self.assertEqual(summary["verified_count"], 3)
                self.assertEqual(summary["confirmed_count"], 2)
                self.assertEqual(summary["refuted_count"], 1)
                self.assertEqual(summary["remaining_pending"], 1)

                self.assertEqual(pe.all_predictions[p_traj_ok.prediction_id].status, "CONFIRMED")
                self.assertEqual(pe.all_predictions[p_traj_fail.prediction_id].status, "REFUTED")
                self.assertEqual(pe.all_predictions[p_mission.prediction_id].status, "CONFIRMED")
                self.assertEqual(pe.all_predictions[p_unmatched.prediction_id].status, "PENDING_VERIFICATION")

    def test_causal_dag_persistence_cycle_guard_and_thread_safety(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            dag_path = Path(tmp) / "causal_dag.json"
            dag = CausalDAG(storage_path=dag_path)

            res1 = dag.update_causal_edge("cache", "low_latency", outcome_success=True, effect_size=0.9)
            res2 = dag.update_causal_edge("low_latency", "high_utility", outcome_success=True, effect_size=0.85)
            cycle_res = dag.update_causal_edge("high_utility", "cache", outcome_success=True)

            self.assertTrue(res1["updated"])
            self.assertTrue(res2["updated"])
            self.assertFalse(cycle_res["updated"])
            self.assertEqual(cycle_res["reason"], "cycle_detected")
            self.assertTrue(dag_path.exists())

            # Thread-safe concurrent updates
            def _worker(idx: int) -> None:
                dag.update_causal_edge(
                    "parallel",
                    f"metric_{idx % 3}",
                    outcome_success=(idx % 2 == 0),
                    evidence=f"obs_{idx}",
                )

            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(_worker, range(18)))

            reloaded = CausalDAG(storage_path=dag_path)
            edges = reloaded.get_causal_edges(source="cache")
            self.assertEqual(len(edges), 1)
            self.assertEqual(edges[0]["target"], "low_latency")
            parallel_edges = reloaded.get_causal_edges(source="parallel")
            self.assertEqual(sum(e["observations"] for e in parallel_edges), 18)

    def test_counterfactual_engine_wires_causal_dag(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            dag_path = Path(tmp) / "causal_dag.json"
            ce = CounterfactualEngine(causal_dag_path=dag_path)

            for _ in range(4):
                ce.record_action_outcome(
                    "cache_lookup",
                    observed_reward=0.95,
                    observed_cost=0.10,
                    observed_latency_ms=40.0,
                    observed_risk=0.05,
                )

            edges = ce.get_causal_edges(source="action:cache", target="outcome:reward")
            self.assertEqual(len(edges), 1)
            self.assertGreater(edges[0]["weight"], 0.65)
            self.assertEqual(edges[0]["observations"], 4)

            sim = ce.simulate_counterfactual_branches(
                [{"action_id": "a1", "name": "cache_lookup", "description": "Use cache"}]
            )
            ripples = sim["branches"][0]["ripple_effects"]
            self.assertTrue(any("Online CausalDAG prior" in r for r in ripples))

    def test_reasoning_controller_and_subconscious_wire_causal_dag(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            dag_path = Path(tmp) / "causal_dag.json"
            isolated_dag = CausalDAG(storage_path=dag_path)
            isolated_dag.update_causal_edge("cache_miss", "latency_spike", outcome_success=True, effect_size=0.92)
            isolated_dag.update_causal_edge("latency_spike", "timeout", outcome_success=True, effect_size=0.88)

            with patch("axomai.reasoning.reasoning_controller.counterfactual_engine", isolated_dag):
                eval_res = ReasoningController._evaluate_causal(
                    "Why did cache_miss trigger a timeout?",
                    {"causal_edges": []},
                    [],
                )
                self.assertTrue(eval_res["causal_chain_found"])
                self.assertEqual(eval_res["persisted_dag_edges_used"], 2)
                self.assertIn("cache_miss", eval_res["root_causes"])
                self.assertGreaterEqual(eval_res["max_causal_depth"], 2)

            mock_conn = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {
                    "query": "Optimize cache latency",
                    "lesson_learned": "Memoize repeated cache queries to avoid latency spikes.",
                    "reward_score": 0.91,
                }
            ]
            mock_conn.__enter__.return_value = mock_conn
            mock_conn.cursor.return_value = mock_cursor

            daemon = SubconsciousConsolidationDaemon()
            twin = UserPersonaTwin()
            with (
                patch("axomai.memory.subconscious_consolidation.episodic_memory._get_connection", return_value=mock_conn),
                patch("axomai.memory.subconscious_consolidation.counterfactual_engine", isolated_dag),
            ):
                stats = daemon._phase_causal_abstraction(twin)

            self.assertEqual(stats["status"], "ABSTRACTED")
            self.assertGreater(stats["causal_dag_edges_consolidated"], 0)
            self.assertTrue(any("Empirical Causal Law:" in ax for ax in twin.abstracted_axioms))


if __name__ == "__main__":
    unittest.main()
