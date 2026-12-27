"""
AxomAI Continuous Learning Engine - Autonomous Prediction Engine (Phase 7).
Transforms passive knowledge ingestion into empirical scientific learning:
1. Emits falsifiable predictions with explicit confidence calibration and verification deadlines.
2. Evaluates observed real-world outcomes against prior predictions.
3. Fully persists all prediction outcomes across daemon reboots (fixing the persistence bug).
4. Calculates empirical prediction error (Brier score / calibration curve).
5. Executes closed-loop Root Cause Learning on refuted predictions (remedial policy updates).
"""

import logging
import re
import threading
import time
import json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from pathlib import Path

from axomai.config import settings
from axomai.cognition.self_model import self_model
from axomai.cognition.belief_manager import belief_manager
from axomai.memory.episodic_memory import episodic_memory

logger = logging.getLogger(__name__)

@dataclass
class FalsifiablePrediction:
    prediction_id: str
    domain: str
    target_entity: str
    hypothesis: str
    predicted_outcome: str
    confidence: float  # Epistemic confidence between 0.0 and 1.0
    deadline: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: str = "PENDING_VERIFICATION"  # PENDING_VERIFICATION, CONFIRMED, REFUTED
    actual_outcome: Optional[str] = None
    prediction_error: Optional[float] = None
    calibration_adjustment: Optional[float] = None
    root_cause: Optional[str] = None
    remedial_policy: Optional[str] = None

