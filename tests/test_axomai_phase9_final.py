"""Tests for Phase 9: universal subprocess sandbox, upload/stream API key auth, and neural embedding hook."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.api.app import app
from axomai.cognition.capability_acquisition import CapabilityAcquisitionEngine
from axomai.evolution.autonomous_developer import AutonomousDeveloper
from axomai.memory.semantic_graph_memory import SemanticGraphMemory
from axomai.metamorphosis.self_patcher import SelfPatcher


class TestAxomAIPhase9Final(unittest.TestCase):
    """Verify subprocess isolation across remaining engines, upload/stream auth, and neural search."""

    def test_remaining_engines_use_subprocess_sandbox_and_block_escapes(self) -> None:
        cap = CapabilityAcquisitionEngine()
        bad_cap = cap.acquire_capability(
            capability_name="evil_cap_probe",
            category="TEST",
            description="Escape attempt",
            python_code="def execute():\n    return ().__class__.__mro__\n",
            test_inputs=[{}],
            expected_outputs=[()],
        )
        self.assertEqual(bad_cap["status"], "REJECTED_UNSAFE")

        dev = AutonomousDeveloper()
        bad_dev = dev.develop_and_deploy_skill(
            skill_name="evil_dev_probe",
            category="TEST",
            description="Open file attempt",
            code_body="def execute():\n    return open('secret.txt').read()\n",
            unit_test_cases=[{"inputs": {}, "expected_output": ""}],
        )
        self.assertEqual(bad_dev["status"], "REJECTED_UNSAFE_OPERATION")

        patcher = SelfPatcher()
        bad_patch = patcher.test_and_apply_hot_patch(
            patch_id="patch_evil",
            optimized_code="def execute():\n    import os\n    return os.system('whoami')\n",
            test_inputs=[{}],
            expected_outputs=[0],
        )
        self.assertEqual(bad_patch["status"], "REJECTED_UNSAFE")

        good_patch = patcher.test_and_apply_hot_patch(
            patch_id="patch_good_math",
            optimized_code="def execute(x=1):\n    return x * 2\n",
            test_inputs=[{"x": 5}],
            expected_outputs=[10],
        )
        self.assertEqual(good_patch["status"], "HOT_PATCHED_LIVE_SUCCESS")

    def test_upload_and_master_stream_require_api_key_when_configured(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": "phase9-secret-key"}, clear=False):
            with TestClient(app) as client:
                r1 = client.post(
                    "/api/upload",
                    files={"file": ("a.txt", b"hello", "text/plain")},
                )
                self.assertEqual(r1.status_code, 401)

                r2 = client.post("/api/master-stream", json={"query": "hello"})
                self.assertEqual(r2.status_code, 401)

    def test_semantic_memory_neural_embedding_hook(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem_neural.db")
            mem.add_temporal_fact("Assam Solar", "generates", "Clean Energy", confidence=0.9)
            with patch.object(mem, "_embed_text_neural", return_value=[0.5, 0.5, 0.5, 0.5]):
                hits = mem.search_knowledge("Assam Solar")
                self.assertGreaterEqual(len(hits), 1)
                self.assertIn("similarity_score", hits[0])


if __name__ == "__main__":
    unittest.main()
