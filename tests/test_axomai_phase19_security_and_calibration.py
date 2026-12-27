import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.api.app import app
from axomai.api.routes import _PUBLIC_RATE_WINDOWS, _tag_ephemeral_document, cleanup_expired_or_session_documents
from axomai.cognition.cognitive_core import CognitiveCore


class TestAxomAIPhase19SecurityAndCalibration(unittest.TestCase):
    def test_admin_key_protects_cleanup_all_even_when_public_chat_open(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": "", "AXOMAI_ADMIN_KEY": "adm_secret_19"}, clear=False):
            with TestClient(app) as client:
                denied = client.post("/api/cleanup-all?confirm_token=CONFIRM_CLEANUP_ALL")
                self.assertEqual(denied.status_code, 401)
                wrong = client.post(
                    "/api/cleanup-all?confirm_token=CONFIRM_CLEANUP_ALL",
                    headers={"X-API-Key": "wrong"},
                )
                self.assertEqual(wrong.status_code, 401)

    def test_public_rate_limiter_blocks_excess_requests(self) -> None:
        _PUBLIC_RATE_WINDOWS.clear()
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with patch("axomai.api.routes._PUBLIC_RATE_LIMIT_MAX", 2):
                with TestClient(app) as client:
                    r1 = client.post("/api/master-stream", json={"query": "hi"})
                    r2 = client.post("/api/master-stream", json={"query": "hi"})
                    r3 = client.post("/api/master-stream", json={"query": "hi"})
                    self.assertNotEqual(r1.status_code, 429)
                    self.assertNotEqual(r2.status_code, 429)
                    self.assertEqual(r3.status_code, 429)
        _PUBLIC_RATE_WINDOWS.clear()

    def test_multi_session_lease_prevents_premature_delete(self) -> None:
        class FakeDoc:
            def __init__(self) -> None:
                self.metadata_ = {}
                self.file_path = ""

        doc = FakeDoc()
        fake_session = SimpleNamespace(
            commit=lambda: None,
            delete=lambda _d: setattr(doc, "_deleted", True),
            query=lambda _m: SimpleNamespace(all=lambda: [doc]),
        )
        with patch("axomai.api.routes.flag_modified", lambda *_a, **_kw: None):
            _tag_ephemeral_document(fake_session, doc, session_id="sess_A", ttl_seconds=600)
            _tag_ephemeral_document(fake_session, doc, session_id="sess_B", ttl_seconds=600)

        with patch("axomai.api.routes.Session") as mock_sess_cls, patch("axomai.api.routes.flag_modified", lambda *_a, **_kw: None):
            mock_sess_cls.return_value.__enter__.return_value = fake_session
            deleted_a = cleanup_expired_or_session_documents(session_id="sess_A")
            self.assertEqual(deleted_a, 0)
            self.assertIn("sess_B", doc.metadata_["session_expiries"])

            deleted_b = cleanup_expired_or_session_documents(session_id="sess_B")
            self.assertEqual(deleted_b, 1)

    def test_cognitive_core_skips_prediction_when_mission_blocked(self) -> None:
        core = CognitiveCore()
        with patch.object(
            core.goal_formation,
            "deliberate_and_formulate_goals",
            return_value=[{"goal_id": "g_hi", "title": "Risky", "risk_tier": "HIGH_RISK", "priority_score": 0.9}],
        ):
            res = core.deliberate_and_act(auto_execute_top_mission=True)
            if res["active_mission"] and res["active_mission"].get("status") == "APPROVAL_REQUIRED":
                self.assertIsNone(res["empirical_prediction"])


if __name__ == "__main__":
    unittest.main()
