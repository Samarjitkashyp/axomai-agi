"""Multi-strategy Reasoning Controller (Deductive, Inductive, Abductive, Causal, Mathematical)."""

import ast
import math
import operator
import re
from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

from axomai.cognition.counterfactual_engine import counterfactual_engine


_SOURCE_RELIABILITY_PRIORS: Dict[str, float] = {
    "verified": 0.92,
    "empirical": 0.90,
    "telemetry": 0.88,
    "peer_reviewed": 0.90,
    "database": 0.84,
    "internal": 0.80,
    "model": 0.65,
    "heuristic": 0.55,
    "web": 0.50,
    "unverified": 0.35,
    "rumor": 0.25,
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


class ReasoningController:
    """Decomposes problems, evaluates competing hypotheses, and quantifies epistemic uncertainty."""

    def select_reasoning_mode(self, problem: str) -> str:
        """Selects the primary reasoning strategy based on problem semantics."""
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

    @staticmethod
    def _score_signal_item(item: Any, default_reliability: float = 0.70) -> Dict[str, float]:
        """Computes evidence quality, source reliability, and effective weight for a signal."""
        if isinstance(item, dict):
            src_raw = str(item.get("source_type") or item.get("source") or "").lower().strip()
            rel = item.get("source_reliability", item.get("reliability", item.get("trust", item.get("confidence"))))
            if rel is None:
                rel = _SOURCE_RELIABILITY_PRIORS.get(src_raw, default_reliability)
                if item.get("verified") is True:
                    rel = max(rel, 0.90)
            reliability = _clamp(float(rel), 0.05, 1.0)

            qual = item.get("evidence_quality", item.get("quality", item.get("strength", item.get("weight"))))
            if qual is None:
                has_numeric = item.get("value") is not None or any(
                    isinstance(v, (int, float)) for v in item.values()
                )
                text_len = len(str(item.get("claim") or item.get("content") or item.get("summary") or ""))
                qual = 0.78 if has_numeric else (0.72 if text_len >= 20 else 0.58)
            quality = _clamp(float(qual), 0.05, 1.0)

            corroborations = float(item.get("corroborations", item.get("sample_size", 1)) or 1)
            corr_factor = _clamp(1.0 + 0.08 * math.log1p(max(0.0, corroborations - 1.0)), 1.0, 1.25)
            return {
                "quality": quality,
                "reliability": reliability,
                "weight": quality * reliability * corr_factor,
            }

        if isinstance(item, str):
            s = item.strip()
            s_low = s.lower()
            reliability = default_reliability
            for key, prior in _SOURCE_RELIABILITY_PRIORS.items():
                if key in s_low:
                    reliability = prior
                    break
            has_num = bool(re.search(r"\d+(?:\.\d+)?", s))
            quality = 0.50 + (0.18 if has_num else 0.0) + (0.12 if len(s) >= 24 else 0.0)
            quality = _clamp(quality, 0.10, 0.90)
            return {
                "quality": quality,
                "reliability": _clamp(reliability, 0.05, 1.0),
                "weight": quality * reliability,
            }

        return {"quality": 0.45, "reliability": default_reliability, "weight": 0.45 * default_reliability}

    @staticmethod
    def _evaluate_deductive(problem: str, ctx: Dict[str, Any], evidence_items: List[Any]) -> Dict[str, Any]:
        """Forward-chaining modus ponens & contradiction check over rules and facts."""
        rules: List[Tuple[str, str]] = []
        facts: Set[str] = set()

        for r in ctx.get("rules") or []:
            if isinstance(r, (list, tuple)) and len(r) == 2:
                rules.append((str(r[0]).strip().lower(), str(r[1]).strip().lower()))

        texts: List[str] = [problem or ""]
        for p in ctx.get("premises") or []:
            texts.append(str(p))
        for f in ctx.get("facts") or []:
            facts.add(str(f).strip().lower())
        for ev in evidence_items:
            texts.append(ev.get("claim", str(ev)) if isinstance(ev, dict) else str(ev))

        for txt in texts:
            for m in re.finditer(r"if\s+([^,.;]+?)\s+then\s+([^,.;]+)", txt, flags=re.IGNORECASE):
                rules.append((m.group(1).strip().lower(), m.group(2).strip().lower()))
            for m in re.finditer(r"([a-z0-9_ ]+?)\s*(?:->|implies)\s*([a-z0-9_ ]+)", txt, flags=re.IGNORECASE):
                rules.append((m.group(1).strip().lower(), m.group(2).strip().lower()))
            for m in re.finditer(r"given\s+(?:that\s+)?([^,.;]+)", txt, flags=re.IGNORECASE):
                facts.add(m.group(1).strip().lower())

        derived: List[str] = []
        chain_depth = 0
        for _ in range(16):
            wave_facts: Set[str] = set()
            for ant, cons in rules:
                if ant in facts and cons not in facts and cons not in wave_facts:
                    wave_facts.add(cons)
                    derived.append(f"{ant} -> {cons}")
            if not wave_facts:
                break
            facts.update(wave_facts)
            chain_depth += 1

        # Detect direct negation contradictions (e.g., "x" and "not x")
        contradiction = False
        for f in facts:
            if f.startswith("not ") and f[4:].strip() in facts:
                contradiction = True
                break
        if ctx.get("contradictions"):
            contradiction = True

        target = str(ctx.get("target") or "").strip().lower()
        entailed = (target in facts) if target else (len(derived) > 0 and not contradiction)
        return {
            "strategy": "DEDUCTIVE",
            "facts_count": len(facts),
            "rules_count": len(rules),
            "derived_conclusions": derived[:10],
            "entailed": entailed,
            "deductive_contradiction": contradiction,
            "chain_depth": chain_depth,
        }

    @staticmethod
    def _evaluate_inductive(ctx: Dict[str, Any], evidence_items: List[Any], numbers: List[float]) -> Dict[str, Any]:
        """Evaluates statistical trend, mean, variance, and R^2 from observed series."""
        series: List[float] = []
        if isinstance(ctx.get("series"), list):
            for v in ctx["series"]:
                try:
                    fv = float(v)
                    if math.isfinite(fv):
                        series.append(fv)
                except (TypeError, ValueError):
                    continue
        if not series:
            for ev in evidence_items:
                if isinstance(ev, dict) and ev.get("value") is not None:
                    try:
                        fv = float(ev["value"])
                        if math.isfinite(fv):
                            series.append(fv)
                    except (TypeError, ValueError):
                        continue
        if not series and len(numbers) >= 2:
            series = list(numbers)

        n = len(series)
        if n < 2:
            return {
                "strategy": "INDUCTIVE",
                "sample_size": n,
                "mean": round(series[0], 4) if n == 1 else None,
                "std": 0.0,
                "slope": 0.0,
                "r_squared": 0.0,
                "pattern_direction": "INSUFFICIENT_SERIES",
            }

        mean_y = sum(series) / n
        var_y = sum((y - mean_y) ** 2 for y in series) / (n - 1)
        std_y = math.sqrt(max(0.0, var_y))
        xs = list(range(n))
        mean_x = (n - 1) / 2.0
        ss_xx = sum((x - mean_x) ** 2 for x in xs)
        ss_xy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, series))
        slope = ss_xy / ss_xx if ss_xx > 1e-9 else 0.0
        ss_tot = sum((y - mean_y) ** 2 for y in series)
        ss_res = sum((y - (mean_y + slope * (x - mean_x))) ** 2 for x, y in zip(xs, series))
        r_sq = _clamp(1.0 - (ss_res / ss_tot), 0.0, 1.0) if ss_tot > 1e-9 else 1.0
        direction = "INCREASING" if slope > 1e-4 else ("DECREASING" if slope < -1e-4 else "STATIONARY")
        return {
            "strategy": "INDUCTIVE",
            "sample_size": n,
            "mean": round(mean_y, 4),
            "std": round(std_y, 4),
            "slope": round(slope, 4),
            "r_squared": round(r_sq, 4),
            "pattern_direction": direction,
        }

    @staticmethod
    def _evaluate_abductive(problem: str, ctx: Dict[str, Any], evidence_items: List[Any]) -> Dict[str, Any]:
        """Ranks candidate explanations by explanatory coverage of observations and parsimony."""
        obs_list = [str(o).lower() for o in (ctx.get("observations") or [])]
        if not obs_list and problem:
            obs_list = [w for w in re.findall(r"[a-z0-9_]{4,}", problem.lower()) if w not in {"explain", "anomaly", "diagnose", "what", "when", "with"}]

        candidates = ctx.get("candidate_explanations") or [
            (ev.get("claim") or ev.get("summary") or str(ev)) if isinstance(ev, dict) else str(ev)
            for ev in evidence_items
        ]
        obs_tokens = set(obs_list)
        best_exp: Optional[str] = None
        best_cov = 0.0
        for cand in candidates:
            c_str = str(cand)
            c_tokens = set(re.findall(r"[a-z0-9_]{3,}", c_str.lower()))
            if not obs_tokens:
                cov = 0.5 if c_tokens else 0.0
            else:
                overlap = len(obs_tokens & c_tokens)
                parsimony_penalty = 0.02 * max(0, len(c_tokens) - 12)
                cov = _clamp((overlap / max(1, len(obs_tokens))) - parsimony_penalty, 0.0, 1.0)
            if cov >= best_cov:
                best_cov = cov
                best_exp = c_str

        return {
            "strategy": "ABDUCTIVE",
            "observations_count": len(obs_tokens),
            "best_explanation": best_exp,
            "explanatory_coverage": round(best_cov, 3),
        }

    @staticmethod
    def _evaluate_causal(problem: str, ctx: Dict[str, Any], evidence_items: List[Any]) -> Dict[str, Any]:
        """Builds a directed causal graph and traces root causes & downstream effects."""
        edges: List[Tuple[str, str]] = []
        for e in ctx.get("causal_edges") or []:
            if isinstance(e, (list, tuple)) and len(e) == 2:
                edges.append((str(e[0]).strip().lower(), str(e[1]).strip().lower()))

        texts = [problem or ""] + [
            (ev.get("claim") or ev.get("summary") or str(ev)) if isinstance(ev, dict) else str(ev)
            for ev in evidence_items
        ]
        for txt in texts:
            for m in re.finditer(r"([a-z0-9_ ]+?)\s+(?:causes|leads to|drives|triggers)\s+([a-z0-9_ ]+)", txt, flags=re.IGNORECASE):
                edges.append((m.group(1).strip().lower(), m.group(2).strip().lower()))
            for m in re.finditer(r"([a-z0-9_ ]+?)\s+(?:because of|due to)\s+([a-z0-9_ ]+)", txt, flags=re.IGNORECASE):
                edges.append((m.group(2).strip().lower(), m.group(1).strip().lower()))

        persisted_dag_edges_used = 0
        if ctx.get("include_persisted_causal_dag", True):
            combined_text = " ".join(texts).lower()
            existing_set = set(edges)
            for edge in counterfactual_engine.get_causal_edges(min_weight=0.45):
                u = str(edge.get("source", "")).strip().lower()
                v = str(edge.get("target", "")).strip().lower()
                if not u or not v:
                    continue
                u_norm = u.split(":", 1)[-1]
                v_norm = v.split(":", 1)[-1]
                if ctx.get("use_all_causal_dag_edges") or u_norm in combined_text or v_norm in combined_text:
                    if (u, v) not in existing_set:
                        edges.append((u, v))
                        existing_set.add((u, v))
                        persisted_dag_edges_used += 1

        adj: Dict[str, List[str]] = {}
        in_deg: Dict[str, int] = {}
        for u, v in edges:
            adj.setdefault(u, []).append(v)
            in_deg.setdefault(u, 0)
            in_deg[v] = in_deg.get(v, 0) + 1

        root_causes = [node for node, deg in in_deg.items() if deg == 0 and adj.get(node)]
        max_depth = 0
        for rc in root_causes:
            q: deque[Tuple[str, int]] = deque([(rc, 0)])
            seen: Set[str] = {rc}
            while q:
                cur, d = q.popleft()
                max_depth = max(max_depth, d)
                for nxt in adj.get(cur, []):
                    if nxt not in seen:
                        seen.add(nxt)
                        q.append((nxt, d + 1))

        return {
            "strategy": "CAUSAL",
            "causal_links": [f"{u} -> {v}" for u, v in edges[:12]],
            "root_causes": root_causes[:6],
            "causal_chain_found": len(edges) > 0,
            "max_causal_depth": max_depth,
            "persisted_dag_edges_used": persisted_dag_edges_used,
        }

    def reason(self, problem: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Executes structured multi-hypothesis reasoning:
        1. Select reasoning mode
        2. Run mode-specific evaluation (Deductive / Inductive / Abductive / Causal / Mathematical)
        3. Score supporting vs contradicting evidence weighted by quality and source reliability
        4. Return best-supported conclusion with calibrated epistemic uncertainty
        """
        ctx = context or {}
        mode = self.select_reasoning_mode(problem)
        evidence_items = ctx.get("evidence") or []
        contradictions = ctx.get("contradictions") or []

        numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", problem or "")]
        computed_math = self._evaluate_math_snippet(problem) if mode == "MATHEMATICAL" else None

        if mode == "DEDUCTIVE":
            mode_eval = self._evaluate_deductive(problem, ctx, evidence_items)
        elif mode == "INDUCTIVE":
            mode_eval = self._evaluate_inductive(ctx, evidence_items, numbers)
        elif mode == "ABDUCTIVE":
            mode_eval = self._evaluate_abductive(problem, ctx, evidence_items)
        elif mode == "CAUSAL":
            mode_eval = self._evaluate_causal(problem, ctx, evidence_items)
        else:
            mode_eval = {
                "strategy": "MATHEMATICAL",
                "computed_result": computed_math,
                "extracted_quantities": numbers[:10],
            }

        ev_scores = [self._score_signal_item(e, default_reliability=0.72) for e in evidence_items]
        contra_scores = [self._score_signal_item(c, default_reliability=0.75) for c in contradictions]

        support_mass = sum(s["weight"] for s in ev_scores)
        contradict_mass = sum(s["weight"] for s in contra_scores)
        avg_quality = (sum(s["quality"] for s in ev_scores) / len(ev_scores)) if ev_scores else 0.0
        avg_reliability = (sum(s["reliability"] for s in ev_scores) / len(ev_scores)) if ev_scores else 0.0
        contradiction_ratio = contradict_mass / (support_mass + contradict_mass + 1e-6)

        mode_adj = 0.0
        if mode == "DEDUCTIVE":
            if mode_eval.get("deductive_contradiction"):
                mode_adj = -0.18
            elif mode_eval.get("entailed"):
                mode_adj = 0.08
        elif mode == "MATHEMATICAL" and computed_math is not None:
            mode_adj = 0.08
        elif mode == "CAUSAL" and mode_eval.get("causal_chain_found"):
            mode_adj = 0.05
        elif mode == "INDUCTIVE" and mode_eval.get("sample_size", 0) >= 3:
            mode_adj = 0.06 * float(mode_eval.get("r_squared", 0.0))
        elif mode == "ABDUCTIVE" and mode_eval.get("explanatory_coverage", 0.0) > 0.4:
            mode_adj = 0.05

        # Beta-posterior evidence-weighted scoring (uninformative 1.0/1.0 prior -> 0.50 at zero evidence)
        alpha = 1.0 + 1.6 * support_mass
        beta = 1.0 + 2.0 * contradict_mass
        primary_score = round(_clamp((alpha / (alpha + beta)) + mode_adj, 0.05, 0.98), 3)

        alt_score = round(
            _clamp(
                (0.15 + 1.4 * contradict_mass) / (1.0 + 1.2 * support_mass + 1.4 * contradict_mass),
                0.05,
                0.95,
            ),
            3,
        )

        sparsity = math.exp(-0.9 * support_mass)
        conflict_ambiguity = 2.0 * contradiction_ratio * (1.0 - contradiction_ratio)
        null_score = round(_clamp(0.08 + 0.50 * sparsity + 0.25 * conflict_ambiguity, 0.05, 0.95), 3)

        hypotheses: List[Dict[str, Any]] = [
            {
                "hypothesis_id": "hyp_primary",
                "statement": f"Primary {mode.lower()} explanation grounded in observed context for: {problem[:80]}",
                "supporting_count": len(evidence_items),
                "contradicting_count": len(contradictions),
                "support_mass": round(support_mass, 3),
                "contradiction_mass": round(contradict_mass, 3),
                "score": primary_score,
            },
            {
                "hypothesis_id": "hyp_alternative",
                "statement": f"Alternative confounding-factor explanation for: {problem[:80]}",
                "supporting_count": len(contradictions),
                "contradicting_count": len(evidence_items),
                "support_mass": round(contradict_mass, 3),
                "contradiction_mass": round(support_mass, 3),
                "score": alt_score,
            },
            {
                "hypothesis_id": "hyp_null",
                "statement": "Insufficient verified evidence; requires additional data collection.",
                "supporting_count": 0 if evidence_items else 1,
                "contradicting_count": len(evidence_items),
                "support_mass": 0.0,
                "contradiction_mass": round(support_mass, 3),
                "score": null_score,
            },
        ]
        hypotheses.sort(key=lambda h: h["score"], reverse=True)
        best = hypotheses[0]
        uncertainty = round(_clamp(1.0 - best["score"], 0.02, 0.95), 3)

        return {
            "reasoning_mode": mode,
            "extracted_quantities": numbers[:10],
            "computed_result": computed_math,
            "mode_evaluation": mode_eval,
            "evidence_metrics": {
                "support_mass": round(support_mass, 3),
                "contradiction_mass": round(contradict_mass, 3),
                "avg_evidence_quality": round(avg_quality, 3),
                "avg_source_reliability": round(avg_reliability, 3),
                "contradiction_ratio": round(contradiction_ratio, 3),
            },
            "hypotheses": hypotheses,
            "best_hypothesis": best,
            "confidence": best["score"],
            "uncertainty": uncertainty,
        }

    @staticmethod
    def _evaluate_math_snippet(problem: str) -> Optional[float]:
        """Safely evaluates an inline arithmetic or percentage expression if present."""
        text = problem or ""
        pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", text, flags=re.IGNORECASE)
        if pct_match:
            return round((float(pct_match.group(1)) / 100.0) * float(pct_match.group(2)), 6)

        match = re.search(
            r"([(\s]*[+-]?\d+(?:\.\d+)?[\s)]*(?:\s*(?:\*\*|[-+*/])\s*[(\s]*[+-]?\d+(?:\.\d+)?[\s)]*)+)",
            text,
        )
        if not match:
            return None
        ops = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.Pow: operator.pow,
        }
        unary_ops = {ast.UAdd: operator.pos, ast.USub: operator.neg}

        def _eval(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return _eval(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.UnaryOp) and type(node.op) in unary_ops:
                return unary_ops[type(node.op)](_eval(node.operand))
            if isinstance(node, ast.BinOp) and type(node.op) in ops:
                left = _eval(node.left)
                right = _eval(node.right)
                if isinstance(node.op, ast.Div) and right == 0:
                    raise ZeroDivisionError("division by zero")
                if isinstance(node.op, ast.Pow) and abs(right) > 100:
                    raise ValueError("Exponent too large")
                return ops[type(node.op)](left, right)
            raise ValueError("Unsupported AST node")

        try:
            tree = ast.parse(match.group(1).strip(), mode="eval")
            return round(_eval(tree), 6)
        except Exception:
            return None


reasoning_controller = ReasoningController()
