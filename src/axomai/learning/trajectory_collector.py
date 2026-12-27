"""
AxomAI Trajectory Collector - PII-Scrubbed SFT/DPO Training Flywheel.
Captures verified reasoning traces, tool executions, and self-corrections
into structured JSONL for future open-weight fine-tuning.
"""

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from axomai.agents.z_sentinel.guardrails.pii_masker import pii_masker
from axomai.config import settings

logger = logging.getLogger(__name__)


class TrajectoryCollector:
    """Thread-safe, PII-scrubbed SFT/DPO trajectory logger."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.storage_path = path or (settings.STORAGE_DIR / "training_trajectories.jsonl")
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record_trajectory(
        self,
        prompt: str,
        chosen_response: str,
        agent_id: str,
        reasoning_trace: Optional[Dict[str, Any]] = None,
        rejected_response: Optional[str] = None,
        verified: bool = False,
        reward: float = 0.0,
    ) -> Dict[str, Any]:
        """Scrubs PII and appends a verified SFT (or DPO if rejected_response given) record."""
        clean_prompt, _ = pii_masker.mask(prompt or "")
        clean_chosen, _ = pii_masker.mask(chosen_response or "")
        clean_rejected = None
        if rejected_response:
            clean_rejected, _ = pii_masker.mask(rejected_response)

        record: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent_id": agent_id,
            "format": "dpo" if clean_rejected else "sft",
            "prompt": clean_prompt,
            "chosen": clean_chosen,
            "rejected": clean_rejected,
            "verified": bool(verified),
            "reward": round(float(reward), 4),
            "reasoning_mode": (reasoning_trace or {}).get("reasoning_mode"),
        }
        with self._lock:
            try:
                with open(self.storage_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception as exc:
                logger.warning("Failed to persist training trajectory: %s", exc)
        return record

    def read_trajectories(self, verified_only: bool = False) -> List[Dict[str, Any]]:
        """Reads recorded trajectory rows from JSONL, skipping blank or malformed lines."""
        rows: List[Dict[str, Any]] = []
        if not self.storage_path.exists():
            return rows
        with self._lock:
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        try:
                            row = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(row, dict):
                            continue
                        if verified_only and not row.get("verified"):
                            continue
                        rows.append(row)
            except Exception as exc:
                logger.warning("Failed reading trajectories: %s", exc)
        return rows

    def get_stats(self) -> Dict[str, Any]:
        """Returns counts of collected SFT, DPO, and verified trajectories."""
        total = 0
        verified = 0
        dpo = 0
        if not self.storage_path.exists():
            return {"total_records": 0, "verified_records": 0, "dpo_pairs": 0, "sft_records": 0}
        with self._lock:
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        total += 1
                        if row.get("verified"):
                            verified += 1
                        if row.get("format") == "dpo":
                            dpo += 1
            except Exception as exc:
                logger.warning("Failed reading trajectory stats: %s", exc)
        return {
            "total_records": total,
            "verified_records": verified,
            "dpo_pairs": dpo,
            "sft_records": total - dpo,
            "storage_path": str(self.storage_path),
        }


trajectory_collector = TrajectoryCollector()
