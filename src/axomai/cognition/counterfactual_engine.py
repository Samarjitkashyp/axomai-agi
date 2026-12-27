"""
AxomAI Cognition Engine - Counterfactual & Causal Simulation Engine (World Model 2.0).
Enables the AGI to simulate parallel futures before executing decisions:
"What happens if I take Action A vs Action B vs Action C?"
- Derives action priors from historical outcomes, episodic memory, and causal mechanisms.
- Simulates forward consequences, ripple effects, latency/cost/risk tradeoffs via Monte Carlo.
- Analyzes post-execution counterfactual regret to continuously update decision priors.
"""

import hashlib
import logging
import math
import random
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from axomai.memory.episodic_memory import episodic_memory

logger = logging.getLogger(__name__)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


@dataclass
class SimulatedBranch:
    """Represents a single simulated counterfactual action branch."""

    action_id: str
    action_name: str
    description: str
    predicted_reward: float
    estimated_cost: float
    estimated_latency_ms: float
    risk_score: float
    ripple_effects: List[str]
    expected_utility: float
    causal_rationale: str
    p10_utility: float = 0.0
    p90_utility: float = 0.0
    utility_std: float = 0.0
    prior_source: str = "bayesian_category_prior"


class CounterfactualEngine:
    """Deliberative simulator computing predictive consequences and counterfactual regret."""

    _CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
        "cache": ("cache", "memoize", "store", "buffer"),
        "parallel": ("parallel", "async", "swarm", "concurrent"),
        "verify": ("verify", "audit", "sandbox", "strict"),
        "direct": ("direct", "fast_path", "bypass"),
    }

    def __init__(self) -> None:
        self.simulation_history: List[Dict[str, Any]] = []
        # Bayesian Beta/Normal priors per action category (updated by observed outcomes)
        self._historical_priors: Dict[str, Dict[str, float]] = {
            "cache": {
                "reward_alpha": 7.8, "reward_beta": 2.2,
                "cost_mean": 0.12, "cost_std": 0.03,
                "latency_mean": 95.0, "latency_std": 20.0,
                "risk_alpha": 1.4, "risk_beta": 8.6,
                "samples": 0.0,
            },
            "parallel": {
                "reward_alpha": 7.5, "reward_beta": 2.5,
                "cost_mean": 0.18, "cost_std": 0.05,
                "latency_mean": 110.0, "latency_std": 30.0,
                "risk_alpha": 2.2, "risk_beta": 7.8,
                "samples": 0.0,
            },
            "verify": {
                "reward_alpha": 8.2, "reward_beta": 1.8,
                "cost_mean": 0.14, "cost_std": 0.03,
                "latency_mean": 145.0, "latency_std": 25.0,
                "risk_alpha": 0.8, "risk_beta": 9.2,
                "samples": 0.0,
            },
            "direct": {
                "reward_alpha": 6.4, "reward_beta": 3.6,
                "cost_mean": 0.06, "cost_std": 0.02,
                "latency_mean": 45.0, "latency_std": 15.0,
                "risk_alpha": 2.8, "risk_beta": 7.2,
                "samples": 0.0,
            },
            "general": {
                "reward_alpha": 6.8, "reward_beta": 3.2,
                "cost_mean": 0.12, "cost_std": 0.04,
                "latency_mean": 130.0, "latency_std": 30.0,
                "risk_alpha": 1.8, "risk_beta": 8.2,
                "samples": 0.0,
            },
        }
        # Causal mechanism priors (posterior-updatable deltas/multipliers)
        self._causal_mechanisms: Dict[str, Dict[str, Any]] = {
            "cache": {
                "reward_delta": 0.04,
                "cost_delta": 0.01,
                "latency_factor": 0.62,
                "risk_delta": 0.01,
                "ripples": [
                    "Reduces downstream database load via warm-hit reuse",
                    "Introduces bounded cache invalidation consistency window",
                ],
            },
            "parallel": {
                "reward_delta": 0.03,
                "cost_delta": 0.04,
                "latency_factor": 0.68,
                "risk_delta": 0.06,
                "ripples": [
                    "Accelerates wall-clock completion via concurrent execution",
                    "Increases transient memory and contention under load",
                ],
            },
            "verify": {
                "reward_delta": 0.09,
                "cost_delta": 0.02,
                "latency_factor": 1.12,
                "risk_delta": -0.09,
                "ripples": [
                    "Prevents downstream hallucinations and execution failures",
                    "Adds bounded verification latency overhead",
                ],
            },
            "direct": {
                "reward_delta": -0.02,
                "cost_delta": -0.02,
                "latency_factor": 0.35,
                "risk_delta": 0.11,
                "ripples": [
                    "Ultra-low latency instant dispatch",
                    "Bypasses multi-step deliberation; requires fallback safety boundary",
                ],
            },
        }

    @classmethod
    def _classify_action(cls, action_name: str, description: str) -> str:
        """Maps an action name and description to a causal mechanism category."""
        text = f"{action_name} {description}".lower()
        for cat, keywords in cls._CATEGORY_KEYWORDS.items():
            if any(k in text for k in keywords):
                return cat
        return "general"

    @staticmethod
    def _beta_mean_std(alpha: float, beta: float) -> Tuple[float, float]:
        total = max(1e-6, alpha + beta)
        mean = alpha / total
        var = (alpha * beta) / ((total ** 2) * (total + 1.0))
        return mean, math.sqrt(max(1e-6, var))

    def record_action_outcome(
        self,
        category_or_name: str,
        observed_reward: float,
        observed_cost: Optional[float] = None,
        observed_latency_ms: Optional[float] = None,
        observed_risk: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Updates historical Bayesian priors from an observed action outcome."""
        cat = category_or_name if category_or_name in self._historical_priors else self._classify_action(category_or_name, "")
        prior = self._historical_priors[cat]
        r = _clamp(float(observed_reward), 0.0, 1.0)
        prior["reward_alpha"] += r
        prior["reward_beta"] += (1.0 - r)
        n = prior["samples"] + 1.0
        prior["samples"] = n

        if observed_cost is not None and math.isfinite(float(observed_cost)):
            c = _clamp(float(observed_cost), 0.0, 1.0)
            prior["cost_mean"] += (c - prior["cost_mean"]) / (n + 4.0)
        if observed_latency_ms is not None and math.isfinite(float(observed_latency_ms)):
            lat = max(1.0, float(observed_latency_ms))
            prior["latency_mean"] += (lat - prior["latency_mean"]) / (n + 4.0)
        if observed_risk is not None and math.isfinite(float(observed_risk)):
            rk = _clamp(float(observed_risk), 0.0, 1.0)
            prior["risk_alpha"] += rk
            prior["risk_beta"] += (1.0 - rk)

        return {"category": cat, "samples": prior["samples"], "updated_reward_mean": round(prior["reward_alpha"] / (prior["reward_alpha"] + prior["reward_beta"]), 4)}

    def _query_episodic_prior(self, category: str) -> Optional[Tuple[float, float]]:
        """Attempts to derive empirical reward mean & std from episodic memory."""
        try:
            episodes = getattr(episodic_memory, "episodes", None)
            if not episodes:
                return None
            rewards: List[float] = []
            keywords = self._CATEGORY_KEYWORDS.get(category, ())
            for ep in episodes[-50:]:
                if not isinstance(ep, dict):
                    continue
                text = f"{ep.get('query', '')} {ep.get('reflection', '')}".lower()
                if not keywords or any(k in text for k in keywords):
                    val = ep.get("reward_score")
                    if isinstance(val, (int, float)) and math.isfinite(float(val)):
                        rewards.append(_clamp(float(val), 0.0, 1.0))
            if len(rewards) >= 2:
                mean_r = sum(rewards) / len(rewards)
                std_r = math.sqrt(sum((x - mean_r) ** 2 for x in rewards) / (len(rewards) - 1))
                return mean_r, max(0.03, std_r)
        except Exception as exc:
            logger.debug("Episodic prior lookup skipped: %s", exc)
        return None

    def _resolve_priors(
        self,
        action: Dict[str, Any],
        category: str,
        state: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Resolves reward, cost, latency, risk, and uncertainty from historical/causal priors."""
        hist_override = (state.get("historical_priors") or {}).get(action.get("action_id")) or (state.get("historical_priors") or {}).get(category)
        base_prior = dict(self._historical_priors.get(category, self._historical_priors["general"]))
        source = "bayesian_category_prior"

        r_mean, r_std = self._beta_mean_std(base_prior["reward_alpha"], base_prior["reward_beta"])
        k_mean, k_std = self._beta_mean_std(base_prior["risk_alpha"], base_prior["risk_beta"])
        c_mean, c_std = base_prior["cost_mean"], base_prior["cost_std"]
        l_mean, l_std = base_prior["latency_mean"], base_prior["latency_std"]

        if base_prior["samples"] >= 1.0:
            source = "historical_empirical"
        else:
            ep_prior = self._query_episodic_prior(category)
            if ep_prior is not None:
                r_mean, r_std = ep_prior
                source = "episodic_memory_prior"

        if isinstance(hist_override, dict):
            r_mean = float(hist_override.get("predicted_reward", r_mean))
            c_mean = float(hist_override.get("estimated_cost", c_mean))
            l_mean = float(hist_override.get("estimated_latency_ms", l_mean))
            k_mean = float(hist_override.get("risk_score", k_mean))
            source = "context_historical_prior"

        pred_reward = float(action["predicted_reward"]) if "predicted_reward" in action else r_mean
        est_cost = float(action["estimated_cost"]) if "estimated_cost" in action else c_mean
        est_latency = float(action["estimated_latency_ms"]) if "estimated_latency_ms" in action else l_mean
        risk = float(action["risk_score"]) if "risk_score" in action else k_mean

        return {
            "predicted_reward": _clamp(pred_reward, 0.0, 1.0),
            "estimated_cost": _clamp(est_cost, 0.0, 1.0),
            "estimated_latency_ms": max(1.0, est_latency),
            "risk_score": _clamp(risk, 0.0, 1.0),
            "reward_std": max(0.03, r_std),
            "cost_std": max(0.015, c_std),
            "risk_std": max(0.02, k_std),
            "latency_std_norm": max(0.015, l_std / 1000.0),
            "prior_source": source,
        }

    def simulate_counterfactual_branches(
        self,
        candidate_actions: List[Dict[str, Any]],
        context_state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Simulates parallel alternative futures for candidate actions using historical/causal priors.
        Ranks by Expected Utility:
        Utility = (Reward * 0.45) - (Cost * 0.20) - (Risk * 0.20) - (NormalizedLatency * 0.15)
        """
        t0 = time.time()
        branches: List[SimulatedBranch] = []
        state = context_state or {}
        causal_overrides = state.get("causal_priors") or {}
        host_info = state.get("host_system") if isinstance(state.get("host_system"), dict) else {}
        cpu_cores = float(host_info.get("logical_cpu_cores", state.get("logical_cpu_cores", 4)) or 4)
        cpu_load = float(state.get("cpu_load", 0.35) or 0.35)

        for act in candidate_actions:
            aid = str(act.get("action_id", f"act_{len(branches) + 1}"))
            aname = str(act.get("name", "unnamed_action"))
            desc = str(act.get("description", ""))
            category = self._classify_action(aname, desc)

            priors = self._resolve_priors(act, category, state)
            pred_reward = priors["predicted_reward"]
            est_cost = priors["estimated_cost"]
            est_latency = priors["estimated_latency_ms"]
            risk = priors["risk_score"]

            # Apply causal mechanism ripple priors modulated by environment state
            ripples: List[str] = []
            mech = causal_overrides.get(category) or self._causal_mechanisms.get(category)
            if mech:
                ripples = list(mech.get("ripples", []))
                lat_factor = float(mech.get("latency_factor", 1.0))
                risk_delta = float(mech.get("risk_delta", 0.0))
                reward_delta = float(mech.get("reward_delta", 0.0))
                cost_delta = float(mech.get("cost_delta", 0.0))

                # Modulate parallel contention based on real host CPU cores & load
                if category == "parallel":
                    contention = _clamp(cpu_load * (4.0 / max(1.0, cpu_cores)), 0.1, 1.5)
                    lat_factor = _clamp(lat_factor + 0.12 * (contention - 0.35), 0.45, 1.15)
                    risk_delta = _clamp(risk_delta + 0.04 * max(0.0, contention - 0.5), 0.01, 0.25)

                pred_reward = _clamp(pred_reward + reward_delta, 0.0, 1.0)
                est_cost = _clamp(est_cost + cost_delta, 0.0, 1.0)
                est_latency = max(1.0, est_latency * lat_factor)
                risk = _clamp(risk + risk_delta, 0.01, 1.0)

            norm_latency = min(1.0, est_latency / 1000.0)

            # Monte Carlo uncertainty propagation using prior/posterior standard deviations
            seed_int = int(hashlib.sha256(aid.encode("utf-8")).hexdigest()[:8], 16)
            rng = random.Random(seed_int)
            mc_utilities: List[float] = []
            for _ in range(25):
                r_draw = _clamp(pred_reward + rng.gauss(0.0, priors["reward_std"]), 0.0, 1.0)
                c_draw = _clamp(est_cost + rng.gauss(0.0, priors["cost_std"]), 0.0, 1.0)
                k_draw = _clamp(risk + rng.gauss(0.0, priors["risk_std"]), 0.0, 1.0)
                l_draw = _clamp(norm_latency + rng.gauss(0.0, priors["latency_std_norm"]), 0.0, 1.0)
                u = (r_draw * 0.45) - (c_draw * 0.20) - (k_draw * 0.20) - (l_draw * 0.15)
                mc_utilities.append(_clamp(u, 0.0, 1.0))
            mc_utilities.sort()
            utility = round(sum(mc_utilities) / len(mc_utilities), 3)
            p10_u = round(mc_utilities[max(0, int(0.1 * len(mc_utilities)))], 3)
            p90_u = round(mc_utilities[min(len(mc_utilities) - 1, int(0.9 * len(mc_utilities)))], 3)
            u_std = round(math.sqrt(sum((x - utility) ** 2 for x in mc_utilities) / len(mc_utilities)), 4)

            rationale = (
                f"Action '{aname}' ({priors['prior_source']}) yields MC mean utility {utility} "
                f"(P10={p10_u}, P90={p90_u}) [Reward={round(pred_reward, 3)}, Risk={round(risk, 3)}, "
                f"Latency={round(est_latency, 1)}ms]. Consequence: {ripples[0] if ripples else 'Nominal progression.'}"
            )

            branches.append(
                SimulatedBranch(
                    action_id=aid,
                    action_name=aname,
                    description=desc,
                    predicted_reward=round(pred_reward, 3),
                    estimated_cost=round(est_cost, 3),
                    estimated_latency_ms=round(est_latency, 1),
                    risk_score=round(risk, 3),
                    ripple_effects=ripples,
                    expected_utility=utility,
                    causal_rationale=rationale,
                    p10_utility=p10_u,
                    p90_utility=p90_u,
                    utility_std=u_std,
                    prior_source=priors["prior_source"],
                )
            )

        branches.sort(key=lambda b: b.expected_utility, reverse=True)
        winner = branches[0] if branches else None

        simulation_record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_branches_simulated": len(branches),
            "optimal_action_id": winner.action_id if winner else None,
            "optimal_action_name": winner.action_name if winner else None,
            "highest_expected_utility": winner.expected_utility if winner else 0.0,
            "branches": [asdict(b) for b in branches],
            "simulation_latency_ms": round((time.time() - t0) * 1000, 2),
        }
        self.simulation_history.append(simulation_record)
        return simulation_record

    def evaluate_counterfactual_regret(
        self,
        chosen_action_id: str,
        actual_reward: float,
        simulation_record: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Post-execution counterfactual analysis:
        Updates historical priors from the observed outcome and logs a lesson if regret >= 0.20.
        """
        branches = simulation_record.get("branches", [])
        chosen_branch = next((b for b in branches if b["action_id"] == chosen_action_id), None)
        if chosen_branch is not None:
            self.record_action_outcome(
                chosen_branch.get("action_name", "general"),
                observed_reward=actual_reward,
                observed_cost=chosen_branch.get("estimated_cost"),
                observed_latency_ms=chosen_branch.get("estimated_latency_ms"),
            )

        other_branches = [b for b in branches if b["action_id"] != chosen_action_id]
        max_alternative_utility = max([b["expected_utility"] for b in other_branches], default=0.0)
        best_alternative = next((b for b in other_branches if b["expected_utility"] == max_alternative_utility), None)

        regret_delta = round(max(0.0, max_alternative_utility - actual_reward), 3)
        has_regret = regret_delta >= 0.20

        lesson = ""
        if has_regret and best_alternative:
            lesson = (
                f"Counterfactual Policy Update: For scenario '{simulation_record.get('optimal_action_name')}', "
                f"chosen action achieved {actual_reward} but alternative '{best_alternative['action_name']}' "
                f"had simulated utility {best_alternative['expected_utility']} (Regret Δ: {regret_delta}). "
                f"Prioritize '{best_alternative['action_name']}' under similar operational constraints."
            )
            try:
                episodic_memory.record_episode(
                    query=f"Counterfactual Regret Analysis: {chosen_action_id}",
                    agent_id="counterfactual_engine",
                    outcome_status="COUNTERFACTUAL_LESSON",
                    reward_score=actual_reward,
                    reflection=f"Regret detected against alternative {best_alternative['action_name']}",
                    lesson_learned=lesson,
                    metadata={"regret_delta": regret_delta, "best_alternative": best_alternative["action_id"]},
                )
            except Exception as exc:
                logger.warning("Failed to record counterfactual regret episode: %s", exc)

        return {
            "chosen_action_id": chosen_action_id,
            "actual_reward": actual_reward,
            "max_alternative_utility": max_alternative_utility,
            "regret_delta": regret_delta,
            "has_counterfactual_regret": has_regret,
            "lesson_learned": lesson if has_regret else "Chosen action performed within nominal utility expectations.",
        }


counterfactual_engine = CounterfactualEngine()
