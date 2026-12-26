"""Metacognitive Engine — evaluates reasoning uncertainty and decides whether to act, gather evidence, or ask clarification."""

from typing import Any, Dict, List


class MetacognitiveEngine:
    """Assesses epistemic uncertainty across active signals, beliefs, and candidate goals."""

    def assess_cycle_uncertainty(
        self,
        signals: List[Dict[str, Any]],
        epistemic_summary: Dict[str, Any],
        strategic_goals: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Computes overall cognitive uncertainty [0.0, 1.0] and recommends an executive policy:
        - PROCEED_AUTONOMOUSLY
        - GATHER_MORE_EVIDENCE
        - REQUEST_HUMAN_CLARIFICATION
        """
        disputed = int(epistemic_summary.get("disputed_count", 0))
        total_beliefs = max(1, int(epistemic_summary.get("total_beliefs", 1)))
        dispute_ratio = disputed / total_beliefs

        avg_feasibility = (
            sum(float(g.get("feasibility", 0.8)) for g in strategic_goals) / len(strategic_goals)
            if strategic_goals
            else 0.35
        )
        signal_coverage = min(1.0, len(signals) / 3.0) if signals else 0.25

        uncertainty = round(
            max(0.05, min(0.95, (0.45 * (1.0 - avg_feasibility)) + (0.35 * dispute_ratio) + (0.20 * (1.0 - signal_coverage)))),
            3,
        )

        if not strategic_goals or uncertainty >= 0.72:
            decision = "REQUEST_HUMAN_CLARIFICATION"
        elif uncertainty >= 0.45 or disputed > 0:
            decision = "GATHER_MORE_EVIDENCE"
        else:
            decision = "PROCEED_AUTONOMOUSLY"

        return {
            "uncertainty_score": uncertainty,
            "dispute_ratio": round(dispute_ratio, 3),
            "signal_coverage": round(signal_coverage, 3),
            "recommended_policy": decision,
            "should_execute_autonomously": decision != "REQUEST_HUMAN_CLARIFICATION",
        }


metacognitive_engine = MetacognitiveEngine()
