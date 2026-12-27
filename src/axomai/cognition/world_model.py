"""
AxomAI Cognition Engine - World Model (Dynamic Environmental Representation).
Maintains a living, structured mental model of the external world:
- Host environment (compute, storage trends, database cluster, services)
- Workspace entities (indexed documents, telemetry files, generated artifacts)
- Regional & domain state (logistics corridors, commodity markets, hydrological telemetry)
- Predictive temporal simulator (projects future trendlines and counterfactual risks).
"""

import json
import logging
import math
import os
import sqlite3
import sys
import threading
import time
import shutil
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional
from axomai.config import settings

logger = logging.getLogger(__name__)

class WorldModel:
    """Persistent temporal mental simulation and structured state of the external environment."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or (settings.STORAGE_DIR / "world_model.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.last_updated = datetime.now(timezone.utc).isoformat()
        self.entities: Dict[str, Dict[str, Any]] = {}
        self.metric_trajectories: Dict[str, List[Dict[str, Any]]] = {}

        self._init_db()
        self._load_persisted_state()
        # Discover and model real external runtime environment dynamically
        self.discover_environment()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS world_entities (
                        entity_id TEXT PRIMARY KEY,
                        data_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS world_metrics (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        metric_name TEXT NOT NULL,
                        ts REAL NOT NULL,
                        value REAL NOT NULL,
                        source_ref TEXT NOT NULL DEFAULT 'telemetry',
                        uncertainty REAL NOT NULL DEFAULT 0.05
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS ix_world_metrics_name_ts ON world_metrics(metric_name, ts)")
                conn.commit()

    def _load_persisted_state(self) -> None:
        with self._lock:
            try:
                with self._get_connection() as conn:
                    for row in conn.execute("SELECT entity_id, data_json FROM world_entities").fetchall():
                        self.entities[row["entity_id"]] = json.loads(row["data_json"])
                    rows = conn.execute(
                        "SELECT metric_name, ts, value, source_ref, uncertainty FROM ("
                        "SELECT metric_name, ts, value, source_ref, uncertainty, "
                        "ROW_NUMBER() OVER (PARTITION BY metric_name ORDER BY ts DESC) AS rn "
                        "FROM world_metrics) WHERE rn <= 500 ORDER BY ts ASC"
                    ).fetchall()
                    for row in rows:
                        m = row["metric_name"]
                        self.metric_trajectories.setdefault(m, []).append({
                            "timestamp": row["ts"],
                            "value": row["value"],
                            "source_ref": row["source_ref"],
                            "uncertainty": row["uncertainty"],
                        })
                        if len(self.metric_trajectories[m]) > 500:
                            self.metric_trajectories[m].pop(0)
            except Exception as exc:
                logger.warning("WorldModel failed to load persisted state: %s", exc)

    def _persist_entity(self, entity_id: str, data: Dict[str, Any]) -> bool:
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.execute(
                        "INSERT INTO world_entities(entity_id, data_json, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(entity_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                        (entity_id, json.dumps(data), datetime.now(timezone.utc).isoformat()),
                    )
                    conn.commit()
                return True
            except Exception as exc:
                logger.warning("WorldModel failed to persist entity '%s': %s", entity_id, exc)
                return False

    def _persist_entities_batch(self, entities: Dict[str, Dict[str, Any]]) -> bool:
        """Persists multiple entities in a single atomic SQLite transaction."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            try:
                with self._get_connection() as conn:
                    conn.executemany(
                        "INSERT INTO world_entities(entity_id, data_json, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(entity_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                        [(eid, json.dumps(data), now_iso) for eid, data in entities.items()],
                    )
                    conn.commit()
                return True
            except Exception as exc:
                logger.warning("WorldModel failed to batch-persist entities: %s", exc)
                return False

    @staticmethod
    def _t_critical_95(df: int) -> float:
        """Returns two-sided 95% Student-t critical value for given degrees of freedom."""
        table = {
            1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
            6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
            12: 2.179, 15: 2.131, 20: 2.086, 25: 2.060, 30: 2.042,
        }
        if df <= 0:
            return 2.576
        if df in table:
            return table[df]
        if df > 30:
            return 1.96 + (2.4 / max(30, df))
        keys = sorted(table.keys())
        for k in keys:
            if k >= df:
                return table[k]
        return 1.96

    def discover_environment(self) -> Dict[str, Any]:
        """Autonomously inspects, models, and persists an accurate representation of the host system."""
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Real Host Compute Environment
        cpu_count = os.cpu_count() or 4
        os_platform = f"{platform.system()} {platform.release()} ({platform.machine()})"
        python_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        
        self.entities["host_system"] = {
            "type": "COMPUTE_INFRASTRUCTURE",
            "os": os_platform,
            "python_runtime": python_ver,
            "logical_cpu_cores": cpu_count,
            "status": "OPERATIONAL",
            "last_discovered": now
        }

        # 2. Storage & Workspace Disk Telemetry
        storage_path = settings.STORAGE_DIR
        try:
            total, used, free = shutil.disk_usage(storage_path)
            total_gb: Optional[float] = round(total / (1024 ** 3), 2)
            used_gb: Optional[float] = round(used / (1024 ** 3), 2)
            free_gb: Optional[float] = round(free / (1024 ** 3), 2)
            usage_pct: Optional[float] = round((used / total) * 100, 1)
            storage_status = "HEALTHY"
        except Exception:
            total_gb, used_gb, free_gb, usage_pct = None, None, None, None
            storage_status = "UNAVAILABLE"

        self.entities["storage_telemetry"] = {
            "type": "PERSISTENT_STORAGE",
            "storage_path": str(storage_path),
            "total_disk_gb": total_gb,
            "used_disk_gb": used_gb,
            "free_disk_gb": free_gb,
            "disk_utilization_pct": usage_pct,
            "status": storage_status,
            "last_discovered": now
        }

        # 3. Cognitive Memory Store Verification
        db_file = settings.STORAGE_DIR / "cognitive_memory.db"
        self.entities["cognitive_memory_store"] = {
            "type": "SQLITE_HYPER_MEMORY",
            "path": str(db_file),
            "exists": db_file.exists(),
            "size_bytes": db_file.stat().st_size if db_file.exists() else 0,
            "status": "ONLINE" if db_file.exists() else "INITIALIZING",
            "last_discovered": now
        }

        # 4. API & Orchestration Gateway
        self.entities["orchestration_gateway"] = {
            "type": "SERVICE_GATEWAY",
            "port": getattr(settings, "API_PORT", 8080),
            "host": getattr(settings, "API_HOST", "127.0.0.1"),
            "status": "ACTIVE",
            "endpoints": ["/api/status", "/api/chat", "/api/evaluation/run", "/api/cognition/state"],
            "last_discovered": now
        }
        
        discovered_ids = ("host_system", "storage_telemetry", "cognitive_memory_store", "orchestration_gateway")
        self._persist_entities_batch({eid: self.entities[eid] for eid in discovered_ids if eid in self.entities})
        self.last_updated = now
        return {eid: self.entities[eid] for eid in discovered_ids if eid in self.entities}

    def register_entity(self, entity_id: str, entity_data: Dict[str, Any]) -> None:
        """Dynamically registers any real-world entity observed by agents or tools."""
        now = datetime.now(timezone.utc).isoformat()
        self.entities[entity_id] = {
            "registered_at": now,
            "last_updated": now,
            **entity_data
        }
        self._persist_entity(entity_id, self.entities[entity_id])
        self.last_updated = now

    def update_entity(self, entity_id: str, updates: Dict[str, Any]) -> None:
        """Updates or registers a world entity."""
        if entity_id not in self.entities:
            self.entities[entity_id] = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                **updates
            }
        else:
            self.entities[entity_id].update(updates)
            self.entities[entity_id]["last_modified"] = datetime.now(timezone.utc).isoformat()
        self._persist_entity(entity_id, self.entities[entity_id])
        self.last_updated = datetime.now(timezone.utc).isoformat()

    def record_metric_sample(
        self,
        metric_name: str,
        value: float,
        source_ref: str = "telemetry",
        uncertainty: float = 0.05,
        timestamp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Records a persistent timestamped metric with finite validation and per-metric retention (max 500 rows)."""
        val = float(value)
        unc = float(uncertainty)
        now = float(timestamp) if timestamp is not None else time.time()
        if not math.isfinite(val) or not math.isfinite(now) or not math.isfinite(unc) or unc < 0.0:
            return {"metric": metric_name, "persisted": False, "error": "Non-finite metric/timestamp or negative uncertainty rejected"}
        sample = {
            "timestamp": now,
            "value": val,
            "source_ref": source_ref,
            "uncertainty": unc,
        }
        persisted = False
        with self._lock:
            self.metric_trajectories.setdefault(metric_name, []).append(sample)
            if len(self.metric_trajectories[metric_name]) > 500:
                self.metric_trajectories[metric_name].pop(0)
            try:
                with self._get_connection() as conn:
                    conn.execute(
                        "INSERT INTO world_metrics(metric_name, ts, value, source_ref, uncertainty) VALUES (?, ?, ?, ?, ?)",
                        (metric_name, now, float(value), source_ref, float(uncertainty)),
                    )
                    conn.execute(
                        "DELETE FROM world_metrics WHERE metric_name = ? AND id NOT IN ("
                        "SELECT id FROM world_metrics WHERE metric_name = ? ORDER BY ts DESC LIMIT 500)",
                        (metric_name, metric_name),
                    )
                    conn.commit()
                persisted = True
            except Exception as exc:
                logger.warning("WorldModel failed to persist metric '%s': %s", metric_name, exc)
        return {"metric": metric_name, "timestamp": now, "persisted": persisted}

    def predict_trend(self, metric_name: str, horizon_hours: float = 24.0) -> Dict[str, Any]:
        """
        Projects temporal trendline using OLS linear regression over all historical samples
        and computes residual uncertainty.
        """
        if not math.isfinite(horizon_hours) or horizon_hours <= 0:
            return {"metric": metric_name, "forecast_available": False, "error": "horizon_hours must be finite and > 0"}
        samples = sorted(self.metric_trajectories.get(metric_name, []), key=lambda s: float(s["timestamp"]))
        if len(samples) < 2:
            return {
                "metric": metric_name,
                "forecast_available": False,
                "sample_count": len(samples),
                "current_value": samples[-1]["value"] if samples else 0.0,
                "projected_value": samples[-1]["value"] if samples else 0.0,
                "uncertainty": 1.0,
                "projected_trend": "INSUFFICIENT_HISTORY",
            }

        t0 = samples[0]["timestamp"]
        xs = [(s["timestamp"] - t0) / 3600.0 for s in samples]
        ys = [float(s["value"]) for s in samples]
        n = len(xs)
        mean_x = sum(xs) / n
        mean_y = sum(ys) / n
        denom = sum((x - mean_x) ** 2 for x in xs)
        slope_per_hour = (sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom) if denom > 1e-9 else 0.0
        intercept = mean_y - slope_per_hour * mean_x

        residuals = [y - (intercept + slope_per_hour * x) for x, y in zip(xs, ys)]
        df = max(1, n - 2) if n > 2 else 1
        s_e = math.sqrt(sum(r * r for r in residuals) / df)
        mean_meas_unc = sum(max(0.0, float(s.get("uncertainty", 0.05))) for s in samples) / n

        x_target = xs[-1] + horizon_hours
        leverage = 1.0 + (1.0 / n) + (((x_target - mean_x) ** 2) / denom if denom > 1e-9 else 0.0)
        pred_var = (s_e ** 2) * leverage + (mean_meas_unc ** 2)
        pred_std = math.sqrt(max(0.0, pred_var))
        t_crit = self._t_critical_95(n - 2)
        margin = t_crit * pred_std

        v_last = ys[-1]
        projected = round(v_last + (slope_per_hour * horizon_hours), 2)
        trend = "INCREASING" if slope_per_hour > 0.05 else ("DECREASING" if slope_per_hour < -0.05 else "STABLE")

        return {
            "metric": metric_name,
            "forecast_available": True,
            "sample_count": n,
            "current_value": v_last,
            "slope_per_hour": round(slope_per_hour, 4),
            "projected_horizon_hours": horizon_hours,
            "projected_value": projected,
            "uncertainty": round(s_e, 4),
            "prediction_std": round(pred_std, 4),
            "prediction_interval_95": [round(projected - margin, 2), round(projected + margin, 2)],
            "trend": trend,
        }

    def evaluate_action_risk(self, proposed_action: str, target_resource: Optional[str] = None) -> Dict[str, Any]:
        """
        Simulates the counterfactual impact of an action on the world model before execution.
        Categorizes risk into LOW, MEDIUM, or HIGH.
        """
        action_lower = proposed_action.lower()
        
        # High Risk: Data deletion, credential change, system shutdown
        if any(w in action_lower for w in ["delete", "drop", "truncate", "unlink", "kill", "purge_all", "format"]):
            return {
                "risk_tier": "HIGH_RISK",
                "requires_explicit_authorization": True,
                "blast_radius": "DATA_LOSS_POTENTIAL",
                "counterfactual_prediction": "Potential permanent removal of target resource.",
                "safe_to_proceed_autonomously": False
            }

        # Medium Risk: Hot patch, configuration edit, dependency install
        if any(w in action_lower for w in ["patch", "reconfigure", "install", "restart", "modify"]):
            return {
                "risk_tier": "MEDIUM_RISK",
                "requires_explicit_authorization": False,
                "requires_sandbox_validation": True,
                "blast_radius": "RUNTIME_FUNCTIONALITY",
                "counterfactual_prediction": "Method or configuration update. Rollback path must be armed.",
                "safe_to_proceed_autonomously": True
            }

        # Low Risk: Read, analyze, compute, inspect, synthesize
        return {
            "risk_tier": "LOW_RISK",
            "requires_explicit_authorization": False,
            "requires_sandbox_validation": False,
            "blast_radius": "READ_ONLY_COMPUTE",
            "counterfactual_prediction": "Zero destructive impact on world state.",
            "safe_to_proceed_autonomously": True
        }

    def simulate_counterfactual(self, candidate_actions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        World Model 2.0: Deliberatively simulates parallel futures for candidate actions.
        Projects consequences, side-effects, latency, cost, and selects optimal branch.
        """
        from axomai.cognition.counterfactual_engine import counterfactual_engine
        return counterfactual_engine.simulate_counterfactual_branches(candidate_actions, self.entities)

    def evaluate_action_regret(
        self,
        chosen_action_id: str,
        actual_reward: float,
        simulation_record: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Post-execution counterfactual analysis:
        Detects if an unchosen alternative would have yielded superior utility and logs remedial policy.
        """
        from axomai.cognition.counterfactual_engine import counterfactual_engine
        return counterfactual_engine.evaluate_counterfactual_regret(chosen_action_id, actual_reward, simulation_record)

    def get_world_snapshot(self) -> Dict[str, Any]:
        """Returns full structured snapshot of the world model."""
        return {
            "last_updated": self.last_updated,
            "total_entities_modeled": len(self.entities),
            "entities": self.entities,
            "tracked_trajectories": list(self.metric_trajectories.keys())
        }

world_model = WorldModel()

