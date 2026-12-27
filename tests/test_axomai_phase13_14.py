"""Tests for Phases 13 & 14: fail-closed autonomy, DB approval, strict operator, identity RBAC, deterministic MC & cache."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.agents.z3_echo.tools.db_connector import DatabaseConnector
from axomai.agents.z4_nexus.tools.computer_operator import ComputerOperator
from axomai.api.app import app
from axomai.cognition.counterfactual_engine import CounterfactualEngine
from axomai.cognition.metacognitive_engine import MetacognitiveEngine
from axomai.memory.semantic_graph_memory import SemanticGraphMemory
from axomai.supervision.capability_guard import Capability, CapabilityGuard


class TestAxomAIPhases13And14(unittest.TestCase):
    """Verify Phase 13 P0 security fixes and Phase 14 reliability improvements."""

    def test_metacognitive_gather_more_evidence_does_not_auto_execute(self) -> None:
        meta = MetacognitiveEngine().assess_cycle_uncertainty(
            signals=[{"domain": "energy", "value": 100.0}],
            epistemic_summary={"total_beliefs": 4, "disputed_count": 1},
            strategic_goals=[{"feasibility": 0.8}],
        )
        self.assertEqual(meta["recommended_policy"], "GATHER_MORE_EVIDENCE")
        self.assertFalse(meta["should_execute_autonomously"])

    def test_db_connector_approval_defaults_false_and_checks_sql_hash(self) -> None:
        db = DatabaseConnector()
        db.pending_actions["act_test_1"] = {
            "sql": "SELECT 1;",
            "sql_hash": "expected_hash_abc",
            "expires_at": 9999999999.0,
            "proposal": {"table": "orders", "affected_rows_count": 1},
        }
        rej = db.execute_approved_action("act_test_1")
        self.assertEqual(rej["status"], "REJECTED")

        db.pending_actions["act_test_2"] = {
            "sql": "SELECT 1;",
            "sql_hash": "expected_hash_abc",
            "expires_at": 9999999999.0,
            "proposal": {"table": "orders", "affected_rows_count": 1},
        }
        mismatch = db.execute_approved_action("act_test_2", approved=True, expected_sql_hash="wrong_hash")
        self.assertEqual(mismatch["status"], "HASH_MISMATCH")

    def test_computer_operator_blocks_pytest_npm_run_and_dash_c(self) -> None:
        op = ComputerOperator()
        for cmd in ("pytest -q", "npm run build", "python -c print(1)"):
            res = op.run_workspace_command(cmd)
            self.assertEqual(res["exit_code"], 403)

    def test_capability_guard_identity_binding_and_path_traversal_block(self) -> None:
        guard = CapabilityGuard()
        tok = guard.issue_token(
            agent_id="z1_alpha",
            capabilities=[Capability.READ],
            allowed_resources=["documents/assam"],
            user_id="user_42",
            task_id="task_99",
        )
        self.assertFalse(guard.verify_capability(tok, Capability.READ, "documents/assam/../../.env", caller_agent_id="z1_alpha", caller_user_id="user_42", caller_task_id="task_99"))
        self.assertFalse(guard.verify_capability(tok, Capability.READ, "documents/assam/tea.pdf", caller_agent_id="z1_alpha", caller_user_id="other_user", caller_task_id="task_99"))
        self.assertTrue(guard.verify_capability(tok, Capability.READ, "documents/assam/tea.pdf", caller_agent_id="z1_alpha", caller_user_id="user_42", caller_task_id="task_99"))

    def test_cleanup_all_requires_confirm_token(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with TestClient(app) as client:
                r = client.post("/api/cleanup-all")
                self.assertEqual(r.status_code, 400)

    def test_counterfactual_monte_carlo_deterministic_and_embedding_cache(self) -> None:
        ce = CounterfactualEngine()
        r1 = ce.simulate_counterfactual_branches([{"action_id": "sha_seed_1", "name": "Verify"}])
        r2 = ce.simulate_counterfactual_branches([{"action_id": "sha_seed_1", "name": "Verify"}])
        self.assertEqual(r1["branches"][0]["expected_utility"], r2["branches"][0]["expected_utility"])

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem_cache.db")
            import hashlib
            h = hashlib.sha256(b"gemini-embedding-001:assam tea").hexdigest()
            mem._save_cached_embedding(h, "gemini-embedding-001", [0.1, 0.2, 0.3])
            with patch.dict(os.environ, {"GEMINI_API_KEY": "dummy-key"}, clear=False):
                self.assertEqual(mem._embed_text_neural("assam tea"), [0.1, 0.2, 0.3])


if __name__ == "__main__":
    unittest.main()
