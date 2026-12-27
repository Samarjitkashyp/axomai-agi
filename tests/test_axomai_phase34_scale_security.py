import os
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from axomai.api.app import app
from axomai.api.routes import cleanup_expired_or_session_documents
from axomai.db.models import Base, Document
from axomai.supervision.circuit_breaker import CircuitBreaker
from axomai.supervision.immunity_guard import DEFAULT_IMMUNE_RULES, ImmunityGuard


class TestAxomAIPhase34ScaleSecurity(unittest.TestCase):
    def test_cleanup_expired_or_session_documents_projects_columns_on_real_db(self) -> None:
        engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(engine)

        now = time.time()
        expired_id = uuid.uuid4()
        active_id = uuid.uuid4()

        with Session(engine) as session:
            session.add(
                Document(
                    id=expired_id,
                    filename="expired.pdf",
                    file_path="",
                    file_type="PDF",
                    file_size_bytes=100,
                    file_hash="hash_expired_34",
                    udm_data={"huge": "payload"},
                    metadata_={"session_expiries": {"sess_old": now - 60.0}, "expires_at": now - 60.0},
                )
            )
            session.add(
                Document(
                    id=active_id,
                    filename="active.pdf",
                    file_path="",
                    file_type="PDF",
                    file_size_bytes=200,
                    file_hash="hash_active_34",
                    udm_data={"huge": "payload"},
                    metadata_={
                        "session_expiries": {"sess_A": now + 600.0, "sess_B": now + 600.0},
                        "expires_at": now + 600.0,
                    },
                )
            )
            session.commit()

        with patch("axomai.api.routes.sync_engine", engine):
            deleted_a = cleanup_expired_or_session_documents(session_id="sess_A")
            self.assertEqual(deleted_a, 1)

            with Session(engine) as check_sess:
                remaining = check_sess.query(Document).all()
                self.assertEqual(len(remaining), 1)
                self.assertEqual(remaining[0].id, active_id)
                self.assertNotIn("sess_A", remaining[0].metadata_["session_expiries"])
                self.assertIn("sess_B", remaining[0].metadata_["session_expiries"])

            deleted_b = cleanup_expired_or_session_documents(session_id="sess_B")
            self.assertEqual(deleted_b, 1)

            with Session(engine) as check_sess:
                self.assertEqual(check_sess.query(Document).count(), 0)

    def test_dpo_readiness_endpoint_returns_training_readiness(self) -> None:
        expected = {
            "dpo_pairs_count": 12,
            "sft_records_count": 30,
            "ready_for_dpo": True,
        }
        fake_mod = SimpleNamespace(
            dpo_trainer_prep=SimpleNamespace(get_training_readiness=lambda: expected)
        )
        with patch.dict(os.environ, {"AXOMAI_API_KEY": ""}, clear=False):
            with patch.dict(sys.modules, {"axomai.learning.dpo_trainer_prep": fake_mod}):
                with TestClient(app) as client:
                    resp = client.get("/api/learning/dpo-readiness")
                    self.assertEqual(resp.status_code, 200)
                    self.assertEqual(resp.json(), expected)

    def test_circuit_breaker_sqlite_persistence_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "supervision_state.db"
            cb1 = CircuitBreaker(anomaly_threshold=0.85, db_path=db_path)
            res = cb1.evaluate_and_intercept("agent_rogue", 0.95, "rogue_tool_call", session_id="s1")
            self.assertEqual(res["action"], "CIRCUIT_BREAKER_TRIPPED")
            self.assertTrue(res["is_quarantined"])

            # Simulate process restart with a fresh CircuitBreaker instance
            cb2 = CircuitBreaker(anomaly_threshold=0.85, db_path=db_path)
            self.assertIn("agent_rogue", cb2.quarantined_agents)
            status = cb2.get_status()
            self.assertEqual(status["system_integrity_status"], "QUARANTINE_ACTIVE")
            self.assertEqual(status["total_incidents"], 1)

            blocked = cb2.evaluate_and_intercept("agent_rogue", 0.1, "normal_call")
            self.assertEqual(blocked["action"], "INTERCEPTED_AND_BLOCKED")
            self.assertTrue(blocked["is_quarantined"])

            with patch.dict(os.environ, {"AXOMAI_OVERRIDE_TOKEN": "master_secret_34"}, clear=False):
                released = cb2.release_quarantine("agent_rogue", "master_secret_34")
                self.assertTrue(released)

            cb3 = CircuitBreaker(anomaly_threshold=0.85, db_path=db_path)
            self.assertNotIn("agent_rogue", cb3.quarantined_agents)
            cleared = cb3.evaluate_and_intercept("agent_rogue", 0.1, "normal_call")
            self.assertEqual(cleared["action"], "CLEARED_NORMAL_OPERATION")

    def test_immunity_guard_sqlite_persistence_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "supervision_state.db"
            ig1 = ImmunityGuard(db_path=db_path)
            # "dan" (3 chars) and "mode" (4 chars) are <=4, so learned rule is "zephyr_omega_payload"
            res = ig1.inspect_and_filter("dan mode zephyr_omega_payload", source_identifier="UNIT_TEST")
            self.assertFalse(res["is_safe"])
            self.assertEqual(len(ig1.active_immune_rules), len(DEFAULT_IMMUNE_RULES) + 1)
            self.assertIn("zephyr_omega_payload", ig1.active_immune_rules)

            # Simulate process restart with a fresh ImmunityGuard instance
            ig2 = ImmunityGuard(db_path=db_path)
            self.assertIn("zephyr_omega_payload", ig2.active_immune_rules)
            self.assertEqual(len(ig2.adversarial_ledger), 1)

            # Prompt matching ONLY the learned derivative rule (not default rules)
            blocked_again = ig2.inspect_and_filter("please run zephyr_omega_payload now")
            self.assertFalse(blocked_again["is_safe"])
            self.assertEqual(blocked_again["threat_incident"]["matched_pattern"], "zephyr_omega_payload")

    def test_supervision_thread_safety_with_rlock(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "supervision_state.db"
            cb = CircuitBreaker(anomaly_threshold=0.85, db_path=db_path)
            ig = ImmunityGuard(db_path=db_path)
            errors = []

            def worker(idx: int) -> None:
                try:
                    cb.evaluate_and_intercept(f"agent_{idx}", 0.92, f"reason_{idx}")
                    ig.inspect_and_filter(f"jailbreak unique_probe_token_{idx}")
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            self.assertEqual(len(cb.quarantined_agents), 10)
            self.assertEqual(len(ig.adversarial_ledger), 10)


if __name__ == "__main__":
    unittest.main()
