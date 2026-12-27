"""
AxomAI DPO & SFT Trainer Preparation Pipeline.
Mines TrajectoryCollector's PII-scrubbed training_trajectories.jsonl into:
  - DPO preference pairs (storage/dpo_pairs.jsonl)
  - SFT instruction-tuning records (storage/sft_dataset.jsonl)
and reports honest training readiness metrics via get_training_readiness().
"""

import json
import logging
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from axomai.config import settings

logger = logging.getLogger(__name__)


class DPOTrainerPrep:
    """Mines collected agent trajectories into DPO preference pairs and SFT datasets."""

    def __init__(
        self,
        trajectories_path: Optional[Path] = None,
        dpo_output_path: Optional[Path] = None,
        sft_output_path: Optional[Path] = None,
        min_dpo_pairs_ready: int = 50,
        min_sft_records_ready: int = 100,
        min_reward_threshold: float = 0.0,
    ) -> None:
        self.trajectories_path: Path = trajectories_path or (settings.STORAGE_DIR / "training_trajectories.jsonl")
        self.dpo_output_path: Path = dpo_output_path or (settings.STORAGE_DIR / "dpo_pairs.jsonl")
        self.sft_output_path: Path = sft_output_path or (settings.STORAGE_DIR / "sft_dataset.jsonl")
        self.min_dpo_pairs_ready = max(1, int(min_dpo_pairs_ready))
        self.min_sft_records_ready = max(1, int(min_sft_records_ready))
        self.min_reward_threshold = float(min_reward_threshold)
        self._lock = threading.Lock()

        self.dpo_output_path.parent.mkdir(parents=True, exist_ok=True)
        self.sft_output_path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _normalize_text(text: Optional[str]) -> str:
        """Collapses whitespace for prompt/response comparison and deduplication."""
        if not text:
            return ""
        return " ".join(str(text).split()).strip()

    def _load_source_records(self) -> Tuple[List[Dict[str, Any]], int]:
        """Loads valid JSON dict rows from training_trajectories.jsonl."""
        rows: List[Dict[str, Any]] = []
        malformed = 0
        if not self.trajectories_path.exists():
            return rows, malformed

        with self._lock:
            try:
                with open(self.trajectories_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            parsed = json.loads(line)
                            if isinstance(parsed, dict):
                                rows.append(parsed)
                            else:
                                malformed += 1
                        except json.JSONDecodeError:
                            malformed += 1
            except Exception as exc:
                logger.warning("Failed reading source trajectories from %s: %s", self.trajectories_path, exc)
        return rows, malformed

    @staticmethod
    def _count_jsonl_records(path: Path) -> Dict[str, Any]:
        """Counts records, verified records, and average reward in a JSONL file."""
        count = 0
        verified = 0
        reward_sum = 0.0
        if not path.exists():
            return {"count": 0, "verified": 0, "avg_reward": 0.0}
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(row, dict):
                        continue
                    count += 1
                    if row.get("verified"):
                        verified += 1
                    try:
                        reward_sum += float(row.get("reward", 0.0) or 0.0)
                    except (TypeError, ValueError):
                        pass
        except Exception as exc:
            logger.warning("Failed counting JSONL records at %s: %s", path, exc)
        avg_reward = round(reward_sum / count, 4) if count else 0.0
        return {"count": count, "verified": verified, "avg_reward": avg_reward}

    def mine_datasets(
        self,
        verified_only: bool = False,
        min_reward: Optional[float] = None,
        deduplicate: bool = True,
        synthesize_implicit_pairs: bool = True,
    ) -> Dict[str, Any]:
        """
        Mines training_trajectories.jsonl into DPO preference pairs (dpo_pairs.jsonl)
        and SFT instruction records (sft_dataset.jsonl).
        """
        threshold = self.min_reward_threshold if min_reward is None else float(min_reward)
        raw_rows, malformed = self._load_source_records()

        if not raw_rows:
            return {
                "status": "NO_SOURCE_DATA",
                "source_path": str(self.trajectories_path),
                "dpo_output_path": str(self.dpo_output_path),
                "sft_output_path": str(self.sft_output_path),
                "total_source_records": 0,
                "skipped_malformed": malformed,
                "dpo_pairs_written": 0,
                "sft_records_written": 0,
                "explicit_dpo_pairs": 0,
                "implicit_dpo_pairs": 0,
                "verified_dpo_pairs": 0,
                "verified_sft_records": 0,
            }

        dpo_pairs: List[Dict[str, Any]] = []
        sft_records: List[Dict[str, Any]] = []
        seen_dpo: set[Tuple[str, str, str]] = set()
        seen_sft: Dict[Tuple[str, str], Dict[str, Any]] = {}
        grouped_by_prompt: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        explicit_dpo_count = 0
        implicit_dpo_count = 0

        for row in raw_rows:
            prompt = str(row.get("prompt") or "").strip()
            chosen = str(row.get("chosen") or "").strip()
            rejected = str(row.get("rejected") or "").strip() or None
            is_verified = bool(row.get("verified", False))
            try:
                reward = round(float(row.get("reward", 0.0) or 0.0), 4)
            except (TypeError, ValueError):
                reward = 0.0

            if not prompt or not chosen:
                continue

            norm_prompt = self._normalize_text(prompt)
            norm_chosen = self._normalize_text(chosen)

            # Collect all valid rows for potential implicit reward pairing before strict filtering
            grouped_by_prompt[norm_prompt].append(
                {
                    "prompt": prompt,
                    "chosen": chosen,
                    "rejected": rejected,
                    "verified": is_verified,
                    "reward": reward,
                    "agent_id": row.get("agent_id"),
                    "reasoning_mode": row.get("reasoning_mode"),
                    "timestamp": row.get("timestamp"),
                }
            )

            if verified_only and not is_verified:
                continue
            if reward < threshold:
                continue

            # 1. Explicit DPO pair when rejected response is distinct from chosen
            if rejected:
                norm_rejected = self._normalize_text(rejected)
                if norm_rejected and norm_rejected != norm_chosen:
                    dpo_key = (norm_prompt, norm_chosen, norm_rejected)
                    if not deduplicate or dpo_key not in seen_dpo:
                        seen_dpo.add(dpo_key)
                        dpo_pairs.append(
                            {
                                "prompt": prompt,
                                "chosen": chosen,
                                "rejected": rejected,
                                "agent_id": row.get("agent_id"),
                                "verified": is_verified,
                                "reward": reward,
                                "reasoning_mode": row.get("reasoning_mode"),
                                "source": "explicit_dpo",
                                "timestamp": row.get("timestamp"),
                            }
                        )
                        explicit_dpo_count += 1

            # 2. SFT record from every valid (prompt, chosen)
            sft_record = {
                "prompt": prompt,
                "completion": chosen,
                "messages": [
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": chosen},
                ],
                "agent_id": row.get("agent_id"),
                "verified": is_verified,
                "reward": reward,
                "reasoning_mode": row.get("reasoning_mode"),
                "timestamp": row.get("timestamp"),
            }
            sft_key = (norm_prompt, norm_chosen)
            if not deduplicate:
                sft_records.append(sft_record)
            else:
                existing = seen_sft.get(sft_key)
                if existing is None or (is_verified and not existing["verified"]) or (reward > existing["reward"]):
                    seen_sft[sft_key] = sft_record

        if deduplicate:
            sft_records = list(seen_sft.values())

        # 3. Synthesize implicit preference pairs when same prompt has higher- vs lower-reward trajectories
        if synthesize_implicit_pairs:
            for norm_prompt, candidates in grouped_by_prompt.items():
                if len(candidates) < 2:
                    continue
                ranked = sorted(
                    candidates,
                    key=lambda c: (bool(c["verified"]), float(c["reward"])),
                    reverse=True,
                )
                best = ranked[0]
                if verified_only and not best["verified"]:
                    continue
                if best["reward"] < threshold:
                    continue
                for loser in ranked[1:]:
                    if best["chosen"] == loser["chosen"]:
                        continue
                    if (best["verified"] and not loser["verified"]) or (best["reward"] > loser["reward"]):
                        norm_chosen = self._normalize_text(best["chosen"])
                        norm_rejected = self._normalize_text(loser["chosen"])
                        if not norm_rejected or norm_rejected == norm_chosen:
                            continue
                        dpo_key = (norm_prompt, norm_chosen, norm_rejected)
                        if not deduplicate or dpo_key not in seen_dpo:
                            seen_dpo.add(dpo_key)
                            dpo_pairs.append(
                                {
                                    "prompt": best["prompt"],
                                    "chosen": best["chosen"],
                                    "rejected": loser["chosen"],
                                    "agent_id": best.get("agent_id"),
                                    "verified": best["verified"],
                                    "reward": best["reward"],
                                    "rejected_reward": loser["reward"],
                                    "reasoning_mode": best.get("reasoning_mode"),
                                    "source": "implicit_reward_pair",
                                    "timestamp": best.get("timestamp"),
                                }
                            )
                            implicit_dpo_count += 1
                        break

        with self._lock:
            self.dpo_output_path.parent.mkdir(parents=True, exist_ok=True)
            self.sft_output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.dpo_output_path, "w", encoding="utf-8") as f_dpo:
                for item in dpo_pairs:
                    f_dpo.write(json.dumps(item, ensure_ascii=False) + "\n")
            with open(self.sft_output_path, "w", encoding="utf-8") as f_sft:
                for item in sft_records:
                    f_sft.write(json.dumps(item, ensure_ascii=False) + "\n")

        return {
            "status": "MINED",
            "source_path": str(self.trajectories_path),
            "dpo_output_path": str(self.dpo_output_path),
            "sft_output_path": str(self.sft_output_path),
            "total_source_records": len(raw_rows),
            "skipped_malformed": malformed,
            "dpo_pairs_written": len(dpo_pairs),
            "sft_records_written": len(sft_records),
            "explicit_dpo_pairs": explicit_dpo_count,
            "implicit_dpo_pairs": implicit_dpo_count,
            "verified_dpo_pairs": sum(1 for item in dpo_pairs if item.get("verified")),
            "verified_sft_records": sum(1 for item in sft_records if item.get("verified")),
        }

    def get_training_readiness(self) -> Dict[str, Any]:
        """Returns honest readiness status for DPO and SFT fine-tuning."""
        source_stats = self._count_jsonl_records(self.trajectories_path)
        dpo_stats = self._count_jsonl_records(self.dpo_output_path)
        sft_stats = self._count_jsonl_records(self.sft_output_path)

        dpo_count = dpo_stats["count"]
        sft_count = sft_stats["count"]

        dpo_ready = dpo_count >= self.min_dpo_pairs_ready
        sft_ready = sft_count >= self.min_sft_records_ready
        ready_for_training = dpo_ready or sft_ready

        if dpo_ready and sft_ready:
            status = "READY"
            next_step = "Ready for SFT + DPO LoRA fine-tuning."
        elif ready_for_training:
            status = "PARTIAL_READY"
            next_step = (
                "DPO dataset is ready; collect more verified SFT trajectories."
                if dpo_ready
                else "SFT dataset is ready; collect more preference pairs for DPO."
            )
        elif source_stats["count"] > 0 and (dpo_count == 0 and sft_count == 0):
            status = "NEEDS_MINING"
            next_step = "Source trajectories exist; run mine_datasets() to build DPO/SFT JSONL files."
        else:
            status = "COLLECTING"
            next_step = (
                f"Collect at least {self.min_dpo_pairs_ready} DPO pairs "
                f"and {self.min_sft_records_ready} SFT records."
            )

        return {
            "status": status,
            "ready_for_training": ready_for_training,
            "dpo_ready": dpo_ready,
            "sft_ready": sft_ready,
            "source_records": source_stats["count"],
            "source_verified_records": source_stats["verified"],
            "source_avg_reward": source_stats["avg_reward"],
            "dpo_pairs": dpo_count,
            "verified_dpo_pairs": dpo_stats["verified"],
            "dpo_avg_reward": dpo_stats["avg_reward"],
            "sft_records": sft_count,
            "verified_sft_records": sft_stats["verified"],
            "sft_avg_reward": sft_stats["avg_reward"],
            "min_dpo_pairs_ready": self.min_dpo_pairs_ready,
            "min_sft_records_ready": self.min_sft_records_ready,
            "dpo_progress_pct": min(100.0, round((dpo_count / self.min_dpo_pairs_ready) * 100.0, 2)),
            "sft_progress_pct": min(100.0, round((sft_count / self.min_sft_records_ready) * 100.0, 2)),
            "trajectories_path": str(self.trajectories_path),
            "dpo_output_path": str(self.dpo_output_path),
            "sft_output_path": str(self.sft_output_path),
            "recommended_next_step": next_step,
        }


dpo_trainer_prep = DPOTrainerPrep()
