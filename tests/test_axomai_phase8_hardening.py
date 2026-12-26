"""Tests for Phases 1-4 hardening (auth/vault, subprocess sandbox, LLM failover, hybrid vector memory, benchmarks)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine

from axomai.agency.web_operator.credential_vault import SovereignCredentialVault
from axomai.api.routes import ActionExecutionRequest, MasterRequest, _require_api_key
from axomai.core.llm import LLMBrain
from axomai.core.sandbox_runner import run_sandboxed_python
from axomai.db.models import Document
from axomai.evaluation.benchmark_suite import benchmark_suite
from axomai.memory.semantic_graph_memory import SemanticGraphMemory


class TestAxomAIPhase8Hardening(unittest.TestCase):
    """Verify security, sandbox isolation, LLM failover, hybrid memory, and deterministic benchmarks."""

    def test_phase1_auth_fail_closed_unique_sessions_and_vault_env_key(self) -> None:
        req = ActionExecutionRequest(action_id="act_1")
        self.assertFalse(req.approved)

        m1 = MasterRequest(query="hello")
        m2 = MasterRequest(query="world")
        self.assertNotEqual(m1.session_id, m2.session_id)

        with patch.dict(os.environ, {"ENV": "production", "AXOMAI_API_KEY": ""}, clear=False):
            with self.assertRaises(HTTPException) as ctx:
                _require_api_key(x_api_key=None, authorization=None)
            self.assertEqual(ctx.exception.status_code, 503)

        with patch.dict(os.environ, {"AXOMAI_VAULT_KEY": "custom-secret-passphrase"}, clear=False):
            vault = SovereignCredentialVault()
            token = vault.fernet.encrypt(b"secret")
            self.assertEqual(vault.fernet.decrypt(token), b"secret")

    def test_phase2_subprocess_sandbox_and_llm_failover(self) -> None:
        ok = run_sandboxed_python(
            code="def execute(x):\n    import math\n    return round(math.sqrt(x), 2)\n",
            func_name="execute",
            inputs=[{"x": 16}],
            timeout_seconds=5.0,
        )
        self.assertTrue(ok["success"])
        self.assertEqual(ok["outputs"], [4.0])

        blocked = run_sandboxed_python(
            code="def execute():\n    import os\n    return os.getcwd()\n",
            func_name="execute",
            inputs=[{}],
        )
        self.assertFalse(blocked["success"])

        brain = LLMBrain(model_name="gpt-4o")
        brain.openai_client = MagicMock()
        brain.gemini_client = MagicMock()
        with patch.object(
            brain,
            "_call_provider",
            side_effect=[RuntimeError("OpenAI down"), RuntimeError("OpenAI retry down"), "Gemini failover ok"],
        ):
            out = brain.generate("sys", "user")
            self.assertEqual(out, "Gemini failover ok")
            self.assertEqual(brain.usage_stats["failovers"], 1)
            self.assertIsNone(brain.last_error)

    def test_phase3_hybrid_vector_memory_and_sqlite_ddl(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem.db")
            mem.add_temporal_fact("Numaligarh Refinery", "produces", "Green Hydrogen", confidence=0.95)
            hits = mem.search_knowledge("Numaligarh hydrogen production")
            self.assertGreaterEqual(len(hits), 1)
            self.assertIn("similarity_score", hits[0])

        sqlite_engine = create_engine("sqlite:///:memory:")
        Document.__table__.create(sqlite_engine, checkfirst=True)
        sqlite_engine.dispose()

    def test_phase4_deterministic_benchmarks_and_docker_files(self) -> None:
        tasks = {t["task_id"]: t for t in benchmark_suite.get_all_tasks()}
        q1 = tasks["bench_quant_01"]["verifier"]
        self.assertFalse(q1("The slope is safe."))
        self.assertTrue(q1("Bishop Factor of Safety is 1.26."))

        self.assertTrue(Path("Dockerfile").is_file())
        self.assertTrue(Path("docker-compose.yml").is_file())


if __name__ == "__main__":
    unittest.main()
