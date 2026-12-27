"""
Phase 31 Tests: UX Live Agent-Thought Timeline, Inline HITL Approval Card,
and Live Proactive Telemetry / Clean PerceptionRadar Handling.
"""

from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from axomai.proactive.goal_generator import GoalGenerator
from axomai.proactive.heartbeat_daemon import HeartbeatDaemon


REPO_ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML_PATH = REPO_ROOT / "src" / "axomai" / "api" / "templates" / "index.html"


class TestPhase31UxTimelineAndHitl(unittest.TestCase):
    """Verifies index.html contains collapsible timeline and inline HITL approval card."""

    def setUp(self) -> None:
        self.html = INDEX_HTML_PATH.read_text(encoding="utf-8")

    def test_collapsible_live_agent_thought_timeline_present(self) -> None:
        self.assertIn('id="${id}-timeline"', self.html)
        self.assertIn("<details id=\"${id}-timeline\"", self.html)
        self.assertIn("Live Agent-Thought Timeline", self.html)
        self.assertIn("function appendTimelineStep(", self.html)
        self.assertIn("stepsEl.appendChild(stepDiv)", self.html)
        # Ensure status, agent, and sentinel_audit all append to the timeline
        self.assertIn("appendTimelineStep(responseCardId, 'status'", self.html)
        self.assertIn("appendTimelineStep(responseCardId, 'agent'", self.html)
        self.assertIn("appendTimelineStep(responseCardId, 'sentinel_audit'", self.html)

    def test_inline_hitl_approval_card_and_execute_action_post(self) -> None:
        self.assertIn("function extractApprovalPayload(", self.html)
        self.assertIn("item.requires_approval && item.action_id && item.sql_hash", self.html)
        self.assertIn("function renderHitlApprovalCard(", self.html)
        self.assertIn("async function submitHitlAction(", self.html)
        self.assertIn("fetch('/api/execute-action'", self.html)
        self.assertIn("expected_sql_hash: sqlHash", self.html)
        self.assertIn("Approve & Execute", self.html)
        self.assertIn("Reject", self.html)


class TestPhase31ProactiveTelemetryAndGoals(unittest.TestCase):
    """Verifies HeartbeatDaemon live telemetry pulses and GoalGenerator clean radar behavior."""

    def test_heartbeat_daemon_generates_live_telemetry_from_world_and_prediction(self) -> None:
        hb = HeartbeatDaemon()
        self.assertEqual(hb.inner_monologue_stream, [])

        wm_mock = MagicMock()
        wm_mock.get_world_snapshot.side_effect = [
            {"total_entities_modeled": 14, "tracked_trajectories": ["cpu", "mem"], "last_updated": "t1"},
            {"total_entities_modeled": 19, "tracked_trajectories": ["cpu", "mem", "disk"], "last_updated": "t2"},
        ]
        pe_mock = MagicMock()
        pe_mock.get_empirical_performance.side_effect = [
            {"total_lifetime_predictions": 8, "evaluated_count": 6, "pending_count": 2, "empirical_accuracy_pct": 83.3, "average_brier_score": 0.1125},
            {"total_lifetime_predictions": 11, "evaluated_count": 9, "pending_count": 2, "empirical_accuracy_pct": 88.9, "average_brier_score": 0.0840},
        ]

        with (
            patch("axomai.cognition.cognitive_core.cognitive_core.deliberate_and_act", return_value={"strategic_goals": []}),
            patch("axomai.cognition.world_model.world_model", wm_mock),
            patch("axomai.learning.prediction_engine.prediction_engine", pe_mock),
        ):
            p1 = hb.trigger_pulse(custom_signals=[])
            p2 = hb.trigger_pulse(custom_signals=[])

        self.assertEqual(p1["status"], "COGNITIVE_PULSE_NOMINAL")
        self.assertEqual(p1["telemetry"]["world_model"]["total_entities_modeled"], 14)
        self.assertEqual(p1["telemetry"]["world_model"]["tracked_trajectories_count"], 2)
        self.assertEqual(p1["telemetry"]["prediction_engine"]["total_lifetime_predictions"], 8)
        self.assertIn("WorldModel=14 entities / 2 trajectories", p1["inner_monologue"])
        self.assertIn("PredictionEngine=8 total", p1["inner_monologue"])

        self.assertEqual(p2["telemetry"]["world_model"]["total_entities_modeled"], 19)
        self.assertEqual(p2["telemetry"]["prediction_engine"]["total_lifetime_predictions"], 11)
        self.assertIn("WorldModel=19 entities / 3 trajectories", p2["inner_monologue"])
        self.assertIn("acc=88.9%", p2["inner_monologue"])

    def test_heartbeat_daemon_handles_telemetry_errors_gracefully(self) -> None:
        hb = HeartbeatDaemon()
        with (
            patch("axomai.cognition.cognitive_core.cognitive_core.deliberate_and_act", return_value={"strategic_goals": []}),
            patch("axomai.cognition.world_model.world_model.get_world_snapshot", side_effect=RuntimeError("wm down")),
            patch("axomai.learning.prediction_engine.prediction_engine.get_empirical_performance", side_effect=RuntimeError("pe down")),
        ):
            with self.assertLogs("axomai.proactive.heartbeat_daemon", level="WARNING"):
                pulse = hb.trigger_pulse(custom_signals=[])
        self.assertEqual(pulse["status"], "COGNITIVE_PULSE_NOMINAL")
        self.assertEqual(pulse["telemetry"]["world_model"]["total_entities_modeled"], 0)
        self.assertEqual(pulse["telemetry"]["prediction_engine"]["total_lifetime_predictions"], 0)

    def test_goal_generator_returns_empty_when_radar_clean(self) -> None:
        fake_radar = MagicMock()
        fake_radar.scan_environment.return_value = []
        gen = GoalGenerator(radar=fake_radar)

        with patch("axomai.proactive.goal_generator.cognitive_goal_formation.deliberate_and_formulate_goals") as mock_delib:
            goals = gen.evaluate_signals_and_generate_goals()
            self.assertEqual(goals, [])
            mock_delib.assert_not_called()

            explicit_empty = gen.evaluate_signals_and_generate_goals(signals=[])
            self.assertEqual(explicit_empty, [])
            mock_delib.assert_not_called()

    def test_goal_generator_processes_real_signals(self) -> None:
        fake_radar = MagicMock()
        fake_radar.scan_environment.return_value = [
            {"domain": "system_infrastructure", "indicator": "CPU", "value": 92.0, "severity": "ELEVATED"}
        ]
        gen = GoalGenerator(radar=fake_radar)

        with patch(
            "axomai.proactive.goal_generator.cognitive_goal_formation.deliberate_and_formulate_goals",
            return_value=[{
                "goal_id": "goal_test_01",
                "title": "Throttle background workers",
                "priority_score": 0.85,
                "target_agent": "z5_chronos",
                "action_directive": "Reduce worker concurrency",
                "rationalization": "CPU saturation at 92%",
                "risk_tier": "LOW_RISK",
            }],
        ) as mock_delib:
            goals = gen.evaluate_signals_and_generate_goals()
            mock_delib.assert_called_once()
            self.assertEqual(len(goals), 1)
            self.assertEqual(goals[0]["priority"], "P0_CRITICAL")
            self.assertEqual(goals[0]["goal_id"], "goal_test_01")


if __name__ == "__main__":
    unittest.main()
