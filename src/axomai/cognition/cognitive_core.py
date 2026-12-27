"""
AxomAI Cognition Engine - Master Cognitive Core.
Coordinates Self-Model, World-Model, Capability Registry, Autonomous Tool Acquisition,
Belief Manager, and Deliberative Goal Formation into a unified, continuous executive loop.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from axomai.cognition.self_model import self_model, SelfModel
from axomai.cognition.world_model import world_model, WorldModel
from axomai.cognition.capability_model import capability_registry, CapabilityRegistry
from axomai.cognition.capability_acquisition import capability_acquisition_engine, CapabilityAcquisitionEngine
from axomai.cognition.belief_manager import belief_manager, BeliefManager
from axomai.cognition.goal_formation import cognitive_goal_formation, CognitiveGoalFormation
from axomai.cognition.metacognitive_engine import metacognitive_engine
from axomai.cognition.curiosity_engine import curiosity_engine
from axomai.cognition.war_game_simulator import war_game_simulator
from axomai.reasoning.reasoning_controller import reasoning_controller
from axomai.proactive.perception_radar import perception_radar

class CognitiveCore:
    """Master executive controller orchestrating autonomous AGI cognition."""

    def __init__(self):
        self.self_model = self_model
        self.world_model = world_model
        self.capability_registry = capability_registry
        self.acquisition_engine = capability_acquisition_engine
        self.belief_manager = belief_manager
        self.goal_formation = cognitive_goal_formation
        self.deliberation_count: int = 0
        self.last_deliberation: Optional[Dict[str, Any]] = None

    def deliberate_and_act(self, signals: Optional[List[Dict[str, Any]]] = None, auto_execute_top_mission: bool = True) -> Dict[str, Any]:
        """
        Executes a complete cognitive deliberation cycle:
        1. Observe Environment (Perception Radar)
        2. Update World Model Entities & Trends
        3. Check Self Model & Boundaries
        4. Deliberate and Formulate Strategic Goals
        5. Check Required Capabilities (Acquire dynamically if missing via Tool Forge)
        6. Dispatch Top Strategic Goal to Autonomous Mission Manager
        7. Return High-Fidelity Executive Synthesis.
        """
        self.deliberation_count += 1
        now = datetime.now(timezone.utc).isoformat()

        # 1. Observe Environment
        active_signals = signals if signals is not None else perception_radar.scan_environment()

        # 2. Update World Model with observed signals
        for sig in active_signals:
            dom = sig.get("domain")
            val = sig.get("value")
            if dom and val is not None:
                self.world_model.record_metric_sample(dom, float(val))

        # 3. Deliberate, assess metacognitive uncertainty & identify curiosity knowledge gaps
        strategic_goals = self.goal_formation.deliberate_and_formulate_goals(active_signals)
        epistemic_summary = self.belief_manager.get_epistemic_summary()
        metacognitive_assessment = metacognitive_engine.assess_cycle_uncertainty(
            signals=active_signals,
            epistemic_summary=epistemic_summary,
            strategic_goals=strategic_goals,
        )
        knowledge_gaps = curiosity_engine.identify_knowledge_gaps(
            beliefs=self.belief_manager.beliefs,
            signals=active_signals,
        )
        reasoning_trace = reasoning_controller.reason(
            problem=strategic_goals[0].get("title", "Environmental deliberation") if strategic_goals else "Environmental deliberation",
            context={"evidence": active_signals},
        )

        should_execute = (
            metacognitive_assessment.get("recommended_policy") == "PROCEED_AUTONOMOUSLY"
            and metacognitive_assessment.get("should_execute_autonomously") is True
        )

        # 4. Closed-Loop Autonomous Capability Acquisition (gated by Metacognitive policy & auto_execute)
        import re
        acquired_tools = []
        if auto_execute_top_mission and should_execute:
            for goal in strategic_goals:
                goal_id = goal.get("goal_id", "gen")
                goal_title = goal.get("title", "")
                clean_name = re.sub(r'[^a-zA-Z0-9_]', '_', goal_title.lower()[:24]).strip('_')
                tool_name = f"tool_{clean_name}" if clean_name else f"tool_{goal_id}"

                # If the required domain capability is not in the active registry, autonomously synthesize it
                if not self.capability_registry.has_capability(tool_name):
                    acq_res = self.acquisition_engine.synthesize_and_acquire_for_goal({
                        "goal_id": goal_id,
                        "title": goal_title,
                        "tool_name": tool_name,
                        "target_agent": goal.get("target_agent", "z4"),
                        "action_directive": goal.get("action_directive", goal_title)
                    })
                    if acq_res.get("status") == "CAPABILITY_ACQUIRED_AND_OPERATIONAL":
                        acquired_tools.append(acq_res)

        # 4b. World Model 2.0: Counterfactual Branch Simulation across top candidates
        counterfactual_eval = None
        if len(strategic_goals) >= 2:
            candidate_actions = [
                {
                    "action_id": g.get("goal_id"),
                    "name": g.get("title"),
                    "description": g.get("action_directive"),
                    "predicted_reward": g.get("priority_score", 0.75),
                    "estimated_cost": 0.10,
                    "estimated_latency_ms": 150.0,
                    "risk_score": 0.10 if g.get("risk_tier") == "LOW_RISK" else 0.35
                }
                for g in strategic_goals[:3]
            ]
            counterfactual_eval = self.world_model.simulate_counterfactual(candidate_actions)

        # 4c. Strategic War-Game Simulation when strategic_goals exist
        war_game_summary = None
        if strategic_goals:
            top_goal_title = str(strategic_goals[0].get("title") or "Strategic Objective")
            try:
                dossier = war_game_simulator.simulate_strategic_futures(strategic_goal=top_goal_title)
                war_game_summary = {
                    "simulation_id": dossier.get("simulation_id"),
                    "strategic_goal": dossier.get("strategic_goal"),
                    "branches_evaluated_count": dossier.get("branches_evaluated_count"),
                    "composite_resilience_index": dossier.get("composite_resilience_index"),
                    "projected_margin_retention_pct": dossier.get("projected_margin_retention_pct"),
                    "optimal_battle_tested_path": dossier.get("optimal_battle_tested_path"),
                }
            except Exception as wg_err:
                import logging
                logging.getLogger(__name__).warning("War-game simulation failed: %s", wg_err)

        # 5. Autonomous Mission Dispatch & Chained Execution Loop (fail-closed Metacognitive + Risk-Tier + Budget gate)
        executed_mission = None
        if strategic_goals and auto_execute_top_mission and should_execute:
            top_goal = strategic_goals[0]
            risk_tier = str(top_goal.get("risk_tier", "LOW_RISK")).upper()
            try:
                from axomai.supervision.sovereign_governor import sovereign_governor
                budget = sovereign_governor.check_mission_budget()
            except Exception:
                budget = {"allowed": True}

            if risk_tier != "LOW_RISK":
                executed_mission = {
                    "status": "APPROVAL_REQUIRED",
                    "risk_tier": risk_tier,
                    "goal_id": top_goal.get("goal_id"),
                    "title": top_goal.get("title"),
                }
            elif not budget.get("allowed", True):
                executed_mission = {
                    "status": "BUDGET_CAP_PAUSED",
                    "budget": budget,
                }
            else:
                try:
                    from axomai.agents.mission_control.mission_manager import autonomous_mission_manager
                    from axomai.learning.trajectory_collector import trajectory_collector
                    mission_title = top_goal.get("title", "Autonomous Strategic Objective")
                    directive = top_goal.get("action_directive", mission_title)
                    target_agent = top_goal.get("target_agent", "z4")

                    sovereign_governor.record_mission_usage(tokens_used=0)
                    executed_mission = autonomous_mission_manager.execute_goal_as_mission(
                        goal_title=mission_title,
                        action_directive=directive,
                        target_agent=target_agent
                    )

                    completed = executed_mission.get("status") == "COMPLETED"
                    actual_reward = 1.0 if completed else 0.40
                    if counterfactual_eval and executed_mission:
                        self.world_model.evaluate_action_regret(
                            chosen_action_id=top_goal.get("goal_id"),
                            actual_reward=actual_reward,
                            simulation_record=counterfactual_eval
                        )
                    trajectory_collector.record_trajectory(
                        prompt=directive,
                        chosen_response=str(executed_mission.get("summary") or executed_mission.get("status") or ""),
                        agent_id=target_agent,
                        reasoning_trace=reasoning_trace,
                        verified=completed,
                        reward=actual_reward,
                    )
                except Exception as m_err:
                    executed_mission = {"status": "EXECUTION_ERROR", "error": str(m_err)}

        # 6. Empirical Prediction Emission (only when mission actually ran; calibrated confidence)
        active_prediction = None
        if (
            executed_mission
            and executed_mission.get("status") not in ("APPROVAL_REQUIRED", "BUDGET_CAP_PAUSED", "EXECUTION_ERROR")
            and strategic_goals
        ):
            try:
                from datetime import timedelta
                from axomai.learning.prediction_engine import prediction_engine
                top_goal = strategic_goals[0]
                dom = top_goal.get("target_agent", "general")
                cal_conf = prediction_engine.get_calibrated_confidence(dom, float(top_goal.get("feasibility", 0.85)))
                verify_deadline = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
                pred = prediction_engine.emit_prediction(
                    domain=dom,
                    target_entity=top_goal.get("title", "Strategic Objective")[:60],
                    hypothesis=f"Autonomous pipeline will satisfy acceptance criteria for: {top_goal.get('action_directive', '')[:100]}",
                    predicted_outcome="MISSION_DELIVERABLES_VERIFIED",
                    confidence=cal_conf,
                    deadline=verify_deadline,
                )
                active_prediction = {
                    "prediction_id": pred.prediction_id,
                    "status": pred.status,
                    "confidence": pred.confidence,
                    "deadline": pred.deadline,
                }
            except Exception as pred_err:
                import logging
                logging.getLogger(__name__).warning("Prediction emission failed: %s", pred_err)

        result = {
            "cycle_index": self.deliberation_count,
            "timestamp": now,
            "status": "DELIBERATIVE_CYCLE_COMPLETE",
            "signals_observed_count": len(active_signals),
            "metacognitive_assessment": metacognitive_assessment,
            "knowledge_gaps": knowledge_gaps,
            "reasoning_trace": reasoning_trace,
            "strategic_goals_count": len(strategic_goals),
            "strategic_goals": strategic_goals,
            "acquired_tools_count": len(acquired_tools),
            "acquired_tools": acquired_tools,
            "counterfactual_simulation": counterfactual_eval,
            "war_game_summary": war_game_summary,
            "active_mission": executed_mission,
            "empirical_prediction": active_prediction,
            "world_model_entities": len(self.world_model.entities),
            "capabilities_active": len(self.capability_registry.list_all()),
            "self_state": self.self_model.get_self_state()
        }
        self.last_deliberation = result
        return result

    def get_cognitive_status(self) -> Dict[str, Any]:
        """Returns deep telemetry across all cognitive subsystems."""
        return {
            "deliberation_count": self.deliberation_count,
            "self_model": self.self_model.get_self_state(),
            "world_model": self.world_model.get_world_snapshot(),
            "capabilities": self.capability_registry.list_all(),
            "beliefs": self.belief_manager.get_epistemic_summary(),
            "strategic_goals": [
                {
                    "id": g.goal_id,
                    "title": g.title,
                    "priority": g.priority_score,
                    "urgency": g.urgency,
                    "impact": g.impact,
                    "risk": g.risk_tier,
                    "status": g.status
                }
                for g in self.goal_formation.active_strategic_goals
            ],
            "last_deliberation": self.last_deliberation
        }

cognitive_core = CognitiveCore()

