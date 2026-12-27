"""Tests for Phase 11 architecture upgrades (ComputerOperator, scoped CapabilityGuard, streaming failover, Bayesian/Metacognitive/Curiosity, Monte Carlo, MemoryConsolidator)."""

import ast
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from axomai.agents.z4_nexus.tools.computer_operator import ComputerOperator
from axomai.cognition.belief_manager import Belief
from axomai.cognition.cognitive_core import CognitiveCore
from axomai.cognition.counterfactual_engine import CounterfactualEngine
from axomai.cognition.curiosity_engine import CuriosityEngine
from axomai.cognition.metacognitive_engine import MetacognitiveEngine
from axomai.core.llm import LLMBrain
from axomai.memory.memory_consolidator import MemoryConsolidator
from axomai.supervision.capability_guard import Capability, CapabilityGuard


class TestAxomAIPhase11Architecture(unittest.TestCase):
    """Verify P0 ComputerOperator/CapabilityGuard/LLM streaming and Phase 2-3 cognitive upgrades."""

    def test_computer_operator_blocks_arbitrary_shell_and_allows_git_status(self) -> None:
        op = ComputerOperator()
        blocked = op.run_workspace_command("powershell -Command whoami; dir")
        self.assertFalse(blocked["success"])
        self.assertEqual(blocked["exit_code"], 403)

        bad_exe = op.run_workspace_command("rm -rf /")
        self.assertFalse(bad_exe["success"])
        self.assertEqual(bad_exe["exit_code"], 403)

        ok = op.run_workspace_command("python --version")
        self.assertTrue(ok["success"])
        self.assertIn("Python", ok["stdout"])

    def test_capability_guard_enforces_resource_scope(self) -> None:
        guard = CapabilityGuard()
        tok = guard.issue_token(
            agent_id="z1_alpha",
            capabilities=[Capability.READ, Capability.WRITE],
            allowed_resources=["documents/assam"],
        )
        self.assertTrue(guard.verify_capability(tok, Capability.READ, resource_target="documents/assam/tea.pdf", caller_agent_id="z1_alpha"))
        self.assertFalse(guard.verify_capability(tok, Capability.READ, resource_target="vault/secrets.enc", caller_agent_id="z1_alpha"))

    def test_llm_stream_failover_from_openai_to_gemini(self) -> None:
        brain = LLMBrain(model_name="gpt-4o")
        brain.openai_client = MagicMock()
        brain.gemini_client = MagicMock()

        def _fake_stream(model, *_args, **_kwargs):
            if model == "gpt-4o":
                raise RuntimeError("OpenAI stream timeout")
            yield "Gemini "
            yield "stream ok"

        with patch.object(brain, "_stream_provider", side_effect=_fake_stream):
            chunks = list(brain.stream_generate("sys", "user"))
            self.assertEqual("".join(chunks), "Gemini stream ok")
            self.assertEqual(brain.usage_stats["failovers"], 1)

    def test_bayesian_belief_never_promotes_llm_synthesis_to_fact(self) -> None:
        b = Belief("b1", "tea", "Tea price rises", epistemic_type="HYPOTHESIS", confidence=0.90)
        b.update_with_evidence(confirming=True, evidence_weight=0.9, evidence_type="LLM_SYNTHESIS")
        self.assertNotEqual(b.epistemic_type, "FACT")

        b.update_with_evidence(confirming=True, evidence_weight=0.9, evidence_type="EMPIRICAL_EXPERIMENT")
        self.assertEqual(b.epistemic_type, "FACT")

    def test_metacognitive_curiosity_monte_carlo_and_consolidator(self) -> None:
        meta = MetacognitiveEngine().assess_cycle_uncertainty(
            signals=[{"domain": "energy", "value": 100.0}],
            epistemic_summary={"total_beliefs": 4, "disputed_count": 1},
            strategic_goals=[{"feasibility": 0.8}],
        )
        self.assertEqual(meta["recommended_policy"], "GATHER_MORE_EVIDENCE")

        gaps = CuriosityEngine().identify_knowledge_gaps(
            {"b_gap": Belief("b_gap", "fx", "INR volatility", epistemic_type="DISPUTED", confidence=0.35)},
            [],
        )
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["priority"], "HIGH")

        mc = CounterfactualEngine().simulate_counterfactual_branches([
            {"action_id": "a1", "name": "Verify & Sandbox", "predicted_reward": 0.85, "risk_score": 0.1}
        ])
        branch = mc["branches"][0]
        self.assertIn("p10_utility", branch)
        self.assertIn("p90_utility", branch)

        cons = MemoryConsolidator().consolidate(limit=5)
        self.assertEqual(cons["status"], "CONSOLIDATION_COMPLETE")

        core = CognitiveCore()
        res = core.deliberate_and_act(signals=[{"domain": "solar", "value": 5.0}], auto_execute_top_mission=False)
        self.assertIn("metacognitive_assessment", res)
        self.assertIn("knowledge_gaps", res)

    def test_all_files_python_311_compatible(self) -> None:
        for root in ("src", "tests"):
            for p in Path(root).rglob("*.py"):
                ast.parse(p.read_text(encoding="utf-8"), filename=str(p), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
