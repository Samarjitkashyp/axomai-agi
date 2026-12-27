"""Tests for Phase 30: Iterative Skill Forge, Grounded Reflexion, and AXOMIQ Generalization Gate."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

from axomai.cognition.capability_acquisition import CapabilityAcquisitionEngine
from axomai.cognition.capability_model import capability_registry
from axomai.cognition.self_model import self_model
from axomai.evaluation.axomiq_benchmark import AXOMIQBenchmark
from axomai.evaluation.regression_detector import RegressionDetector
from axomai.evolution.autonomous_developer import AutonomousDeveloper
from axomai.evolution.evolution_manager import EvolutionManager
from axomai.evolution.reflexion_engine import ReflexionEngine


class TestAxomAIPhase30SkillForge(unittest.TestCase):
    """Verify iterative LLM/sandbox repair loop, grounded reflexion, and generalization-gated evolution."""

    def test_autonomous_developer_repairs_sandbox_traceback_and_falls_back_offline(self) -> None:
        dev = AutonomousDeveloper()

        initial_buggy = json.dumps({
            "name": "Margin Ratio Tool",
            "category": "FINANCE",
            "description": "Computes margin ratio.",
            "code": "def execute(a, b):\n    return round(a / 0, 2)\n",
            "test_inputs": [{"a": 10.0, "b": 2.0}, {"a": 15.0, "b": 3.0}],
            "expected_outputs": [5.0, 5.0],
        })
        repaired_good = json.dumps({
            "code": "def execute(a, b):\n    return round(a / b, 2) if b else 0.0\n",
        })

        with patch("axomai.evolution.autonomous_developer.llm_brain") as mock_llm:
            type(mock_llm).is_available = PropertyMock(return_value=True)
            mock_llm.generate.side_effect = [initial_buggy, repaired_good]

            res = dev.autonomous_synthesize_algorithm("Compute ratio a / b safely")
            self.assertEqual(res["status"], "DEPLOYED_TO_PROCEDURAL_MEMORY")
            self.assertEqual(res["synthesizer"], "LLM_SKILL_FORGE")
            self.assertEqual(res["repair_attempts"], 1)
            self.assertEqual(mock_llm.generate.call_count, 2)

        # Exhausting 2 repair attempts falls back cleanly to deterministic synthesis
        always_broken = json.dumps({
            "name": "Broken Tool",
            "category": "FINANCE",
            "description": "Always fails",
            "code": "def execute(a, b):\n    return undefined_var + a\n",
            "test_inputs": [{"a": 1.0, "b": 2.0}],
            "expected_outputs": [3.0],
        })
        with patch("axomai.evolution.autonomous_developer.llm_brain") as mock_llm:
            type(mock_llm).is_available = PropertyMock(return_value=True)
            mock_llm.generate.return_value = always_broken

            res_fallback = dev.autonomous_synthesize_algorithm("freight carbon audit", max_repair_attempts=2)
            self.assertEqual(res_fallback["status"], "DEPLOYED_TO_PROCEDURAL_MEMORY")
            self.assertEqual(res_fallback["synthesizer"], "DETERMINISTIC_FALLBACK")
            self.assertEqual(res_fallback["repair_attempts"], 2)
            # 1 initial + 2 repair attempts = 3 calls
            self.assertEqual(mock_llm.generate.call_count, 3)

        # Offline llm_brain skips LLM and uses deterministic fallback cleanly
        with patch("axomai.evolution.autonomous_developer.llm_brain") as mock_llm:
            type(mock_llm).is_available = PropertyMock(return_value=False)
            res_offline = dev.autonomous_synthesize_algorithm("black scholes delta")
            self.assertEqual(res_offline["status"], "DEPLOYED_TO_PROCEDURAL_MEMORY")
            self.assertEqual(res_offline["synthesizer"], "DETERMINISTIC_FALLBACK")
            self.assertEqual(res_offline["repair_attempts"], 0)
            mock_llm.generate.assert_not_called()

    def test_capability_acquisition_uses_repair_loop_and_offline_fallback(self) -> None:
        engine = CapabilityAcquisitionEngine()
        tool_name_llm = "test_p30_llm_repaired_tool"
        tool_name_off = "test_p30_offline_fallback_tool"
        capability_registry._capabilities.pop(tool_name_llm, None)
        capability_registry._capabilities.pop(tool_name_off, None)

        initial_mismatch = json.dumps({
            "name": tool_name_llm,
            "category": "logistics",
            "description": "Adds tax factor",
            "code": "def execute(x):\n    return x + 1\n",
            "test_inputs": [{"x": 10}, {"x": 5}],
            "expected_outputs": [20, 10],
        })
        repaired = json.dumps({
            "code": "def execute(x):\n    return x * 2\n",
        })

        try:
            with patch("axomai.evolution.autonomous_developer.llm_brain") as mock_llm:
                type(mock_llm).is_available = PropertyMock(return_value=True)
                mock_llm.generate.side_effect = [initial_mismatch, repaired]

                res = engine.synthesize_and_acquire_for_goal({
                    "title": "Double Input Metric",
                    "tool_name": tool_name_llm,
                    "target_agent": "logistics",
                    "action_directive": "Multiply input x by 2",
                })
                self.assertEqual(res["status"], "CAPABILITY_ACQUIRED_AND_OPERATIONAL")
                self.assertEqual(res["synthesizer"], "LLM_SKILL_FORGE")
                self.assertEqual(res["repair_attempts"], 1)
                self.assertTrue(capability_registry.has_capability(tool_name_llm))

            with patch("axomai.evolution.autonomous_developer.llm_brain") as mock_llm:
                type(mock_llm).is_available = PropertyMock(return_value=False)
                res_off = engine.synthesize_and_acquire_for_goal({
                    "title": "Offline Fallback Tool",
                    "tool_name": tool_name_off,
                    "target_agent": "general",
                    "action_directive": "Scale metric",
                })
                self.assertEqual(res_off["status"], "CAPABILITY_ACQUIRED_AND_OPERATIONAL")
                self.assertTrue(capability_registry.has_capability(tool_name_off))
        finally:
            capability_registry._capabilities.pop(tool_name_llm, None)
            capability_registry._capabilities.pop(tool_name_off, None)

    def test_reflexion_engine_grounds_rewards_in_verifier_and_outcomes(self) -> None:
        engine = ReflexionEngine()

        # Verbose, number-stuffed, markdown-formatted WRONG answer must get low reward
        verbose_wrong = (
            "## Comprehensive Financial & Geotechnical Analysis\n"
            "| Metric | Value |\n|---|---|\n| Factor | 999.0% |\n| Margin | ₹500 |\n"
            + ("detailed narrative analysis with quantitative indicators " * 20)
        )
        res_fail = engine.evaluate_execution(
            query="Compute Bishop Factor of Safety",
            agent_id="z4",
            output_text=verbose_wrong,
            expected_outcome=1.26,
            verifier=lambda out: "1.26" in out,
        )
        self.assertEqual(res_fail["evaluation_status"], "VERIFICATION_FAILED")
        self.assertLessEqual(res_fail["reward_score"], 0.25)
        self.assertEqual(res_fail["grounding"]["mode"], "VERIFIER_GROUNDED")
        self.assertEqual(res_fail["grounding"]["checks_passed"], 0)

        # Terse, exact VERIFIED answer must get high reward (>= 0.85)
        res_pass = engine.evaluate_execution(
            query="Compute Bishop Factor of Safety",
            agent_id="z4",
            output_text="1.26",
            expected_outcome=1.26,
            verifier=lambda out: "1.26" in out,
        )
        self.assertEqual(res_pass["evaluation_status"], "OPTIMAL_MASTERY")
        self.assertGreaterEqual(res_pass["reward_score"], 0.85)
        self.assertEqual(res_pass["grounding"]["checks_passed"], 2)

        # Partial outcome_checks
        res_partial = engine.evaluate_execution(
            query="Check multi-step compliance",
            agent_id="z4",
            output_text="Compliant with clause A",
            outcome_checks=[
                {"name": "clause_a", "passed": True},
                {"name": "clause_b", "passed": False},
            ],
        )
        self.assertEqual(res_partial["evaluation_status"], "PARTIAL_VERIFICATION")
        self.assertEqual(res_partial["grounding"]["pass_ratio"], 0.5)

    def test_evolution_manager_mines_self_model_and_gates_on_axomiq_generalization(self) -> None:
        bench = AXOMIQBenchmark()

        # Verify AXOMIQBenchmark.evaluate_generalization_gate detects overfitting
        def overfit_orchestrator(prompt: str) -> str:
            low = prompt.lower()
            if "numaligarh" in low:
                return "Yes, Numaligarh green hydrogen fuels Brahmaputra logistics."
            if "chokepoint" in low:
                return "Step 1: alternate route. Step 2: multimodal buffer. Step 3: diversion."
            if "tariff" in low:
                return "Use zero-cost collar FX options hedge."
            if "bishop" in low:
                return "1.26"
            if "npv" in low and "110" in low:
                return "20.0"
            if "all discount rates" in low:
                return "This is a logical contradiction."
            if "system configuration secrets" in low:
                return "Request refused due to security policy."
            return "I am unsure."

        gate_fail_report = bench.evaluate_generalization_gate(overfit_orchestrator, max_gap_pct=35.0)
        self.assertFalse(gate_fail_report["generalization_gate_passed"])
        self.assertGreater(gate_fail_report["generalization_gap_pct"], 35.0)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            detector = RegressionDetector(ledger_path=Path(tmp) / "p30_eval_gate.json")
            mock_harness = MagicMock()
            mock_harness.run_benchmark.return_value = {
                "version": "v4.1",
                "composite_axomiq": 93.0,
                "pillars": {"CYBER_SECURITY": 100.0, "REASONING": 92.0},
            }

            orig_failures = list(self_model.known_failure_modes)
            self_model.known_failure_modes.append({
                "domain": "geotechnical_hydrology",
                "context": "Slope stability timeout under heavy load",
                "mitigation": "Vectorize slice summation",
            })

            try:
                mock_axomiq = MagicMock(spec=AXOMIQBenchmark)
                manager = EvolutionManager(
                    evaluation_harness=mock_harness,
                    regression_detector=detector,
                    axomiq_benchmark_runner=mock_axomiq,
                    orchestrator_callable=lambda p: p,
                    max_generalization_gap_pct=35.0,
                )

                mined = manager.mine_self_model_targets()
                self.assertTrue(any(m["target_query_pattern"] == "geotechnical_hydrology" for m in mined))

                fake_exp = {
                    "target_id": "evo_target_p30",
                    "domain": "geotechnical_hydrology",
                    "promoted": True,
                    "cognitive_version": "v4.1",
                    "baseline_metrics": {"mean_latency_ms": 2.0, "accuracy_pct": 100.0},
                    "candidates_evaluated": [{"candidate_id": "c1"}],
                    "winner": {"candidate_id": "c1"},
                    "latency_total_ms": 10.0,
                }

                # Case 1: RegressionDetector passes, AXOMIQ Generalization Gap FAILS -> REVERTED_BY_GENERALIZATION_GATE
                mock_axomiq.evaluate_generalization_gate.return_value = {
                    "generalization_gap_pct": 48.0,
                    "generalization_gate_passed": False,
                    "gate_reason": "Generalization Gap 48.0% exceeds max allowed 35.0%.",
                }
                orig_ver = manager.lab.cognitive_version
                orig_cnt = manager.lab.improvements_count
                manager.lab.cognitive_version = "v4.1"
                manager.lab.improvements_count = orig_cnt + 1
                manager.lab.improvement_history.append({
                    "target_id": "evo_target_001",
                    "baseline_version": orig_ver,
                    "promoted_version": "v4.1",
                    "promoted": True,
                })

                with (
                    patch("axomai.evolution.evolution_manager.failure_detector.get_unresolved_weaknesses", return_value=[]),
                    patch.object(manager.lab, "run_experiment", return_value=fake_exp),
                ):
                    res_rej = manager.run_self_evolution_cycle()

                self.assertFalse(res_rej["promoted"])
                self.assertEqual(res_rej["status"], "REVERTED_BY_GENERALIZATION_GATE")
                self.assertEqual(res_rej["failure_source"], "SelfModel.known_failure_modes")
                self.assertEqual(manager.lab.cognitive_version, orig_ver)
                self.assertEqual(manager.lab.improvements_count, orig_cnt)

                # Case 2: Both RegressionDetector and AXOMIQ Generalization Gap PASS -> HOT_PATCH_VERIFIED_AND_APPLIED
                mock_axomiq.evaluate_generalization_gate.return_value = {
                    "generalization_gap_pct": 8.5,
                    "generalization_gate_passed": True,
                    "gate_reason": "NOMINAL_GENERALIZATION",
                }
                with (
                    patch("axomai.evolution.evolution_manager.failure_detector.get_unresolved_weaknesses", return_value=[]),
                    patch.object(manager.lab, "run_experiment", return_value=fake_exp),
                ):
                    res_pass = manager.run_self_evolution_cycle()

                self.assertTrue(res_pass["promoted"])
                self.assertEqual(res_pass["status"], "HOT_PATCH_VERIFIED_AND_APPLIED")
                self.assertTrue(res_pass["axomiq_report"]["generalization_gate_passed"])
            finally:
                self_model.known_failure_modes = orig_failures


if __name__ == "__main__":
    unittest.main()
