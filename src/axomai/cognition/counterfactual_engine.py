"""
AxomAI Cognition Engine - Counterfactual & Causal Simulation Engine (World Model 2.0).
Enables the AGI to simulate parallel futures before executing decisions:
"What happens if I take Action A vs Action B vs Action C?"
- Derives action priors from historical outcomes, episodic memory, and causal mechanisms.
- Simulates forward consequences, ripple effects, latency/cost/risk tradeoffs via Monte Carlo.
- Analyzes post-execution counterfactual regret to continuously update decision priors.
"""

import hashlib
import json
import logging
import math
import os
import random
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from axomai.config import settings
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


class CausalDAG:
    """Thread-safe persistent online Causal DAG stored in storage/causal_dag.json."""

    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path: Path = storage_path or (settings.STORAGE_DIR / "causal_dag.json")
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._edges: Dict[str, Dict[str, Any]] = {}
        self._load()

    @staticmethod
    def _edge_key(source: str, target: str) -> str:
        return f"{source}->{target}"

    def _load(self) -> None:
        with self._lock:
            if not self.storage_path.exists():
                return
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                edges = raw.get("edges", {}) if isinstance(raw, dict) else {}
                if isinstance(edges, dict):
                    for key, val in edges.items():
                        if isinstance(val, dict) and val.get("source") and val.get("target"):
                            self._edges[str(key)] = dict(val)
            except Exception as exc:
                logger.warning("Failed loading CausalDAG from %s: %s", self.storage_path, exc)

    def _persist(self) -> None:
        with self._lock:
            payload = {
                "edges": self._edges,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            tmp_path = self.storage_path.with_suffix(".json.tmp")
            try:
                tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                os.replace(tmp_path, self.storage_path)
            except Exception as exc:
                logger.warning("Failed persisting CausalDAG to %s: %s", self.storage_path, exc)

    def _would_create_cycle(self, source: str, target: str) -> bool:
        """Returns True if adding source -> target creates a cycle in the DAG."""
        if source == target:
            return True
        adj: Dict[str, List[str]] = {}
        for edge in self._edges.values():
            u = str(edge.get("source", ""))
            v = str(edge.get("target", ""))
            if u and v:
                adj.setdefault(u, []).append(v)
        q: deque[str] = deque([target])
        seen: Set[str] = {target}
        while q:
            cur = q.popleft()
            if cur == source:
                return True
            for nxt in adj.get(cur, []):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        return False

    def update_causal_edge(
        self,
        source: str,
        target: str,
        outcome_success: Optional[bool] = None,
        effect_size: Optional[float] = None,
        weight_delta: Optional[float] = None,
        evidence: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Online update of a directed causal edge from observed outcomes."""
        src = str(source or "").strip().lower()
        tgt = str(target or "").strip().lower()
        if not src or not tgt:
            return {"updated": False, "reason": "empty_node"}

        with self._lock:
            key = self._edge_key(src, tgt)
            if key not in self._edges and self._would_create_cycle(src, tgt):
                logger.warning("Rejected cycle-forming causal edge '%s -> %s'", src, tgt)
                return {"updated": False, "reason": "cycle_detected", "source": src, "target": tgt}

            edge = self._edges.get(key) or {
                "source": src,
                "target": tgt,
                "weight": 0.5,
                "confidence": 0.0,
                "observations": 0,
                "positive_outcomes": 0,
                "negative_outcomes": 0,
                "last_effect": None,
                "evidence": [],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

            obs = int(edge.get("observations", 0)) + 1
            pos = int(edge.get("positive_outcomes", 0))
            neg = int(edge.get("negative_outcomes", 0))
            weight = float(edge.get("weight", 0.5))

            if outcome_success is True:
                pos += 1
            elif outcome_success is False:
                neg += 1

            if weight_delta is not None and math.isfinite(float(weight_delta)):
                weight = _clamp(weight + float(weight_delta), 0.0, 1.0)
            elif effect_size is not None and math.isfinite(float(effect_size)):
                eff = _clamp(float(effect_size), 0.0, 1.0)
                alpha = 1.0 / min(10.0, obs + 1.0)
                weight = _clamp((1.0 - alpha) * weight + alpha * eff, 0.0, 1.0)
                edge["last_effect"] = round(eff, 4)
            elif outcome_success is not None:
                weight = _clamp((pos + 1.0) / (pos + neg + 2.0), 0.0, 1.0)

            confidence = round(1.0 - math.exp(-0.35 * obs), 4)
            ev_list = list(edge.get("evidence", []))
            if evidence:
                ev_str = str(evidence).strip()
                if ev_str and ev_str not in ev_list:
                    ev_list.append(ev_str)
                    if len(ev_list) > 5:
                        ev_list = ev_list[-5:]

            edge.update({
                "source": src,
                "target": tgt,
                "weight": round(weight, 4),
                "confidence": confidence,
                "observations": obs,
                "positive_outcomes": pos,
                "negative_outcomes": neg,
                "evidence": ev_list,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            self._edges[key] = edge
            self._persist()
            return {"updated": True, "edge": dict(edge)}

    def get_causal_edges(
        self,
        source: Optional[str] = None,
        target: Optional[str] = None,
        min_weight: float = 0.0,
        min_observations: int = 0,
    ) -> List[Dict[str, Any]]:
        """Returns persisted causal edges matching optional filters, sorted by strength."""
        src_filter = source.strip().lower() if source else None
        tgt_filter = target.strip().lower() if target else None
        with self._lock:
            matched: List[Dict[str, Any]] = []
            for edge in self._edges.values():
                if src_filter and str(edge.get("source", "")).lower() != src_filter:
                    continue
                if tgt_filter and str(edge.get("target", "")).lower() != tgt_filter:
                    continue
                if float(edge.get("weight", 0.0)) < float(min_weight):
                    continue
                if int(edge.get("observations", 0)) < int(min_observations):
                    continue
                matched.append(dict(edge))
        matched.sort(key=lambda e: float(e.get("weight", 0.0)) * max(0.1, float(e.get("confidence", 0.1))), reverse=True)
        return matched


class CounterfactualEngine:
    """Deliberative simulator computing predictive consequences and counterfactual regret."""

    _CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
        "cache": ("cache", "memoize", "store", "buffer"),
        "parallel": ("parallel", "async", "swarm", "concurrent"),
        "verify": ("verify", "audit", "sandbox", "strict"),
        "direct": ("direct", "fast_path", "bypass"),
    }

    def __init__(self, causal_dag_path: Optional[Path] = None) -> None:
        self.simulation_history: List[Dict[str, Any]] = []
        self.causal_dag = CausalDAG(storage_path=causal_dag_path)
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

        self.causal_dag.update_causal_edge(
            source=f"action:{cat}",
            target="outcome:reward",
            outcome_success=(r >= 0.5),
            effect_size=r,
            evidence=f"Observed reward={round(r, 3)} for {category_or_name}",
        )
        if observed_latency_ms is not None and math.isfinite(float(observed_latency_ms)):
            self.causal_dag.update_causal_edge(
                source=f"action:{cat}",
                target="outcome:low_latency",
                outcome_success=(float(observed_latency_ms) <= 150.0),
                evidence=f"Observed latency={round(float(observed_latency_ms), 1)}ms",
            )
        if observed_risk is not None and math.isfinite(float(observed_risk)):
            self.causal_dag.update_causal_edge(
                source=f"action:{cat}",
                target="outcome:low_risk",
                outcome_success=(float(observed_risk) <= 0.25),
                evidence=f"Observed risk={round(float(observed_risk), 3)}",
            )

        return {"category": cat, "samples": prior["samples"], "updated_reward_mean": round(prior["reward_alpha"] / (prior["reward_alpha"] + prior["reward_beta"]), 4)}

    def update_causal_edge(
        self,
        source: str,
        target: str,
        outcome_success: Optional[bool] = None,
        effect_size: Optional[float] = None,
        weight_delta: Optional[float] = None,
        evidence: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Updates a persistent online causal edge in the engine's CausalDAG."""
        return self.causal_dag.update_causal_edge(
            source=source,
            target=target,
            outcome_success=outcome_success,
            effect_size=effect_size,
            weight_delta=weight_delta,
            evidence=evidence,
        )

    def get_causal_edges(
        self,
        source: Optional[str] = None,
        target: Optional[str] = None,
        min_weight: float = 0.0,
        min_observations: int = 0,
    ) -> List[Dict[str, Any]]:
        """Retrieves persisted causal edges from the engine's CausalDAG."""
        return self.causal_dag.get_causal_edges(
            source=source,
            target=target,
            min_weight=min_weight,
            min_observations=min_observations,
        )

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

            # Incorporate learned online CausalDAG edges for this action category
            dag_edges = self.causal_dag.get_causal_edges(source=f"action:{category}", min_observations=1)
            for edge in dag_edges:
                if edge.get("target") == "outcome:reward":
                    dag_adj = (float(edge.get("weight", 0.5)) - 0.5) * 0.12 * float(edge.get("confidence", 0.5))
                    pred_reward = _clamp(pred_reward + dag_adj, 0.0, 1.0)
                    ripples.append(
                        f"Online CausalDAG prior: {edge['source']} -> {edge['target']} "
                        f"(w={edge['weight']}, obs={edge['observations']})"
                    )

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