class PredictionEngine:
    """Scientific hypothesis formulation, persistent calibration ledger, and root-cause learner."""

    def __init__(self):
        self.storage_path = settings.STORAGE_DIR / "prediction_records.jsonl"
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.all_predictions: Dict[str, FalsifiablePrediction] = {}
        self.prediction_counter: int = 0
        self._load_all_predictions()

    def _load_all_predictions(self):
        """
        Loads ALL historical predictions (Pending, Confirmed, Refuted)
        with deduplication, fixing the reboot amnesia bug.
        """
        with self._lock:
            if self.storage_path.exists():
                try:
                    with open(self.storage_path, "r", encoding="utf-8") as f:
                        for line in f:
                            if line.strip():
                                data = json.loads(line.strip())
                                pred = FalsifiablePrediction(**data)
                                # Retain latest state for each prediction_id
                                self.all_predictions[pred.prediction_id] = pred
                                try:
                                    num_part = int(pred.prediction_id.split("_")[-1])
                                    self.prediction_counter = max(self.prediction_counter, num_part)
                                except Exception as exc:
                                    logger.warning("Failed parsing prediction_id '%s': %s", pred.prediction_id, exc)
                except Exception as exc:
                    logger.warning("Failed loading predictions from %s: %s", self.storage_path, exc)

    def _persist_record(self, pred: FalsifiablePrediction):
        """Appends/updates prediction record in persistent storage."""
        with self._lock:
            try:
                with open(self.storage_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(asdict(pred)) + "\n")
            except Exception as exc:
                logger.warning("Failed persisting prediction '%s': %s", pred.prediction_id, exc)

    def emit_prediction(
        self,
        domain: str,
        target_entity: str,
        hypothesis: str,
        predicted_outcome: str,
        confidence: float,
        deadline: Optional[str] = None
    ) -> FalsifiablePrediction:
        """
        Registers an empirical, testable prediction with explicit confidence score.
        """
        with self._lock:
            self.prediction_counter += 1
            pid = f"pred_{self.prediction_counter:04d}"
            deadline_str = deadline or datetime.now(timezone.utc).isoformat()

            pred = FalsifiablePrediction(
                prediction_id=pid,
                domain=domain,
                target_entity=target_entity,
                hypothesis=hypothesis,
                predicted_outcome=predicted_outcome,
                confidence=max(0.1, min(0.99, float(confidence))),
                deadline=deadline_str
            )
            self.all_predictions[pid] = pred
            self._persist_record(pred)
            return pred

    def evaluate_prediction(
        self,
        prediction_id: str,
        actual_outcome: str,
        is_correct: bool
    ) -> Dict[str, Any]:
        """
        Compares reality against prediction, computes Brier error, performs root cause
        analysis on failures, and updates decision policy.
        """
        with self._lock:
            pred = self.all_predictions.get(prediction_id)
            if not pred:
                return {"status": "PREDICTION_NOT_FOUND", "prediction_id": prediction_id}

            outcome_binary = 1.0 if is_correct else 0.0
            error = round(abs(pred.confidence - outcome_binary), 3)
            brier_score = round((pred.confidence - outcome_binary) ** 2, 4)

            pred.status = "CONFIRMED" if is_correct else "REFUTED"
            pred.actual_outcome = actual_outcome
            pred.prediction_error = error

            # 1. Metacognitive Calibration Update in Self-Model
            new_calibration = self_model.calibrate_domain(
                domain=pred.domain,
                predicted_confidence=pred.confidence,
                actual_success=is_correct
            )
            pred.calibration_adjustment = new_calibration

            # 2. Closed-Loop Root Cause Learning
            root_cause_info = {}
            if not is_correct:
                root_cause_info = self._execute_root_cause_learning(pred, actual_outcome)
                pred.root_cause = root_cause_info.get("root_cause")
                pred.remedial_policy = root_cause_info.get("remedial_policy")
            else:
                # Strengthen belief upon empirical confirmation
                try:
                    belief_manager.update_belief(
                        claim_id=f"belief_{pred.target_entity}",
                        evidence_confidence=pred.confidence,
                        weight_delta=0.15
                    )
                except Exception as exc:
                    logger.warning("Failed updating belief for confirmed prediction '%s': %s", prediction_id, exc)

            # 3. Persist Updated Outcome
            self.all_predictions[prediction_id] = pred
            self._persist_record(pred)

            return {
                "prediction_id": prediction_id,
                "status": pred.status,
                "domain": pred.domain,
                "hypothesis": pred.hypothesis,
                "predicted_outcome": pred.predicted_outcome,
                "actual_outcome": actual_outcome,
                "is_correct": is_correct,
                "prediction_error": error,
                "brier_score": brier_score,
                "new_calibration": new_calibration,
                "root_cause_learning": root_cause_info
            }

    def _execute_root_cause_learning(self, pred: FalsifiablePrediction, actual_outcome: str) -> Dict[str, Any]:
        """
        Closed-loop root cause diagnosis:
        Identifies why the assumption failed and generates a permanent remedial policy.
        """
        root_cause = f"Falsified assumption: Expected '{pred.predicted_outcome}' but observed '{actual_outcome}' in {pred.domain}."
        remedial_policy = f"Policy Update: For {pred.domain} entities ({pred.target_entity}), mandate multi-source corroboration before high-conviction forecasting."

        # Log lesson to permanent episodic memory
        try:
            episodic_memory.record_episode(
                query=f"Prediction Error Diagnosis: {pred.prediction_id} ({pred.domain})",
                agent_id="prediction_engine",
                outcome_status="PREDICTION_REFUTED",
                reward_score=0.20,
                reflection=root_cause,
                lesson_learned=remedial_policy,
                metadata={"prediction_id": pred.prediction_id, "error": pred.prediction_error}
            )
        except Exception as exc:
            logger.warning("Failed recording root-cause episode for '%s': %s", pred.prediction_id, exc)

        # Penalize and mark disputed in belief manager
        try:
            belief_manager.update_belief(
                claim_id=f"belief_{pred.target_entity}",
                evidence_confidence=pred.confidence,
                weight_delta=-0.35
            )
        except Exception as exc:
            logger.warning("Failed penalizing belief for refuted prediction '%s': %s", pred.prediction_id, exc)

        return {
            "root_cause": root_cause,
            "remedial_policy": remedial_policy
        }

    def _match_metric_trajectory(
        self,
        pred: FalsifiablePrediction,
        trajectories: Dict[str, Any],
    ) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
        """Finds a world_model.metric_trajectories series matching a prediction."""
        if not isinstance(trajectories, dict) or not trajectories:
            return None
        target = (pred.target_entity or "").strip().lower()
        domain = (pred.domain or "").strip().lower()
        candidates = [target, f"{domain}.{target}", f"{domain}_{target}", domain]
        lower_map = {str(k).lower(): str(k) for k in trajectories.keys()}
        for cand in candidates:
            if cand and cand in lower_map:
                orig_key = lower_map[cand]
                samples = trajectories.get(orig_key)
                if isinstance(samples, list) and samples:
                    return orig_key, samples
        for k_low, orig_key in lower_map.items():
            if target and (target in k_low or k_low in target):
                samples = trajectories.get(orig_key)
                if isinstance(samples, list) and samples:
                    return orig_key, samples
        return None

    @staticmethod
    def _evaluate_trajectory_outcome(
        pred: FalsifiablePrediction,
        metric_key: str,
        samples: List[Dict[str, Any]],
    ) -> Optional[Tuple[str, bool]]:
        """Evaluates a pending prediction against numeric metric trajectory samples."""
        vals: List[float] = []
        for s in samples:
            if isinstance(s, dict) and isinstance(s.get("value"), (int, float)):
                vals.append(float(s["value"]))
        if not vals:
            return None

        latest = vals[-1]
        outcome_text = (pred.predicted_outcome or "").strip().lower()
        is_correct: Optional[bool] = None

        cmp_match = re.search(r"(>=|<=|==|>|<|=)\s*(-?\d+(?:\.\d+)?)", outcome_text)
        if cmp_match:
            op_str, num_str = cmp_match.group(1), float(cmp_match.group(2))
            tol = max(0.05, 0.05 * abs(num_str))
            if op_str == ">=":
                is_correct = latest >= num_str
            elif op_str == "<=":
                is_correct = latest <= num_str
            elif op_str == ">":
                is_correct = latest > num_str
            elif op_str == "<":
                is_correct = latest < num_str
            else:
                is_correct = abs(latest - num_str) <= tol
        elif any(k in outcome_text for k in ("increase", "improve", "rise", "higher", "up", "grow", "gain", "positive", "spike")):
            if len(vals) >= 2:
                prev = vals[-2] if vals[-1] != vals[-2] else vals[0]
                is_correct = latest > prev
            else:
                is_correct = latest > 0.0
        elif any(k in outcome_text for k in ("decrease", "drop", "fall", "lower", "down", "reduce", "decline", "negative")):
            if len(vals) >= 2:
                prev = vals[-2] if vals[-1] != vals[-2] else vals[0]
                is_correct = latest < prev
            else:
                is_correct = latest < 0.0
        elif any(k in outcome_text for k in ("stable", "steady", "unchanged", "flat", "nominal")):
            if len(vals) >= 2:
                prev = vals[-2]
                rel_change = abs(latest - prev) / max(1.0, abs(prev))
                is_correct = rel_change <= 0.10
            else:
                return None
        elif any(k in outcome_text for k in ("success", "pass", "healthy", "confirmed", "true", "optimal")):
            is_correct = (latest >= 0.5) if (0.0 <= latest <= 1.0) else (latest > 0.0)
        elif any(k in outcome_text for k in ("fail", "error", "refuted", "false", "degrade", "breach")):
            is_correct = (latest < 0.5) if (0.0 <= latest <= 1.0) else (latest <= 0.0)
        else:
            num_match = re.search(r"(-?\d+(?:\.\d+)?)", outcome_text)
            if num_match:
                target_val = float(num_match.group(1))
                tol = max(0.05, 0.10 * abs(target_val))
                is_correct = abs(latest - target_val) <= tol

        if is_correct is None:
            return None
        actual_desc = f"Metric '{metric_key}' observed={round(latest, 4)} (samples={len(vals)})"
        return actual_desc, bool(is_correct)

    @staticmethod
    def _match_mission_outcome(
        pred: FalsifiablePrediction,
        outcomes: List[Dict[str, Any]],
    ) -> Optional[Tuple[str, bool]]:
        """Matches a pending prediction against observed mission or entity outcome records."""
        target = (pred.target_entity or "").strip().lower()
        domain = (pred.domain or "").strip().lower()
        pred_out = (pred.predicted_outcome or "").strip().lower()
        expects_failure = any(k in pred_out for k in ("fail", "error", "refut", "false", "abort"))

        for rec in outcomes:
            if not isinstance(rec, dict):
                continue
            rec_pid = str(rec.get("prediction_id") or "").strip()
            rec_target = str(rec.get("target_entity") or rec.get("entity_id") or rec.get("mission_id") or "").strip().lower()
            rec_domain = str(rec.get("domain") or "").strip().lower()

            matched = (
                (rec_pid and rec_pid == pred.prediction_id)
                or (target and rec_target and (target == rec_target or target in rec_target or rec_target in target))
                or (domain and rec_domain and domain == rec_domain and not rec_target)
            )
            if not matched:
                continue

            if "is_correct" in rec and isinstance(rec["is_correct"], bool):
                actual_str = str(rec.get("actual_outcome") or rec.get("outcome") or rec.get("status") or ("CONFIRMED" if rec["is_correct"] else "REFUTED"))
                return actual_str, bool(rec["is_correct"])

            if "success" in rec and isinstance(rec["success"], bool):
                is_corr = (not rec["success"]) if expects_failure else rec["success"]
                actual_str = str(rec.get("actual_outcome") or rec.get("outcome") or rec.get("status") or ("success" if rec["success"] else "failure"))
                return actual_str, bool(is_corr)

            actual_raw = rec.get("actual_outcome") or rec.get("outcome") or rec.get("status")
            if isinstance(actual_raw, str) and actual_raw.strip():
                actual_low = actual_raw.strip().lower()
                if pred_out and (pred_out in actual_low or actual_low in pred_out):
                    return actual_raw, True
                if any(k in actual_low for k in ("success", "completed", "passed", "confirmed", "achieved", "ok")):
                    return actual_raw, (not expects_failure)
                if any(k in actual_low for k in ("fail", "error", "aborted", "refuted", "timeout")):
                    return actual_raw, expects_failure

            reward = rec.get("reward_score")
            if isinstance(reward, (int, float)):
                r_ok = float(reward) >= 0.5
                is_corr = (not r_ok) if expects_failure else r_ok
                return f"Mission reward_score={round(float(reward), 4)}", bool(is_corr)

        return None

    def auto_verify_pending_predictions(
        self,
        world_model: Any,
        mission_outcomes: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Evaluates PENDING_VERIFICATION predictions against observed world_model.metric_trajectories
        or mission outcomes and calls evaluate_prediction() automatically.
        """
        with self._lock:
            pending = [
                p for p in self.all_predictions.values()
                if p.status == "PENDING_VERIFICATION"
            ]

        trajectories: Dict[str, Any] = getattr(world_model, "metric_trajectories", None) or {}
        outcomes: List[Dict[str, Any]] = []
        if isinstance(mission_outcomes, list):
            outcomes.extend(mission_outcomes)
        wm_outcomes = getattr(world_model, "mission_outcomes", None)
        if isinstance(wm_outcomes, list):
            outcomes.extend(wm_outcomes)
        elif isinstance(wm_outcomes, dict):
            for k, v in wm_outcomes.items():
                if isinstance(v, dict):
                    outcomes.append({"mission_id": k, **v})
        wm_entities = getattr(world_model, "entities", None)
        if isinstance(wm_entities, dict):
            for eid, edata in wm_entities.items():
                if isinstance(edata, dict) and any(f in edata for f in ("outcome", "actual_outcome", "success", "is_correct", "reward_score", "status")):
                    outcomes.append({"entity_id": eid, **edata})

        results: List[Dict[str, Any]] = []
        confirmed_count = 0
        refuted_count = 0

        for pred in pending:
            verdict = self._match_mission_outcome(pred, outcomes)
            if verdict is None:
                matched_traj = self._match_metric_trajectory(pred, trajectories)
                if matched_traj is not None:
                    metric_key, samples = matched_traj
                    verdict = self._evaluate_trajectory_outcome(pred, metric_key, samples)

            if verdict is not None:
                actual_outcome, is_correct = verdict
                eval_res = self.evaluate_prediction(
                    prediction_id=pred.prediction_id,
                    actual_outcome=actual_outcome,
                    is_correct=is_correct,
                )
                results.append(eval_res)
                if eval_res.get("status") == "CONFIRMED":
                    confirmed_count += 1
                elif eval_res.get("status") == "REFUTED":
                    refuted_count += 1

        with self._lock:
            remaining_pending = sum(1 for p in self.all_predictions.values() if p.status == "PENDING_VERIFICATION")

        return {
            "checked_pending": len(pending),
            "verified_count": len(results),
            "confirmed_count": confirmed_count,
            "refuted_count": refuted_count,
            "remaining_pending": remaining_pending,
            "results": results,
        }

    def get_empirical_performance(self) -> Dict[str, Any]:
        """
        Returns lifetime historical performance (survives process reboots).
        """
        with self._lock:
            all_preds = list(self.all_predictions.values())
        total = len(all_preds)
        evaluated = [p for p in all_preds if p.status in ["CONFIRMED", "REFUTED"]]
        correct = [p for p in evaluated if p.status == "CONFIRMED"]
        refuted = [p for p in evaluated if p.status == "REFUTED"]

        acc = round((len(correct) / len(evaluated)) * 100, 2) if evaluated else 0.0
        avg_brier = round(
            sum((p.confidence - (1.0 if p.status == "CONFIRMED" else 0.0)) ** 2 for p in evaluated) / len(evaluated), 4
        ) if evaluated else 0.0

        return {
            "total_lifetime_predictions": total,
            "evaluated_count": len(evaluated),
            "confirmed_count": len(correct),
            "refuted_count": len(refuted),
            "pending_count": total - len(evaluated),
            "empirical_accuracy_pct": acc,
            "average_brier_score": avg_brier,
            "persistence_status": "DURABLE_ALL_HISTORY_LOADED"
        }

    def get_calibrated_confidence(self, domain: str, raw_confidence: float) -> float:
        """Adjusts raw confidence using empirical domain calibration (actual hit-rate vs mean predicted confidence)."""
        raw = max(0.05, min(0.99, float(raw_confidence)))
        with self._lock:
            domain_eval = [
                p for p in self.all_predictions.values()
                if p.domain == domain and p.status in ("CONFIRMED", "REFUTED")
            ]
        if len(domain_eval) < 3:
            return round(raw, 4)
        mean_pred = sum(p.confidence for p in domain_eval) / len(domain_eval)
        actual_rate = sum(1.0 if p.status == "CONFIRMED" else 0.0 for p in domain_eval) / len(domain_eval)
        ratio = actual_rate / max(0.1, mean_pred)
        calibrated = max(0.05, min(0.99, raw * ratio))
        return round(calibrated, 4)

    def get_calibration_report(self) -> Dict[str, Any]:
        """Returns domain-level empirical calibration and overall Brier score."""
        perf = self.get_empirical_performance()
        by_domain: Dict[str, List[FalsifiablePrediction]] = {}
        for p in self.all_predictions.values():
            if p.status in ("CONFIRMED", "REFUTED"):
                by_domain.setdefault(p.domain, []).append(p)
        domains: Dict[str, Dict[str, Any]] = {}
        for dom, preds in by_domain.items():
            mean_c = sum(p.confidence for p in preds) / len(preds)
            acc = sum(1.0 if p.status == "CONFIRMED" else 0.0 for p in preds) / len(preds)
            domains[dom] = {
                "count": len(preds),
                "mean_confidence": round(mean_c, 4),
                "empirical_accuracy": round(acc, 4),
                "calibration_error": round(abs(mean_c - acc), 4),
            }
        perf["domain_calibration"] = domains
        return perf

prediction_engine = PredictionEngine()
