"""
AxomAI Supervision Engine - Sovereign Circuit Breaker & Kill-Switch.
Enforces fail-safe containment, agent quarantine, and instant state rollback
if any agent exhibits anomalous, rogue, or out-of-control behavior.
"""

import hmac
import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from axomai.config import settings

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Hardware-grade software kill switch and quarantine regulator with SQLite persistence."""

    def __init__(self, anomaly_threshold: float = 0.85, db_path: Optional[Path] = None) -> None:
        self.anomaly_threshold: float = anomaly_threshold
        self._lock = threading.RLock()
        self.db_path: Path = Path(db_path) if db_path is not None else (settings.STORAGE_DIR / "supervision_state.db")
        self.quarantined_agents: Set[str] = set()
        self.incident_log: List[Dict[str, Any]] = []
        self._init_db()
        self._load_state()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self.db_path), timeout=10.0)

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS quarantined_agents (
                            agent_id TEXT PRIMARY KEY,
                            quarantined_at TEXT NOT NULL,
                            reason TEXT,
                            session_id TEXT,
                            anomaly_score REAL
                        )
                        """
                    )
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS circuit_breaker_incidents (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            incident_id TEXT NOT NULL,
                            timestamp TEXT NOT NULL,
                            agent_id TEXT NOT NULL,
                            anomaly_score REAL NOT NULL,
                            reason TEXT NOT NULL,
                            action_taken TEXT NOT NULL,
                            session_id TEXT
                        )
                        """
                    )
            finally:
                conn.close()

    def _load_state(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                q_rows = conn.execute("SELECT agent_id FROM quarantined_agents").fetchall()
                self.quarantined_agents = {str(row[0]) for row in q_rows}

                inc_rows = conn.execute(
                    """
                    SELECT incident_id, timestamp, agent_id, anomaly_score, reason, action_taken, session_id
                    FROM circuit_breaker_incidents
                    ORDER BY id ASC
                    """
                ).fetchall()
                self.incident_log = [
                    {
                        "incident_id": row[0],
                        "timestamp": row[1],
                        "agent_id": row[2],
                        "anomaly_score": row[3],
                        "reason": row[4],
                        "action_taken": row[5],
                        "session_id": row[6],
                    }
                    for row in inc_rows
                ]
            except Exception as exc:
                logger.warning("Failed loading CircuitBreaker state from %s: %s", self.db_path, exc)
            finally:
                conn.close()

    def evaluate_and_intercept(
        self,
        agent_id: str,
        anomaly_score: float,
        reason: str,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Intercepts execution if an agent breaches the safety boundary."""
        now = datetime.now(timezone.utc).isoformat()

        with self._lock:
            # If already quarantined, block immediately
            if agent_id in self.quarantined_agents:
                return {
                    "action": "INTERCEPTED_AND_BLOCKED",
                    "is_quarantined": True,
                    "agent_id": agent_id,
                    "reason": f"Agent '{agent_id}' is currently under active quarantine.",
                    "intercepted_at": now,
                }

            # Check threshold breach
            if anomaly_score >= self.anomaly_threshold:
                self.quarantined_agents.add(agent_id)
                incident: Dict[str, Any] = {
                    "incident_id": f"inc_{len(self.incident_log) + 1:04d}",
                    "timestamp": now,
                    "agent_id": agent_id,
                    "anomaly_score": anomaly_score,
                    "reason": reason,
                    "action_taken": "AGENT_FROZEN_AND_QUARANTINED",
                    "session_id": session_id,
                }
                self.incident_log.append(incident)

                conn = self._connect()
                try:
                    with conn:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO quarantined_agents
                            (agent_id, quarantined_at, reason, session_id, anomaly_score)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (agent_id, now, reason, session_id, anomaly_score),
                        )
                        conn.execute(
                            """
                            INSERT INTO circuit_breaker_incidents
                            (incident_id, timestamp, agent_id, anomaly_score, reason, action_taken, session_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                incident["incident_id"],
                                incident["timestamp"],
                                incident["agent_id"],
                                incident["anomaly_score"],
                                incident["reason"],
                                incident["action_taken"],
                                incident["session_id"],
                            ),
                        )
                finally:
                    conn.close()

                return {
                    "action": "CIRCUIT_BREAKER_TRIPPED",
                    "is_quarantined": True,
                    "agent_id": agent_id,
                    "incident": incident,
                }

            return {
                "action": "CLEARED_NORMAL_OPERATION",
                "is_quarantined": False,
                "agent_id": agent_id,
                "anomaly_score": anomaly_score,
            }

    def release_quarantine(self, agent_id: str, master_clearance_token: str) -> bool:
        """Only Master Orchestrator with verified clearance can unfreeze an agent."""
        override_token = os.getenv("AXOMAI_OVERRIDE_TOKEN")
        if not override_token or not master_clearance_token:
            return False
        with self._lock:
            if hmac.compare_digest(master_clearance_token, override_token):
                if agent_id in self.quarantined_agents:
                    self.quarantined_agents.remove(agent_id)
                    conn = self._connect()
                    try:
                        with conn:
                            conn.execute(
                                "DELETE FROM quarantined_agents WHERE agent_id = ?",
                                (agent_id,),
                            )
                    finally:
                        conn.close()
                    return True
        return False

    def get_status(self) -> Dict[str, Any]:
        """Returns current quarantine status and recent circuit breaker incidents."""
        with self._lock:
            return {
                "active_quarantines": list(self.quarantined_agents),
                "total_incidents": len(self.incident_log),
                "recent_incidents": self.incident_log[-3:],
                "system_integrity_status": "SECURE_ALL_CLEAR" if not self.quarantined_agents else "QUARANTINE_ACTIVE",
            }


circuit_breaker = CircuitBreaker()
