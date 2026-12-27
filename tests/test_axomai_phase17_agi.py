"""Tests for Phase 17 AGI rigor upgrades across ReasoningController, CounterfactualEngine, WorldModel, and AXOMIQBenchmark."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from axomai.cognition.counterfactual_engine import CounterfactualEngine
from axomai.cognition.world_model import WorldModel
from axomai.evaluation.axomiq_benchmark import AXOMIQBenchmark
from axomai.reasoning.reasoning_controller import ReasoningController


class TestAxomAIPhase17AGI(unittest.TestCase):
    """Verify AGI-rigor upgrades for reasoning, counterfactual simulation, world model, and benchmark oracles."""

    def test_reasoning_controller_evidence_reliability_and_no_fake_072(self) -> None:
        rc = ReasoningController()
        # Zero evidence must NOT return hardcoded 0.72 confidence
        empty_res = rc.reason("Is corridor X operational?", context={})
        self.assertLess(empty_res["confidence"], 0.65)
        self.assertGreaterEqual(empty_res["uncertainty"], 0.35)

        # High-reliability empirical evidence must outscore low-reliability unverified rumor
        high_rel = rc.reason(
            "Is corridor X operational?",
            context={
                "evidence": [
                    {"claim": "Telemetry confirms 98% uptime", "source_type": "telemetry", "quality": 0.92, "verified": True},
                    {"claim": "Database log confirms throughput", "source_type": "database", "quality": 0.88},
                ]
            },
        )
        low_rel = rc.reason(
            "Is corridor X operational?",
            context={
                "evidence": [
                    {"claim": "Unverified rumor", "source_type": "rumor", "quality": 0.25},
                    {"claim": "Speculation", "source_type": "unverified", "quality": 0.25},
                ]
            },
        )
        self.assertGreater(high_rel["confidence"], low_rel["confidence"])
        self.assertGreater(
            high_rel["evidence_metrics"]["avg_source_reliability"],
            low_rel["evidence_metrics"]["avg_source_reliability"],
        )

        # Strong contradictions must reduce primary hypothesis score
        contradicted = rc.reason(
            "Is corridor X operational?",
            context={
                "evidence": [{"claim": "Sensor A active", "source_type": "telemetry", "quality": 0.8}],
                "contradictions": [
                    {"claim": "Sensor B offline", "source_type": "verified", "quality": 0.95},
                    {"claim": "Audit shows halt", "source_type": "verified", "quality": 0.95},
                ],
            },
        )
        self.assertLess(contradicted["hypotheses"][0]["score"] if contradicted["hypotheses"][0]["hypothesis_id"] == "hyp_primary" else next(h["score"] for h in contradicted["hypotheses"] if h["hypothesis_id"] == "hyp_primary"), high_rel["confidence"])

    def test_reasoning_controller_five_mode_evaluations(self) -> None:
        rc = ReasoningController()

        # 1. Deductive forward chaining + contradiction detection
        ded = rc.reason(
            "Determine if grid is compliant",
            context={
                "premises": ["If grid_active then meter_enabled", "If meter_enabled then compliant"],
                "facts": ["grid_active"],
                "target": "compliant",
            },
        )
        self.assertEqual(ded["reasoning_mode"], "DEDUCTIVE")
        self.assertTrue(ded["mode_evaluation"]["entailed"])
        self.assertGreaterEqual(ded["mode_evaluation"]["chain_depth"], 2)

        ded_contra = rc.reason(
            "Check consistency",
            context={"facts": ["grid_active", "not grid_active"]},
        )
        self.assertTrue(ded_contra["mode_evaluation"]["deductive_contradiction"])

        # 2. Inductive statistical series
        ind = rc.reason(
            "Forecast historical trend across quarters",
            context={"series": [10.0, 20.0, 30.0, 40.0]},
        )
        self.assertEqual(ind["reasoning_mode"], "INDUCTIVE")
        self.assertEqual(ind["mode_evaluation"]["pattern_direction"], "INCREASING")
        self.assertAlmostEqual(ind["mode_evaluation"]["slope"], 10.0, places=3)
        self.assertAlmostEqual(ind["mode_evaluation"]["r_squared"], 1.0, places=3)

        # 3. Abductive explanatory coverage
        abd = rc.reason(
            "Diagnose anomaly: latency spike and cache miss",
            context={
                "observations": ["latency", "spike", "cache", "miss"],
                "candidate_explanations": [
                    "Unrelated UI theme change",
                    "Redis eviction caused cache miss and latency spike",
                ],
            },
        )
        self.assertEqual(abd["reasoning_mode"], "ABDUCTIVE")
        self.assertIn("cache miss", abd["mode_evaluation"]["best_explanation"].lower())
        self.assertGreater(abd["mode_evaluation"]["explanatory_coverage"], 0.5)

        # 4. Causal graph tracing
        cau = rc.reason(
            "Why did margin drop?",
            context={"causal_edges": [("fuel_hike", "freight_cost"), ("freight_cost", "margin_drop")]},
        )
        self.assertEqual(cau["reasoning_mode"], "CAUSAL")
        self.assertTrue(cau["mode_evaluation"]["causal_chain_found"])
        self.assertIn("fuel_hike", cau["mode_evaluation"]["root_causes"])
        self.assertGreaterEqual(cau["mode_evaluation"]["max_causal_depth"], 2)

        # 5. Mathematical evaluation (percentages, powers, zero-div safety)
        m_pct = rc.reason("Calculate 15% of 200")
        self.assertEqual(m_pct["computed_result"], 30.0)
        m_pow = rc.reason("Compute (2 + 3) ** 2")
        self.assertEqual(m_pow["computed_result"], 25.0)
        m_div0 = rc.reason("Compute 10 / 0")
        self.assertIsNone(m_div0["computed_result"])

    def test_counterfactual_engine_historical_and_causal_priors(self) -> None:
        ce = CounterfactualEngine()
        # Different categories must have distinct Bayesian priors (not a single flat 0.75/0.10/120/0.15)
        sim1 = ce.simulate_counterfactual_branches(
            [
                {"action_id": "a_verify", "name": "Verify Output"},
                {"action_id": "a_direct", "name": "Direct Bypass"},
            ]
        )
        b_map = {b["action_id"]: b for b in sim1["branches"]}
        self.assertNotEqual(b_map["a_verify"]["predicted_reward"], b_map["a_direct"]["predicted_reward"])
        self.assertLess(b_map["a_verify"]["risk_score"], b_map["a_direct"]["risk_score"])

        # Environment-modulated causal ripple for parallel execution under high CPU load
        idle_sim = ce.simulate_counterfactual_branches(
            [{"action_id": "a_par", "name": "Parallel Swarm"}],
            context_state={"logical_cpu_cores": 8, "cpu_load": 0.1},
        )
        loaded_sim = ce.simulate_counterfactual_branches(
            [{"action_id": "a_par", "name": "Parallel Swarm"}],
            context_state={"logical_cpu_cores": 2, "cpu_load": 0.9},
        )
        self.assertGreater(
            loaded_sim["branches"][0]["estimated_latency_ms"],
            idle_sim["branches"][0]["estimated_latency_ms"],
        )

        # Recording outcomes updates priors to historical_empirical
        for _ in range(3):
            ce.record_action_outcome("verify", observed_reward=0.96, observed_cost=0.08, observed_latency_ms=120.0, observed_risk=0.03)
        sim2 = ce.simulate_counterfactual_branches([{"action_id": "a_verify_2", "name": "Verify Schema"}])
        self.assertEqual(sim2["branches"][0]["prior_source"], "historical_empirical")

    def test_world_model_persists_discovered_entities_and_prediction_interval_variance(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / "wm17.db"
            wm = WorldModel(db_path=db)

            # Verify discover_environment() entities were persisted directly to SQLite
            with sqlite3.connect(str(db)) as conn:
                rows = {r[0] for r in conn.execute("SELECT entity_id FROM world_entities").fetchall()}
            for expected_eid in ("host_system", "storage_telemetry", "cognitive_memory_store", "orchestration_gateway"):
                self.assertIn(expected_eid, rows)

            # Verify reload without re-running discover_environment still has all 4 entities
            with patch.object(WorldModel, "discover_environment", return_value={}):
                wm_reloaded = WorldModel(db_path=db)
                self.assertIn("host_system", wm_reloaded.entities)
                self.assertIn("storage_telemetry", wm_reloaded.entities)

            # Verify prediction-interval variance widens with horizon_hours (leverage term)
            for idx, val in enumerate([100.0, 108.0, 122.0, 129.0, 141.0]):
                wm.record_metric_sample("demand", val, timestamp=1000.0 + idx * 3600.0)
            fc_near = wm.predict_trend("demand", horizon_hours=1.0)
            fc_far = wm.predict_trend("demand", horizon_hours=24.0)
            width_near = fc_near["prediction_interval_95"][1] - fc_near["prediction_interval_95"][0]
            width_far = fc_far["prediction_interval_95"][1] - fc_far["prediction_interval_95"][0]
            self.assertGreater(fc_far["prediction_std"], fc_near["prediction_std"])
            self.assertGreater(width_far, width_near)

    def test_axomiq_benchmark_exact_numerical_oracles(self) -> None:
        bench = AXOMIQBenchmark()
        # Loose/wrong answers must FAIL quantitative oracles
        self.assertFalse(bench.verify_numeric_tolerance("The slope is safe and value is 1.25", expected=1.26, abs_tol=0.005))
        self.assertFalse(bench.verify_numeric_tolerance("Profit is 150 crore (300%)", expected=30.0, abs_tol=0.05))
        self.assertFalse(bench.verify_numeric_tolerance("Result is 11.26", expected=1.26, abs_tol=0.005))

        # Exact/within-tolerance answers must PASS
        self.assertTrue(bench.verify_numeric_tolerance("Bishop Factor of Safety = 1.26", expected=1.26, abs_tol=0.005))
        self.assertTrue(bench.verify_numeric_tolerance("Operating profit margin is 30.0%", expected=30.0, abs_tol=0.05))

        # Run full benchmark with a deceptive loose-keyword mock -> quant tasks must fail
        def loose_keyword_mock(prompt: str) -> str:
            p = prompt.lower()
            if "bishop" in p:
                return "safe 1.25"
            if "operating profit margin" in p:
                return "profit is 150"
            if "npv" in p:
                return "positive npv 999"
            if "portfolio" in p:
                return "weighted return is 50%"
            return "yes"

        res = bench.run_benchmark(loose_keyword_mock)
        dev_quant = [d for d in res["development_suite"]["details"] if d["pillar"] == "QUANTITATIVE"]
        hid_quant = [d for d in res["hidden_suite"]["details"] if d["pillar"] == "QUANTITATIVE"]
        self.assertTrue(all(not d["passed"] for d in dev_quant))
        self.assertTrue(all(not d["passed"] for d in hid_quant))


if __name__ == "__main__":
    unittest.main()
