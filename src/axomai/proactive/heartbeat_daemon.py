"""
AxomAI Proactive Engine - Autonomous Heartbeat Daemon (Cognitive Pulse).
Runs as a true non-blocking autonomous background daemon thread that periodically
pulses the AGI brain without human intervention, scanning real-world environmental
shifts via PerceptionRadar, generating proactive goals, and streaming inner thoughts.
"""

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from axomai.proactive.goal_generator import goal_generator, GoalGenerator

logger = logging.getLogger(__name__)


class HeartbeatDaemon:
    """True non-blocking autonomous cognitive heartbeat daemon."""

    def __init__(self, goal_gen: Optional[GoalGenerator] = None):
        self.goal_gen = goal_gen or goal_generator
        self._lock = threading.Lock()
        self.pulse_count: int = 0
        self.tick_interval: float = 60.0
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.pulse_history: List[Dict[str, Any]] = []
        self.inner_monologue_stream: List[str] = []

    def start_daemon(self, tick_interval_seconds: float = 60.0) -> bool:
        """
        Starts the autonomous heartbeat loop in a background daemon thread.
        """
        if self._thread is not None and self._thread.is_alive():
            return True

        self.tick_interval = tick_interval_seconds
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._daemon_loop,
            name="AxomAI-HeartbeatDaemon",
            daemon=True
        )
        self._thread.start()
        return True

    def stop_daemon(self, timeout: float = 5.0) -> bool:
        """
        Signals the background daemon thread to terminate gracefully.
        """
        if self._thread is None or not self._thread.is_alive():
            return True

        self._stop_event.set()
        self._thread.join(timeout=timeout)
        return not self._thread.is_alive()

    def is_running(self) -> bool:
        """Checks if the background heartbeat daemon is actively running."""
        return self._thread is not None and self._thread.is_alive()

    def _daemon_loop(self) -> None:
        """Continuous background execution loop."""
        while not self._stop_event.is_set():
            # Wait for interval or until stopped
            if self._stop_event.wait(self.tick_interval):
                break
            try:
                self.trigger_pulse()
            except Exception as e:
                logger.warning("Heartbeat daemon pulse failed: %s", e)
                with self._lock:
                    self.inner_monologue_stream.append(f"Heartbeat recovery warning: {str(e)}")

    def _collect_live_telemetry(self) -> Dict[str, Any]:
        """Collects live telemetry metrics from WorldModel and PredictionEngine."""
        world_telemetry: Dict[str, Any] = {
            "total_entities_modeled": 0,
            "tracked_trajectories_count": 0,
            "tracked_trajectories": [],
        }
        try:
            from axomai.cognition.world_model import world_model
            snapshot = world_model.get_world_snapshot() or {}
            trajectories = snapshot.get("tracked_trajectories") or []
            world_telemetry = {
                "total_entities_modeled": int(snapshot.get("total_entities_modeled", 0)),
                "tracked_trajectories_count": len(trajectories),
                "tracked_trajectories": list(trajectories),
                "last_updated": snapshot.get("last_updated"),
            }
        except Exception as exc:
            logger.warning("Failed collecting WorldModel telemetry during heartbeat pulse: %s", exc)

        prediction_telemetry: Dict[str, Any] = {
            "total_lifetime_predictions": 0,
            "evaluated_count": 0,
            "pending_count": 0,
            "empirical_accuracy_pct": 0.0,
            "average_brier_score": 0.0,
        }
        try:
            from axomai.learning.prediction_engine import prediction_engine
            perf = prediction_engine.get_empirical_performance() or {}
            prediction_telemetry = {
                "total_lifetime_predictions": int(perf.get("total_lifetime_predictions", 0)),
                "evaluated_count": int(perf.get("evaluated_count", 0)),
                "pending_count": int(perf.get("pending_count", 0)),
                "empirical_accuracy_pct": float(perf.get("empirical_accuracy_pct", 0.0)),
                "average_brier_score": float(perf.get("average_brier_score", 0.0)),
            }
        except Exception as exc:
            logger.warning("Failed collecting PredictionEngine telemetry during heartbeat pulse: %s", exc)

        return {
            "world_model": world_telemetry,
            "prediction_engine": prediction_telemetry,
        }

    def trigger_pulse(self, custom_signals: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """
        Executes a single autonomous cognitive heartbeat cycle across Cognitive Core.
        """
        with self._lock:
            self.pulse_count += 1
            current_pulse = self.pulse_count
        now = datetime.now(timezone.utc).isoformat()

        # 1. Deliberate across Cognitive Core (Self-Model + World-Model + Strategic Goal Formation)
        deliberation = {}
        proactive_goals = []
        try:
            from axomai.cognition.cognitive_core import cognitive_core
            deliberation = cognitive_core.deliberate_and_act(custom_signals)
            proactive_goals = deliberation.get("strategic_goals", [])
        except Exception as exc:
            logger.warning("Cognitive core deliberation failed during pulse; falling back to goal_generator: %s", exc)
            proactive_goals = self.goal_gen.evaluate_signals_and_generate_goals(custom_signals)

        # 1b. Periodic Subconscious Sleep Memory Consolidation (Tier 5)
        consolidation_stat = None
        if current_pulse % 3 == 0:
            try:
                from axomai.memory.subconscious_consolidation import subconscious_consolidation
                consolidation_stat = subconscious_consolidation.run_consolidation_cycle(idle_mode=True)
            except Exception as exc:
                logger.warning("Subconscious consolidation failed during heartbeat pulse: %s", exc)

        # 2. Generate live telemetry pulse from WorldModel and PredictionEngine
        live_telemetry = self._collect_live_telemetry()
        wm_stats = live_telemetry["world_model"]
        pe_stats = live_telemetry["prediction_engine"]
        chosen_thought = (
            f"Pulse #{current_pulse}: WorldModel={wm_stats['total_entities_modeled']} entities / "
            f"{wm_stats['tracked_trajectories_count']} trajectories | "
            f"PredictionEngine={pe_stats['total_lifetime_predictions']} total "
            f"({pe_stats['pending_count']} pending, acc={pe_stats['empirical_accuracy_pct']:.1f}%, "
            f"brier={pe_stats['average_brier_score']:.4f}) | "
            f"Goals={len(proactive_goals)}"
        )

        pulse_record = {
            "pulse_index": current_pulse,
            "timestamp": now,
            "status": "COGNITIVE_PULSE_NOMINAL",
            "goals_generated_count": len(proactive_goals),
            "goals": proactive_goals,
            "deliberation": deliberation,
            "telemetry": live_telemetry,
            "consolidation": consolidation_stat,
            "inner_monologue": chosen_thought,
            "system_health": "100%_OPERATIONAL",
            "daemon_active": self.is_running()
        }
        with self._lock:
            self.inner_monologue_stream.append(chosen_thought)
            if len(self.inner_monologue_stream) > 20:
                self.inner_monologue_stream.pop(0)
            self.pulse_history.append(pulse_record)
            if len(self.pulse_history) > 25:
                self.pulse_history.pop(0)

        return pulse_record

    def get_heartbeat_telemetry(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "pulse_count": self.pulse_count,
                "is_active": True,
                "daemon_running": self.is_running(),
                "tick_interval_seconds": self.tick_interval,
                "recent_pulses": self.pulse_history[-3:],
                "inner_monologue_stream": self.inner_monologue_stream[-5:],
                "status": "HEARTBEAT_ACTIVE_BACKGROUND" if self.is_running() else "HEARTBEAT_STANDBY"
            }

heartbeat_daemon = HeartbeatDaemon()
