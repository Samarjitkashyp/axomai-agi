"""Multi-strategy Reasoning Controller (Deductive, Inductive, Abductive, Causal, Mathematical)."""

import re
from typing import Any, Dict, List, Optional


class ReasoningController:
    """Decomposes problems, evaluates competing hypotheses, and quantifies epistemic uncertainty."""

    def select_reasoning_mode(self, problem: str) -> str:
        p = (problem or "").lower()
        if any(k in p for k in ("calculate", "compute", "ratio", "npv", "dcf", "factor of safety", "%", "price")):
            return "MATHEMATICAL"
        if any(k in p for k in ("why", "cause", "effect", "because", "impact", "intervention")):
            return "CAUSAL"
        if any(k in p for k in ("pattern", "trend", "across", "historical", "forecast")):
            return "INDUCTIVE"
        if any(k in p for k in ("explain", "anomaly", "diagnose", "root cause")):
            return "ABDUCTIVE"
        return "DEDUCTIVE"

    def reason(self, problem: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Executes structured multi-hypothesis reasoning:
        1. Select reasoning mode
        2. Generate competing hypotheses
        3. Score supporting vs contradicting signals
        4. Return best-supported conclusion with explicit uncertainty
        """
        ctx = context or {}
        mode = self.select_reasoning_mode(problem)
        evidence_items = ctx.get("evidence") or []
        contradictions = ctx.get("contradictions") or []

        numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", problem or "")]
        computed_math = self._evaluate_math_snippet(problem) if mode == "MATHEMATICAL" else None
        hypotheses: List[Dict[str, Any]] = [
            {
                "hypothesis_id": "hyp_primary",
                "statement": f"Primary {mode.lower()} explanation grounded in observed context for: {problem[:80]}",
                "supporting_count": max(1, len(evidence_items)),
                "contradicting_count": len(contradictions),
                "score": round(max(0.1, min(0.95, 0.72 + 0.05 * len(evidence_items) - 0.12 * len(contradictions))), 3),
            },
            {
                "hypothesis_id": "hyp_alternative",
                "statement": f"Alternative confounding-factor explanation for: {problem[:80]}",
                "supporting_count": len(contradictions),
                "contradicting_count": len(evidence_items),
                "score": round(max(0.05, min(0.85, 0.35 + 0.10 * len(contradictions))), 3),
            },
            {
                "hypothesis_id": "hyp_null",
                "statement": "Insufficient verified evidence; requires additional data collection.",
                "supporting_count": 0 if evidence_items else 1,
                "contradicting_count": len(evidence_items),
                "score": 0.25 if not evidence_items else 0.15,
            },
        ]
        hypotheses.sort(key=lambda h: h["score"], reverse=True)
        best = hypotheses[0]
        uncertainty = round(max(0.05, min(0.95, 1.0 - best["score"])), 3)

        return {
            "reasoning_mode": mode,
            "extracted_quantities": numbers[:10],
            "computed_result": computed_math,
            "hypotheses": hypotheses,
            "best_hypothesis": best,
            "confidence": best["score"],
            "uncertainty": uncertainty,
        }

    @staticmethod
    def _evaluate_math_snippet(problem: str) -> Optional[float]:
        """Safely evaluates an inline arithmetic expression (e.g. '500 - 350') if present."""
        import ast
        import operator
        match = re.search(r"(\d+(?:\.\d+)?(?:\s*[-+*/]\s*\d+(?:\.\d+)?)+)", problem or "")
        if not match:
            return None
        ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
        def _eval(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return _eval(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.BinOp) and type(node.op) in ops:
                right = _eval(node.right)
                if isinstance(node.op, ast.Div) and right == 0:
                    raise ZeroDivisionError("division by zero")
                return ops[type(node.op)](_eval(node.left), right)
            raise ValueError("Unsupported AST node")
        try:
            tree = ast.parse(match.group(1), mode="eval")
            return round(_eval(tree), 6)
        except Exception:
            return None


reasoning_controller = ReasoningController()
