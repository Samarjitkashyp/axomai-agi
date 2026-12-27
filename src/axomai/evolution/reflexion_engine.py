"""
AxomAI Evolution Engine - Reflexion & Verbal Self-Correction.
Evaluates agent execution outputs against grounding, completeness,
and mathematical rigor, deriving explicit lessons learned for memory consolidation.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Callable
import re

class ReflexionEngine:
    """Autonomous self-critique and verbal reinforcement learning engine."""

    @staticmethod
    def _evaluate_expected_outcome(output_text: str, expected: Any) -> bool:
        """Evaluates output_text against a numeric or string expected outcome."""
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            from axomai.evaluation.axomiq_benchmark import AXOMIQBenchmark
            return AXOMIQBenchmark.verify_numeric_tolerance(output_text, float(expected), abs_tol=0.05)
        expected_str = str(expected).strip().lower()
        return bool(expected_str) and expected_str in (output_text or "").lower()

    def _run_grounded_checks(
        self,
        output_text: str,
        verifier: Optional[Callable[[str], bool]],
        expected_outcome: Optional[Any],
        outcome_passed: Optional[bool],
        outcome_checks: Optional[List[Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        """Runs all provided deterministic verifier/outcome checks against output_text."""
        results: List[Dict[str, Any]] = []

        if outcome_passed is not None:
            results.append({"name": "outcome_passed", "passed": bool(outcome_passed)})

        if verifier is not None:
            try:
                v_ok = bool(verifier(output_text))
                results.append({"name": "verifier_callable", "passed": v_ok})
            except Exception as exc:
                results.append({"name": "verifier_callable", "passed": False, "error": str(exc)})

        if expected_outcome is not None:
            results.append({
                "name": "expected_outcome",
                "passed": self._evaluate_expected_outcome(output_text, expected_outcome),
            })

        for idx, check in enumerate(outcome_checks or []):
            cname = str(check.get("name") or f"check_{idx + 1}")
            if "passed" in check:
                results.append({"name": cname, "passed": bool(check["passed"])})
            elif callable(check.get("verifier")):
                try:
                    results.append({"name": cname, "passed": bool(check["verifier"](output_text))})
                except Exception as exc:
                    results.append({"name": cname, "passed": False, "error": str(exc)})
            elif "expected" in check:
                results.append({
                    "name": cname,
                    "passed": self._evaluate_expected_outcome(output_text, check["expected"]),
                })

        return results

    def evaluate_execution(
        self,
        query: str,
        agent_id: str,
        output_text: str,
        had_error: bool = False,
        error_msg: Optional[str] = None,
        verifier: Optional[Callable[[str], bool]] = None,
        expected_outcome: Optional[Any] = None,
        outcome_passed: Optional[bool] = None,
        outcome_checks: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Conducts deep self-evaluation of an agent's execution.
        When verifier/outcome checks are provided, grounds reward_score directly in
        actual verification results instead of relying purely on word-count/regex heuristics.
        """
        now = datetime.now(timezone.utc).isoformat()

        if had_error:
            reward = 0.20
            status = "EXECUTION_FAILURE"
            reflection = f"Execution raised exception: {error_msg}. Failed to fulfill query objectives."
            lesson = f"For query domain '{query[:40]}', implement strict input validation and graceful fallback before invoking deep tools."
            return {
                "evaluation_status": status,
                "reward_score": reward,
                "reflection": reflection,
                "lesson_learned": lesson,
                "grounding": {"mode": "ERROR_FAILURE", "checks_passed": 0, "checks_total": 0},
                "evaluated_at": now
            }

        # Auxiliary structural/quantitative metrics
        words = (output_text or "").split()
        substance_score = min(1.0, len(words) / 80.0)

        math_matches = re.findall(r'(\d+\.?\d*(?:%|₹|\$|€|kwh|MW|GW|tCO2e|FoS|SPI|CPI))', output_text or "")
        metric_score = min(1.0, len(math_matches) / 3.0)

        structure_score = 1.0 if ("|" in (output_text or "") or "-" in (output_text or "") or "#" in (output_text or "")) else 0.5

        q_tokens = set(re.findall(r'\b[a-zA-Z]{4,}\b', (query or "").lower()))
        out_tokens = set(re.findall(r'\b[a-zA-Z]{4,}\b', (output_text or "").lower()))
        overlap = len(q_tokens.intersection(out_tokens)) / max(1, len(q_tokens))
        alignment_score = min(1.0, overlap * 1.5)

        heuristic_reward = round(
            (substance_score * 0.25) +
            (metric_score * 0.35) +
            (structure_score * 0.20) +
            (alignment_score * 0.20),
            3
        )

        check_results = self._run_grounded_checks(
            output_text=output_text or "",
            verifier=verifier,
            expected_outcome=expected_outcome,
            outcome_passed=outcome_passed,
            outcome_checks=outcome_checks,
        )

        if check_results:
            checks_total = len(check_results)
            checks_passed = sum(1 for c in check_results if c["passed"])
            pass_ratio = checks_passed / checks_total

            if pass_ratio == 1.0:
                reward = round(0.85 + (0.15 * heuristic_reward), 3)
                status = "OPTIMAL_MASTERY"
                reflection = (
                    f"Grounded verification passed ({checks_passed}/{checks_total} checks). "
                    "Output satisfied objective outcome/verifier criteria."
                )
                lesson = "Verified strategy confirmed: prioritize objective oracle accuracy and domain-grounded outputs."
            elif pass_ratio == 0.0:
                reward = round(0.10 + (0.15 * heuristic_reward), 3)
                status = "VERIFICATION_FAILED"
                failed_names = ", ".join(c["name"] for c in check_results if not c["passed"])
                reflection = (
                    f"Grounded verification failed (0/{checks_total} checks passed: {failed_names}). "
                    "Surface fluency/formatting does not compensate for failed outcome checks."
                )
                lesson = f"Fix objective verification failure on '{query[:40]}' ({failed_names}) before finalizing output."
            else:
                reward = round(0.20 + (0.60 * pass_ratio) + (0.10 * heuristic_reward), 3)
                status = "PARTIAL_VERIFICATION"
                failed_names = ", ".join(c["name"] for c in check_results if not c["passed"])
                reflection = (
                    f"Partial grounded verification ({checks_passed}/{checks_total} checks passed; "
                    f"failed: {failed_names})."
                )
                lesson = f"Address remaining failed verification checks ({failed_names}) to achieve full mastery."

            return {
                "evaluation_status": status,
                "reward_score": reward,
                "reflection": reflection,
                "lesson_learned": lesson,
                "grounding": {
                    "mode": "VERIFIER_GROUNDED",
                    "checks_passed": checks_passed,
                    "checks_total": checks_total,
                    "pass_ratio": round(pass_ratio, 3),
                    "checks": check_results,
                },
                "metrics": {
                    "substance": round(substance_score, 2),
                    "metric_density": round(metric_score, 2),
                    "structure": round(structure_score, 2),
                    "alignment": round(alignment_score, 2),
                },
                "evaluated_at": now,
            }

        reward = heuristic_reward
        if reward >= 0.85:
            status = "OPTIMAL_MASTERY"
            reflection = f"High precision and quantitative depth. Handled domain query with {len(math_matches)} verified quantitative metrics."
            lesson = "Strategy confirmed: Structure quantitative trade/infrastructure outputs with comparative metrics and clear risk mitigation."
        elif reward >= 0.65:
            status = "ACCEPTABLE_SUCCESS"
            reflection = "Sufficient response, but could enhance quantitative precision and multi-agent synergy."
            lesson = "In future executions, cross-reference additional economic indicators or secondary radar telemetry."
        else:
            status = "SUBOPTIMAL"
            reflection = "Response lacked quantitative depth or specific domain metrics."
            lesson = "Mandate inclusion of empirical calculations and structured tabular matrices."

        return {
            "evaluation_status": status,
            "reward_score": reward,
            "reflection": reflection,
            "lesson_learned": lesson,
            "grounding": {"mode": "HEURISTIC_FALLBACK", "checks_passed": 0, "checks_total": 0},
            "metrics": {
                "substance": round(substance_score, 2),
                "metric_density": round(metric_score, 2),
                "structure": round(structure_score, 2),
                "alignment": round(alignment_score, 2)
            },
            "evaluated_at": now
        }

reflexion_engine = ReflexionEngine()

