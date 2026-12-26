"""Tests for Phase 10 fresh audit fixes (Python 3.11 syntax, download traversal, vault, verifier, Assamese)."""

import ast
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.agency.web_operator.browser_navigator import AutonomousBrowserNavigator
from axomai.agency.web_operator.credential_vault import VAULT_DATA_PATH, SovereignCredentialVault
from axomai.agents.mission_control.verifier import MissionVerifier
from axomai.agents.z4_nexus.tools.code_sandbox import CodeSandbox
from axomai.api.app import app
from axomai.memory.semantic_graph_memory import SemanticGraphMemory


class TestAxomAIPhase10AuditFixes(unittest.TestCase):
    """Verify P0 and P1 audit fixes."""

    def test_z4_agent_python_311_syntax_compatible(self) -> None:
        src = Path("src/axomai/agents/z4_nexus/agent.py").read_text(encoding="utf-8")
        ast.parse(src, filename="agent.py", feature_version=(3, 11))

    def test_download_document_blocks_traversal_and_mock_scheme(self) -> None:
        nav = AutonomousBrowserNavigator()
        trav = nav.download_document_artifact("http://test.local/report.pdf", filename_hint="../../.env")
        self.assertEqual(trav["status"], "INVALID_FILENAME")

        mock_res = nav.download_document_artifact("mock://discom.assam.gov.in/bill.pdf", filename_hint="bill.pdf")
        self.assertEqual(mock_res["status"], "UNSUPPORTED_SCHEME")

    def test_documents_endpoint_requires_api_key_when_configured(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": "audit-secret-key"}, clear=False):
            with TestClient(app) as client:
                r = client.get("/api/documents")
                self.assertEqual(r.status_code, 401)

    def test_vault_raises_on_corrupted_ciphertext(self) -> None:
        vault = SovereignCredentialVault()
        prev = VAULT_DATA_PATH.read_bytes() if VAULT_DATA_PATH.exists() else None
        try:
            VAULT_DATA_PATH.write_bytes(b"corrupted-not-fernet")
            with self.assertRaises(RuntimeError):
                vault._load_vault()
        finally:
            if prev is not None:
                VAULT_DATA_PATH.write_bytes(prev)
            elif VAULT_DATA_PATH.exists():
                VAULT_DATA_PATH.unlink()

    def test_verifier_fails_closed_when_sentinel_crashes(self) -> None:
        verifier = MissionVerifier()
        with patch.object(verifier.sentinel, "audit_response", side_effect=RuntimeError("Sentinel down")):
            res = verifier.verify_milestone(
                output="This is a sufficiently long analytical response covering multiple enterprise points and metrics.",
                milestone_title="Test",
                milestone_objective="Verify output",
                target_agent="z3",
            )
            self.assertNotIn("sentinel_fallback_accepted", res.criteria_met)
            self.assertIn("sentinel_grounding_verified", res.missing_criteria)

    def test_semantic_memory_preserves_assamese_unicode_vectors(self) -> None:
        vec = SemanticGraphMemory._embed_text("অসম চাহ")
        self.assertTrue(any(v != 0.0 for v in vec))

    def test_code_sandbox_blocks_unsafe_imports(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_ALLOW_UNSAFE_CODE_EXEC": "false"}, clear=False):
            res = CodeSandbox().run_code("import os\nprint(os.getcwd())")
            self.assertFalse(res["success"])
            self.assertIn("AST policy blocked", res["stderr"])


if __name__ == "__main__":
    unittest.main()
