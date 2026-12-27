"""Phase 21 unit tests for cognition, memory, learning, and evolution fixes."""

import ast
import concurrent.futures
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from axomai.cognition.belief_manager import belief_manager
from axomai.cognition.war_game_simulator import WarGameSimulator
from axomai.core.sandbox_runner import validate_python_ast
from axomai.evolution.active_researcher import ActiveResearcher
from axomai.evolution.experiment_manager import EvolutionTarget, ExperimentManager
from axomai.learning.prediction_engine import PredictionEngine
from axomai.memory.episodic_memory import EpisodicMemory
from axomai.memory.memory_consolidator import MemoryConsolidator
from axomai.memory.semantic_graph_memory import SemanticGraphMemory


class TestAxomAIPhase21CognitionMem(unittest.TestCase):
    """Verifies Part 1 fixes across cognition, memory, learning, and evolution."""

    def test_active_researcher_offline_does_not_inject_high_conf_fact_and_uses_add_temporal_fact(self) -> None:
        researcher = ActiveResearcher()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            temp_graph = SemanticGraphMemory(db_path=Path(tmp) / "graph.db")
            fake_llm = SimpleNamespace(is_available=False)
            with (
                patch("axomai.core.llm.llm_brain", fake_llm),
                patch("axomai.evolution.active_researcher.semantic_graph_memory", temp_graph),
            ):
                dossier = researcher.conduct_active_research("Quantum Photonic Interconnects")

        belief_id = dossier["epistemic_belief_registered"]
        belief = belief_manager.beliefs[belief_id]
        self.assertNotEqual(belief.epistemic_type, "FACT")
        self.assertLess(belief.confidence, 0.6)
        self.assertTrue(all(f["confidence"] < 0.6 for f in dossier["findings"]))

    def test_active_researcher_logs_warning_on_graph_error(self) -> None:
        researcher = ActiveResearcher()
        fake_llm = SimpleNamespace(is_available=False)
        with (
            patch("axomai.core.llm.llm_brain", fake_llm),
            patch("axomai.evolution.active_researcher.semantic_graph_memory") as mock_graph,
            self.assertLogs("axomai.evolution.active_researcher", level="WARNING") as cm,
        ):
            mock_graph.add_temporal_fact.side_effect = RuntimeError("db locked")
            researcher.conduct_active_research("Cryogenic Memory")
        self.assertTrue(any("db locked" in msg for msg in cm.output))

    def test_memory_consolidator_works_for_non_assam_episodes(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "mem.db"
            ep_mem = EpisodicMemory(db_path=db_path)
            ep_mem.clear_all_memory()
            sem_mem = SemanticGraphMemory(db_path=db_path)
            sem_mem.clear_all_memory()

            ep_mem.record_episode(
                query="Optimize European rail freight routing",
                agent_id="z12_athena",
                outcome_status="OPTIMAL",
                reward_score=0.93,
                reflection="Intermodal rail cut transit variance by 18%.",
                lesson_learned="Prefer intermodal electric rail corridors for high-density European freight.",
            )

            with (
                patch("axomai.memory.memory_consolidator.episodic_memory", ep_mem),
                patch("axomai.memory.memory_consolidator.semantic_graph_memory", sem_mem),
            ):
                res = MemoryConsolidator().consolidate(min_reward=0.80, limit=10)

            self.assertEqual(res["status"], "CONSOLIDATION_COMPLETE")
            self.assertEqual(res["episodes_reviewed"], 1)
            self.assertEqual(res["facts_promoted"], 1)

    def test_episodic_memory_concurrent_record_unique_ids(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ep_mem = EpisodicMemory(db_path=Path(tmp) / "concurrent_ep.db")
            ep_mem.clear_all_memory()

            def _worker(idx: int) -> str:
                out = ep_mem.record_episode(
                    query=f"Concurrent task {idx}",
                    agent_id="z4",
                    outcome_status="OPTIMAL",
                    reward_score=0.9,
                    reflection="No collision",
                    lesson_learned=f"Lesson {idx}",
                )
                return out["episode_id"]

            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                ids = list(pool.map(_worker, range(24)))

            self.assertEqual(len(set(ids)), 24)
            self.assertEqual(ep_mem.get_stats()["total_episodes"], 24)

    def test_semantic_graph_add_entity_deterministic_sha256(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sem_mem = SemanticGraphMemory(db_path=Path(tmp) / "sem.db")
            res1 = sem_mem.add_entity("  Quantum   Ledger ", "TECHNOLOGY")
            res2 = sem_mem.add_entity("quantum   ledger", "TECHNOLOGY")
            expected_digest = hashlib.sha256("quantum   ledger".encode("utf-8")).hexdigest()[:12]
            self.assertEqual(res1["entity_id"], f"ent_{expected_digest}")
            self.assertEqual(res1["entity_id"], res2["entity_id"])

    def test_prediction_engine_thread_safety_and_error_logging(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with patch("axomai.learning.prediction_engine.settings.STORAGE_DIR", Path(tmp)):
                pe = PredictionEngine()

                def _emit(i: int) -> str:
                    p = pe.emit_prediction(
                        domain="quant",
                        target_entity=f"asset_{i}",
                        hypothesis="Mean reversion",
                        predicted_outcome="UP",
                        confidence=0.8,
                    )
                    return p.prediction_id

                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                    pids = list(pool.map(_emit, range(18)))

                self.assertEqual(len(set(pids)), 18)
                self.assertEqual(pe.prediction_counter, 18)

                with (
                    patch("builtins.open", side_effect=OSError("disk full")),
                    self.assertLogs("axomai.learning.prediction_engine", level="WARNING") as cm,
                ):
                    pe.emit_prediction("quant", "asset_x", "H", "UP", 0.7)
                self.assertTrue(any("disk full" in msg for msg in cm.output))

    def test_war_game_simulator_incorporates_metric_trajectories(self) -> None:
        baseline_wm = SimpleNamespace(metric_trajectories={})
        stressed_wm = SimpleNamespace(
            metric_trajectories={
                "fx_volatility": [
                    {"timestamp": 1.0, "value": 100.0, "uncertainty": 0.15},
                    {"timestamp": 2.0, "value": 135.0, "uncertainty": 0.25},
                ]
            }
        )
        base_sim = WarGameSimulator(world_m=baseline_wm).simulate_strategic_futures("Export Hedging", num_scenarios=3)
        stressed_sim = WarGameSimulator(world_m=stressed_wm).simulate_strategic_futures("Export Hedging", num_scenarios=3)

        self.assertEqual(base_sim["world_model_metrics_used"], [])
        self.assertEqual(stressed_sim["world_model_metrics_used"], ["fx_volatility"])
        self.assertGreater(stressed_sim["world_model_risk_adjustment"], 0.0)
        self.assertLess(stressed_sim["composite_resilience_index"], base_sim["composite_resilience_index"])

    def test_experiment_manager_synthesizes_distinct_valid_variants(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with patch("axomai.evolution.experiment_manager.settings.STORAGE_DIR", Path(tmp)):
                em = ExperimentManager()
                target = EvolutionTarget(
                    target_id="t_math",
                    module_name="math_mod",
                    function_name="execute",
                    description="Compute weighted score",
                    baseline_code="def execute(x, y):\n    return round(x * 0.6 + y * 0.4, 3)\n",
                    test_inputs=[{"x": 10, "y": 20}],
                    expected_outputs=[14.0],
                )
                variants = em._synthesize_candidate_variants(target)

        self.assertEqual(len(variants), 3)
        codes = [v.code for v in variants]
        self.assertEqual(len(set(codes)), 3)
        for v in variants:
            ast.parse(v.code)
            validate_python_ast(v.code)
            ns: dict = {}
            exec(v.code, ns)
            self.assertEqual(ns["execute"](x=10, y=20), 14.0)


if __name__ == "__main__":
    unittest.main()
