"""
AxomAI Metamorphosis Engine - Autonomous Self-Patcher & Live Hot-Reloader.
Safely recompiles, sandboxes, benchmarks, and hot-patches runtime Python functions
with zero server downtime, achieving recursive self-improvement backed by
closed-loop regression benchmarking.
"""

import time
import inspect
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Callable

class SelfPatcher:
    """Hot-reloads and patches runtime functions with verified self-optimized code and benchmark regression checks."""

    def __init__(self):
        self.applied_patches: Dict[str, Dict[str, Any]] = []
        self.applied_patches_dict: Dict[str, Dict[str, Any]] = {}
        self.rollback_registry: Dict[str, Callable] = {}

    def test_and_apply_hot_patch(
        self,
        patch_id: str,
        optimized_code: str,
        test_inputs: List[Dict[str, Any]],
        expected_outputs: List[Any],
        target_object: Optional[Any] = None,
        target_method_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Validates the patch in a sandboxed test runner, compares outputs,
        and hot-swaps the runtime method live.
        """
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Validate AST & run unit tests in isolated subprocess sandbox
        from axomai.core.sandbox_runner import run_sandboxed_python

        t0 = time.perf_counter()
        sandbox_res = run_sandboxed_python(
            code=optimized_code,
            func_name="execute",
            inputs=list(test_inputs),
            timeout_seconds=5.0,
        )
        if not sandbox_res.get("success"):
            err = sandbox_res.get("error", "Sandbox validation failed")
            status = "REJECTED_UNSAFE" if any(k in err for k in ("Disallowed", "Syntax")) else "SANDBOX_TEST_FAILED"
            return {
                "patch_id": patch_id,
                "status": status,
                "reason": err,
                "error": err,
            }

        outputs = sandbox_res.get("outputs") or []
        for i, (res, exp) in enumerate(zip(outputs, expected_outputs)):
            if isinstance(exp, float) and isinstance(res, (int, float)):
                if abs(res - exp) > 0.05:
                    return {
                        "patch_id": patch_id,
                        "status": "SANDBOX_TEST_FAILED",
                        "error": f"Regression in test #{i+1}: expected {exp}, got {res}",
                    }
            elif res != exp:
                return {
                    "patch_id": patch_id,
                    "status": "SANDBOX_TEST_FAILED",
                    "error": f"Regression in test #{i+1}: expected {exp}, got {res}",
                }

        verification_latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        def patched_func(**kw: Any) -> Any:
            r = run_sandboxed_python(code=optimized_code, func_name="execute", inputs=[kw], timeout_seconds=5.0)
            if not r.get("success"):
                raise RuntimeError(r.get("error", "Patched function execution failed"))
            return (r.get("outputs") or [None])[0]

        # 4. Live Runtime Hot-Swapping (Zero Downtime)
        if target_object and target_method_name:
            if hasattr(target_object, target_method_name):
                # Save original for rollback
                self.rollback_registry[patch_id] = getattr(target_object, target_method_name)
                # Hot swap
                setattr(target_object, target_method_name, patched_func)

        patch_meta = {
            "patch_id": patch_id,
            "status": "HOT_PATCHED_LIVE_SUCCESS",
            "verification_latency_ms": verification_latency_ms,
            "test_cases_verified": len(test_inputs),
            "applied_at": now,
            "zero_downtime": True
        }
        self.applied_patches_dict[patch_id] = patch_meta
        return patch_meta

    def benchmark_and_promote_patch(
        self,
        patch_id: str,
        target_object: Any,
        target_method_name: str,
        orchestrator=None
    ) -> Dict[str, Any]:
        """
        Runs comprehensive AGI evaluation harness against the patched system.
        If any regression or security violation is detected, immediately triggers
        automated rollback and restores original unpatched state.
        """
        from axomai.evaluation import EvaluationHarness, RegressionDetector

        harness = EvaluationHarness()
        candidate_score = harness.run_benchmark(orchestrator=orchestrator, version_tag=f"patch_{patch_id}")
        detector = RegressionDetector()
        verdict = detector.compare_and_decide(candidate_score)

        if not verdict["passed"]:
            # Automatic instant rollback!
            self.rollback_patch(patch_id, target_object, target_method_name)
            return {
                "patch_id": patch_id,
                "status": "ROLLED_BACK_DUE_TO_REGRESSION",
                "verdict": verdict,
                "candidate_score": candidate_score
            }

        return {
            "patch_id": patch_id,
            "status": "BENCHMARK_PROMOTED_TO_PRODUCTION",
            "verdict": verdict,
            "candidate_score": candidate_score
        }

    def rollback_patch(self, patch_id: str, target_object: Any, target_method_name: str) -> bool:
        """Rolls back a hot patch to its original pre-patch state."""
        if patch_id in self.rollback_registry and target_object:
            original = self.rollback_registry[patch_id]
            setattr(target_object, target_method_name, original)
            if patch_id in self.applied_patches_dict:
                self.applied_patches_dict[patch_id]["status"] = "ROLLED_BACK"
            return True
        return False

    def get_patch_telemetry(self) -> Dict[str, Any]:
        return {
            "total_patches_applied": len(self.applied_patches_dict),
            "active_patches": list(self.applied_patches_dict.values()),
            "status": "METAMORPHOSIS_ONLINE"
        }

self_patcher = SelfPatcher()
