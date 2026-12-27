"""
AxomAI Evolution Engine - Master Evolution Manager (Phase 7).
Orchestrates the complete closed-loop recursive self-improvement tournament:
Observe -> Failure Detection -> Hypothesis Formulation -> Domain-Agnostic Candidate Synthesis ->
Sandbox Compilation -> Statistical Multi-Run Benchmark Battery -> Regression Detection ->
Canary Promotion / Rollback -> Episodic Memory Consolidation & Versioned Cognition Ledger.
"""

import time
from typing import Dict, Any, List, Optional, Callable
from datetime import datetime, timezone
from axomai.evolution.failure_detector import failure_detector
from axomai.evolution.hypothesis_engine import hypothesis_engine
from axomai.evolution.experiment_manager import experiment_manager, EvolutionTarget
from axomai.metamorphosis.self_patcher import self_patcher
from axomai.evaluation import EvaluationHarness, RegressionDetector, AXOMIQBenchmark, axomiq_benchmark
from axomai.memory.episodic_memory import episodic_memory
from axomai.cognition.self_model import self_model

class EvolutionManager:
    """Master manager for autonomous domain-agnostic recursive self-evolution and code metamorphosis."""

    def __init__(
        self,
        evaluation_harness: Optional[EvaluationHarness] = None,
        regression_detector: Optional[RegressionDetector] = None,
        axomiq_benchmark_runner: Optional[AXOMIQBenchmark] = None,
        orchestrator_callable: Optional[Callable[[str], str]] = None,
        max_generalization_gap_pct: float = 35.0,
    ):
        self.evolution_cycles: List[Dict[str, Any]] = []
        self.lab = experiment_manager
        self.evaluation_harness = evaluation_harness or EvaluationHarness()
        self.regression_detector = regression_detector or RegressionDetector()
        self._axomiq_explicit = axomiq_benchmark_runner is not None
        self.axomiq_benchmark = axomiq_benchmark_runner or axomiq_benchmark
        self.orchestrator_callable = orchestrator_callable
        self.max_generalization_gap_pct = max_generalization_gap_pct

    def mine_self_model_targets(self) -> List[Dict[str, Any]]:
        """
        Mines SelfModel.known_failure_modes and SelfModel.get_capability_vulnerabilities()
        into structured evolution anomaly records.
        """
        mined: List[Dict[str, Any]] = []

        for idx, fm in enumerate(getattr(self_model, "known_failure_modes", []) or []):
            domain = str(fm.get("domain") or "general")
            mined.append({
                "anomaly_id": f"self_failure_{idx + 1:03d}",
                "type": "SELF_MODEL_FAILURE_MODE",
                "agent_id": "cognitive_core",
                "target_query_pattern": domain,
                "root_cause_context": str(fm.get("context") or "Recorded failure mode in SelfModel."),
                "mitigation_hint": str(fm.get("mitigation") or ""),
                "source": "SelfModel.known_failure_modes",
            })

        try:
            vulnerabilities = self_model.get_capability_vulnerabilities()
        except Exception:
            vulnerabilities = []

        for idx, vuln in enumerate(vulnerabilities):
            cap = str(vuln.get("capability") or "general")
            acc = vuln.get("accuracy_pct", 0.0)
            reason = str(vuln.get("reason") or "SUB_PAR_ACCURACY")
            mined.append({
                "anomaly_id": f"self_vuln_{idx + 1:03d}",
                "type": "CAPABILITY_VULNERABILITY",
                "agent_id": "cognitive_core",
                "target_query_pattern": cap,
                "root_cause_context": f"{reason} (accuracy={acc}%)",
                "accuracy_pct": acc,
                "source": "SelfModel.get_capability_vulnerabilities",
            })

        return mined

    def _rollback_lab_promotion(self, target_id: str) -> None:
        """Reverts lab version and ledger entry when a promotion gate rejects a candidate."""
        if self.lab.improvement_history:
            last_entry = self.lab.improvement_history[-1]
            if last_entry.get("target_id") == target_id and last_entry.get("promoted"):
                last_entry["promoted"] = False
                last_entry["regression_gate_rejected"] = True
                self.lab.cognitive_version = last_entry.get(
                    "baseline_version", self.lab.cognitive_version
                )
                self.lab.improvements_count = max(0, self.lab.improvements_count - 1)
                self.lab._save_ledger()

    def run_self_evolution_cycle(
        self,
        simulated_failure: Optional[Dict[str, Any]] = None,
        custom_target: Optional[EvolutionTarget] = None
    ) -> Dict[str, Any]:
        """
        Executes a complete autonomous evolution cycle across any target module or algorithm.
        """
        now = datetime.now(timezone.utc).isoformat()

        # 1. Failure / Bottleneck Detection (FailureDetector -> SelfModel vulnerabilities -> fallback)
        unresolved = failure_detector.get_unresolved_weaknesses()
        mined_targets = self.mine_self_model_targets()
        if simulated_failure is not None:
            target_failure = simulated_failure
        elif unresolved:
            target_failure = unresolved[-1]
        elif mined_targets:
            target_failure = mined_targets[0]
        else:
            target_failure = {
                "anomaly_id": f"anom_auto_{len(self.evolution_cycles) + 1:03d}",
                "type": "LATENCY_BOTTLENECK",
                "agent_id": "orchestrator",
                "target_query_pattern": "dynamic_analytical_computation",
                "root_cause_context": "Algorithmic execution profile exceeded standard latency SLA.",
                "source": "synthetic_fallback",
            }
        hypotheses = hypothesis_engine.generate_hypotheses(target_failure)

        # 2. Define Domain-Agnostic Evolution Target
        if custom_target:
            target = custom_target
        else:
            # Build flexible target from failure pattern
            domain_name = target_failure.get("target_query_pattern", "general_algorithm")
            baseline_code = (
                "def execute(items=None, multiplier=1.25, **kwargs):\n"
                "    total = 0.0\n"
                "    items = items or [10.0, 20.0, 30.0]\n"
                "    for x in items:\n"
                "        total += float(x) * float(multiplier)\n"
                "    return round(total, 2)\n"
            )
            target = EvolutionTarget(
                target_id=f"evo_target_{len(self.evolution_cycles) + 1:03d}",
                module_name=f"axomai.core.{domain_name}",
                function_name="execute",
                description=f"Autonomous optimization for {domain_name}",
                baseline_code=baseline_code,
                test_inputs=[
                    {"items": [10.0, 20.0, 30.0], "multiplier": 1.25},
                    {"items": [50.0, 100.0], "multiplier": 2.0}
                ],
                expected_outputs=[75.0, 300.0],
                domain=domain_name
            )

        # 3. Execute Experiment via Domain-Agnostic ExperimentManager
        exp_res = self.lab.run_experiment(target)

        # 4. Promotion Gate: EvaluationHarness + AXOMIQBenchmark Generalization Gap + RegressionDetector
        promoted = bool(exp_res.get("promoted"))
        eval_report: Optional[Dict[str, Any]] = None
        axomiq_report: Optional[Dict[str, Any]] = None
        regression_verdict: Dict[str, Any] = {
            "decision": "SKIPPED_NO_CANDIDATE",
            "passed": False,
            "reason": "No candidate passed statistical experiment benchmark.",
        }
        status = "REVERTED_BASELINE_PRESERVED"

        if promoted:
            eval_report = self.evaluation_harness.run_benchmark(
                version_tag=exp_res.get("cognitive_version", "candidate")
            )
            regression_verdict = self.regression_detector.compare_and_decide(eval_report)

            gen_gate_passed = True
            if self.orchestrator_callable is not None or self._axomiq_explicit:
                callable_fn = self.orchestrator_callable or (lambda prompt: f"Response: {prompt}")
                axomiq_report = self.axomiq_benchmark.evaluate_generalization_gate(
                    callable_fn,
                    max_gap_pct=self.max_generalization_gap_pct,
                )
                gen_gate_passed = bool(axomiq_report.get("generalization_gate_passed", False))
            elif "generalization_gap_pct" in eval_report:
                gap = float(eval_report["generalization_gap_pct"])
                gen_gate_passed = gap <= self.max_generalization_gap_pct
                axomiq_report = {
                    "generalization_gap_pct": gap,
                    "max_allowed_gap_pct": self.max_generalization_gap_pct,
                    "generalization_gate_passed": gen_gate_passed,
                    "gate_reason": (
                        "NOMINAL_GENERALIZATION"
                        if gen_gate_passed
                        else f"Generalization Gap {gap}% exceeds max allowed {self.max_generalization_gap_pct}%."
                    ),
                }

            if regression_verdict.get("passed", False) and gen_gate_passed:
                status = "HOT_PATCH_VERIFIED_AND_APPLIED"
            elif not regression_verdict.get("passed", False):
                promoted = False
                status = "REVERTED_BY_REGRESSION_GATE"
                self._rollback_lab_promotion(target.target_id)
            else:
                promoted = False
                status = "REVERTED_BY_GENERALIZATION_GATE"
                self._rollback_lab_promotion(target.target_id)

        # 5. Wrap result in full evolution telemetry
        cycle_id = f"evo_cycle_{len(self.evolution_cycles) + 1:04d}"
        cycle_record = {
            "evolution_cycle_id": cycle_id,
            "timestamp": now,
            "duration_ms": exp_res["latency_total_ms"],
            "target_id": target.target_id,
            "domain": target.domain,
            "failure_source": target_failure.get("source", "failure_detector" if unresolved else "simulated"),
            "mined_vulnerabilities_count": len(mined_targets),
            "promoted": promoted,
            "cognitive_version": self.lab.cognitive_version,
            "baseline_metrics": exp_res["baseline_metrics"],
            "winner": exp_res["winner"],
            "hypotheses_considered": len(hypotheses),
            "total_candidates_evaluated": len(exp_res["candidates_evaluated"]),
            "evaluation_report": eval_report,
            "axomiq_report": axomiq_report,
            "regression_verdict": regression_verdict,
            "improvement_ledger_status": "RECORDED_IN_LEDGER",
            "status": status,
        }

        self.evolution_cycles.append(cycle_record)
        return cycle_record

    def get_evolution_telemetry(self) -> Dict[str, Any]:
        """Returns comprehensive evolution and versioned cognition telemetry."""
        ledger = self.lab.get_ledger_summary()
        return {
            "total_cycles_executed": len(self.evolution_cycles),
            "cognitive_version": ledger["cognitive_version"],
            "total_improvements": ledger["total_autonomous_improvements"],
            "recent_cycles": self.evolution_cycles[-3:],
            "ledger_summary": ledger
        }

evolution_manager = EvolutionManager()
