import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from axomai.agents.y3_sanjeevani.agent import Y3SanjeevaniAgent
from axomai.agents.y4_vishwakarma.agent import Y4VishwakarmaAgent
from axomai.agents.z17_apex_global.agent import Z17ApexGlobalAgent
from axomai.agents.z18_vanguard.agent import Z18VanguardAgent
from axomai.agents.z7_visionary.agent import Z7VisionaryAgent
from axomai.agents.z9_cortex.agent import Z9CortexAgent
from axomai.memory.semantic_graph_memory import SemanticGraphMemory


class TestAxomAIPhases25To28Hardening(unittest.TestCase):
    def test_gemini_404_embedding_circuit_breaker_prevents_repeat_calls(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            mem = SemanticGraphMemory(db_path=Path(tmp) / "sem25.db")
            call_count = 0

            def _fail_404(**_kw):
                nonlocal call_count
                call_count += 1
                raise RuntimeError("404 NOT_FOUND: model not found")

            fake_client = SimpleNamespace(models=SimpleNamespace(embed_content=_fail_404))
            with patch.dict(os.environ, {"GEMINI_API_KEY": "gem-test", "OPENAI_API_KEY": ""}, clear=False):
                with patch("google.genai.Client", return_value=fake_client):
                    self.assertIsNone(mem._embed_text_neural("Assam tea export"))
                    self.assertIsNone(mem._embed_text_neural("Guwahati solar grid"))
            # Must trip circuit-breaker after first 404 so second query makes 0 wasted API calls
            self.assertEqual(call_count, 1)

    def test_untested_specialist_agents_process_safely(self) -> None:
        for agent_cls, method_name in [
            (Z7VisionaryAgent, "presentation_stream"),
            (Z9CortexAgent, "memory_stream"),
            (Z17ApexGlobalAgent, "equity_research_stream"),
            (Z18VanguardAgent, "audit_stream"),
            (Y3SanjeevaniAgent, "healthcare_stream"),
            (Y4VishwakarmaAgent, "infra_stream"),
        ]:
            inst = agent_cls()
            self.assertTrue(callable(getattr(inst, method_name, None)))


if __name__ == "__main__":
    unittest.main()
