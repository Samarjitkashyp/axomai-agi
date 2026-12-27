"""Phase 17 unit tests for SemanticGraphMemory, CapabilityGuard, ZSentinel, and sandbox_runner."""

import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from axomai.agents.z_sentinel.agent import ZSentinelAgent
from axomai.agents.z_sentinel.guardrails.hallucination_detector import HallucinationDetector
from axomai.agents.z_sentinel.guardrails.self_healer import SelfHealer
from axomai.core.sandbox_runner import run_sandboxed_python
from axomai.memory.semantic_graph_memory import SemanticGraphMemory
from axomai.supervision.capability_guard import Capability, CapabilityGuard, MAX_TOKEN_TTL_SECONDS


class TestAxomAIPhase17MemoryAndSecurity(unittest.TestCase):
    """Verify Phase 17 fixes for semantic memory, capability RBAC persistence, and Sentinel honesty."""

    def test_semantic_memory_persists_embeddings_on_add_knowledge_and_no_cold_search_storm(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "sem_p17.db"
            mem = SemanticGraphMemory(db_path=db_path)

            ingest_calls: list[str] = []

            def _fake_neural(text: str):
                ingest_calls.append(text)
                return [0.6, 0.8, 0.0, 0.0]

            with patch.object(mem, "_embed_text_neural", side_effect=_fake_neural):
                res = mem.add_knowledge(
                    subject="Guwahati Hydrogen Hub",
                    predicate="PRODUCES",
                    obj="Green Ammonia",
                    confidence=0.95,
                )
            self.assertEqual(res["subject"], "Guwahati Hydrogen Hub")
            self.assertGreaterEqual(len(ingest_calls), 1)

            # Verify embedding was persisted directly on semantic_triples
            with sqlite3.connect(str(db_path)) as conn:
                row = conn.execute(
                    "SELECT embedding_json, embedding_model FROM semantic_triples WHERE triple_id = ?",
                    (res["triple_id"],),
                ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(json.loads(row[0]), [0.6, 0.8, 0.0, 0.0])
            self.assertEqual(row[1], "neural")

            # Cold instance: search_knowledge must call _embed_text_neural AT MOST ONCE (for the query)
            mem2 = SemanticGraphMemory(db_path=db_path)
            search_calls: list[str] = []

            def _search_neural(text: str):
                search_calls.append(text)
                return [0.6, 0.8, 0.0, 0.0]

            with patch.object(mem2, "_embed_text_neural", side_effect=_search_neural):
                hits = mem2.search_knowledge("Guwahati Hydrogen Hub", limit=5)

            self.assertEqual(len(search_calls), 1)
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]["subject_name"], "Guwahati Hydrogen Hub")
            self.assertNotIn("embedding_json", hits[0])

    def test_semantic_memory_removes_top_250_and_1000_prefilter_blindspot(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "sem_blindspot.db"
            mem = SemanticGraphMemory(db_path=db_path)
            mem.clear_all_memory()

            # Insert 1050 high-confidence filler rows directly (simulating large corpus)
            now = "2026-12-27T00:00:00+00:00"
            with sqlite3.connect(str(db_path)) as conn:
                conn.executemany(
                    """
                    INSERT INTO semantic_triples
                    (subject_name, predicate, object_name, confidence, source_ref, verified, created_at, valid_from, epistemic_status)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?, 'ACTIVE')
                    """,
                    [
                        (f"Filler Entity {i}", "RELATED_TO", f"Filler Target {i}", 0.99, "bulk", now, now)
                        for i in range(1050)
                    ],
                )
                conn.commit()

            # Add low-confidence target fact that would be excluded by ORDER BY confidence DESC LIMIT 250/1000
            mem.add_knowledge(
                subject="Brahmaputra Inland Port",
                predicate="HANDLES_CARGO",
                obj="Containerized Tea",
                confidence=0.25,
            )

            hits = mem.search_knowledge("Brahmaputra Inland Port", limit=3)
            self.assertTrue(any(h["subject_name"] == "Brahmaputra Inland Port" for h in hits))

    def test_capability_guard_persists_revocations_and_audit_logs_and_bounds_ttl(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db_path = Path(tmp) / "cap_p17.db"
            guard1 = CapabilityGuard(db_path=db_path)

            # Master and janitor tokens must have TTL <= 24h (86400s)
            master_tok_obj = guard1._tokens[guard1.master_token]
            janitor_tok_obj = guard1._tokens[guard1.janitor_token]
            self.assertLessEqual(master_tok_obj.expires_at - master_tok_obj.issued_at, MAX_TOKEN_TTL_SECONDS + 1)
            self.assertLessEqual(janitor_tok_obj.expires_at - janitor_tok_obj.issued_at, MAX_TOKEN_TTL_SECONDS + 1)

            # Issued token TTL > 24h must be capped to <= 24h
            tok_id = guard1.issue_token(
                agent_id="z1_alpha",
                capabilities=[Capability.READ],
                ttl_seconds=86400 * 365,
                allowed_resources=["docs/"],
            )
            tok_obj = guard1._tokens[tok_id]
            self.assertLessEqual(tok_obj.expires_at - tok_obj.issued_at, MAX_TOKEN_TTL_SECONDS + 1)

            # Trailing slash resource pattern must match sub-resources
            self.assertTrue(
                guard1.verify_capability(tok_id, Capability.READ, resource_target="docs/report.pdf", caller_agent_id="z1_alpha")
            )

            # Revoke token and verify persistence across restart (new CapabilityGuard instance)
            self.assertTrue(guard1.revoke_token(tok_id))
            guard2 = CapabilityGuard(db_path=db_path)
            self.assertTrue(guard2.is_token_revoked(tok_id))
            self.assertFalse(
                guard2.verify_capability(tok_id, Capability.READ, resource_target="docs/report.pdf", caller_agent_id="z1_alpha")
            )

            # Audit log persists > 100 items in SQLite (no 100-item RAM truncation)
            for i in range(115):
                guard2.verify_capability(None, Capability.READ, resource_target=f"res/{i}")
            logs = guard2.get_security_audit_log(limit=200)
            self.assertGreaterEqual(len(logs), 117)
            self.assertTrue(any(entry["reason"] == "TOKEN_REVOKED" for entry in logs))

    def test_capability_guard_enforces_least_privilege(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            guard = CapabilityGuard(db_path=Path(tmp) / "cap_lp.db")

            # Wildcard resource scope must be rejected
            with self.assertRaises(ValueError):
                guard.issue_token(agent_id="z1_alpha", capabilities=[Capability.READ], allowed_resources=["*"])

            # External caller minting agent_id='master_orchestrator' must NOT get system bypass
            spoofed = guard.issue_token(agent_id="master_orchestrator", capabilities=[Capability.READ])
            self.assertFalse(guard.verify_capability(spoofed, Capability.READ, resource_target="vault/secrets.enc"))

            # Janitor token must be scoped to janitor resources only (least privilege)
            self.assertTrue(
                guard.verify_capability(guard.janitor_token, Capability.DELETE, resource_target="storage/temp/a.tmp")
            )
            self.assertFalse(
                guard.verify_capability(guard.janitor_token, Capability.DELETE, resource_target="vault/secrets.enc")
            )
            self.assertFalse(
                guard.verify_capability(guard.janitor_token, Capability.WRITE, resource_target="storage/temp/a.tmp")
            )

    def test_z_sentinel_honest_reporting_and_no_silent_swallowing(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            log_path = Path(tmp) / "sentinel_audit.jsonl"
            sentinel = ZSentinelAgent(audit_log_path=log_path)

            # Corrupted audit log line must NOT be silently ignored as 100% HEALTHY
            log_path.write_text('{"type": "RESPONSE_AUDIT", "grounding_score": 40.0}\n{bad_json\n', encoding="utf-8")
            report = sentinel.get_security_report()
            self.assertEqual(report["status"], "DEGRADED_AUDIT_INTEGRITY")
            self.assertEqual(report["metrics"]["corrupted_audit_entries"], 1)
            self.assertEqual(report["metrics"]["ungrounded_responses"], 1)
            self.assertNotIn("100% HEALTHY", report["metrics"]["system_integrity"])

            # Audit write error must be tracked and surfaced
            with patch("builtins.open", side_effect=OSError("disk full")):
                ok = sentinel.log_audit_event({"type": "TEST"})
            self.assertFalse(ok)
            self.assertEqual(sentinel._audit_write_errors, 1)

            # HallucinationDetector must NOT silently return 95.0 when LLM check fails
            detector = HallucinationDetector()
            with patch("axomai.agents.z_sentinel.guardrails.hallucination_detector.llm_brain") as mock_llm:
                mock_llm.is_available = True
                mock_llm.generate.side_effect = RuntimeError("LLM timeout")
                eval_res = detector.evaluate_grounding(
                    answer="Quantum flux increased dramatically across sectors.",
                    context_str="Assam tea exports grew steadily in 2025 according to official trade records.",
                    query="tea exports",
                )
            self.assertEqual(eval_res["semantic_check_status"], "LLM_ERROR_FALLBACK")
            self.assertLess(eval_res["grounding_score"], 80.0)
            self.assertFalse(eval_res["is_grounded"])

            # SelfHealer fallback disclaimer must NOT claim healed=True
            healer = SelfHealer()
            with patch("axomai.agents.z_sentinel.guardrails.self_healer.llm_brain") as mock_llm:
                mock_llm.is_available = False
                _, heal_report = healer.heal("draft", "ctx", ["bad claim"], "q")
            self.assertFalse(heal_report["healed"])
            self.assertTrue(heal_report["disclaimer_attached"])

    def test_sandbox_runner_executes_valid_code_and_blocks_unsafe_ast(self) -> None:
        ok = run_sandboxed_python("def add(a, b):\n    return a + b", "add", [{"a": 2, "b": 3}])
        self.assertTrue(ok["success"])
        self.assertEqual(ok["outputs"], [5])

        bad = run_sandboxed_python("import os\ndef f(x):\n    return os.getcwd()", "f", [{"x": 1}])
        self.assertFalse(bad["success"])
        self.assertIn("Disallowed import", bad["error"])


if __name__ == "__main__":
    unittest.main()
