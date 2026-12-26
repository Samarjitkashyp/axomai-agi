"""
Automated regression test suite for AxomAI AGI (Phases 1-4).
Run with: PYTHONPATH=src .venv/Scripts/python.exe -m unittest tests/test_axomai_phase4.py -v
"""

import os
import unittest
from fastapi.testclient import TestClient

from axomai.api.app import app
from axomai.config import Settings
from axomai.agents.master_orchestrator import master_orchestrator
from axomai.agents.z2_bravo.tools.browser_agent import ZSentinelSsrfGuard
from axomai.agents.z4_nexus.tools.production_sentry import production_sentry
from axomai.agents.z5_chronos.tools.metric_monitor import metric_monitor
from axomai.agents.z14_horizon.tools.fx_engine import FXEngine
from axomai.agents.cross_swarm_loop import cross_swarm_loop


class TestAxomAIPhase4(unittest.TestCase):
    """Covers security gates, routing, dynamic extraction, live/fallback connectors, and API health."""

    def test_config_custom_db_without_password(self) -> None:
        old_db = os.environ.pop("DATABASE_URL", None)
        try:
            s = Settings(_env_file=None, DB_HOST="db.internal", DB_PORT=5433, DB_USER="axom", DB_NAME="prod_db", DB_PASSWORD="")
            self.assertIn("db.internal:5433/prod_db", s.DATABASE_URL)
        finally:
            if old_db is not None:
                os.environ["DATABASE_URL"] = old_db

    def test_ssrf_guard_fails_closed_on_unresolvable(self) -> None:
        res = ZSentinelSsrfGuard.validate_url("https://nonexistent.invalid.domain.test/secret")
        self.assertFalse(res["safe"])
        loc = ZSentinelSsrfGuard.validate_url("http://127.0.0.1:8080/admin")
        self.assertFalse(loc["safe"])

    def test_routing_no_shadowing(self) -> None:
        self.assertEqual(master_orchestrator.classify_and_route("Run cve patch on package.json")["agent"], "z4")
        self.assertEqual(master_orchestrator.classify_and_route("Audit dpdp act compliance for company")["agent"], "z8")
        self.assertEqual(master_orchestrator.classify_and_route("Guwahati flood, seismic and air-quality risk")["agent"], "z16")

    def test_sentry_ast_syntax_check(self) -> None:
        res = production_sentry.diagnose_and_hotfix("ValueError: bad value\n  File \"app.py\", line 10, in run")
        self.assertIn(res["status"], ("HOTFIX_VERIFIED_CLEAN", "HOTFIX_SYNTAX_WARNING"))
        self.assertIn("syntax_verified", res)

    def test_z5_metric_monitor_real_vault_metrics(self) -> None:
        alerts = metric_monitor.evaluate_triggers()
        self.assertEqual(len(alerts), 3)
        self.assertEqual(alerts[0]["alert_id"], "ALT_SEC_01")

    def test_z14_fx_engine_conversion(self) -> None:
        fx = FXEngine()
        res = fx.convert_currency(100.0, "USD", "INR")
        self.assertGreater(res["converted_amount"], 7000.0)
        self.assertIn(res["fx_source"], ("LIVE_FRANKFURTER_ECB_API", "BENCHMARK_FALLBACK"))

    def test_cross_swarm_inr_to_usd_unit_fix(self) -> None:
        res = cross_swarm_loop.execute_swarm_loop("Reroute Chennai to Bengaluru via Chennai Port at spot: 84.50, fx: USD/INR")
        self.assertEqual(res["parsed_parameters"]["spot_fx"], 84.5)
        self.assertIn("-$494.38", res["net_financial_outcome"]["net_ebitda_delta"])

    def test_api_security_and_health(self) -> None:
        prev_api_key = os.environ.pop("AXOMAI_API_KEY", None)
        try:
            with TestClient(app) as client:
                h = client.get("/api/system-health")
                self.assertEqual(h.status_code, 200)
                self.assertGreaterEqual(len(h.json()["active_agents"]), 25)

                os.environ.pop("AXOMAI_ALLOW_UNSAFE_CODE_EXEC", None)
                r403 = client.post(
                    "/api/cognition/acquire-capability?name=t&category=c&description=d&code=pass&expected_output=ok",
                    json={},
                )
                self.assertEqual(r403.status_code, 403)

                rep = client.post(
                    "/api/export/report",
                    json={"format": "html", "document_title": "<script>alert(1)</script>", "messages": [{"role": "user", "content": "<img src=x onerror=alert(1)>"}]},
                )
                self.assertEqual(rep.status_code, 200)
                self.assertNotIn("<script>alert(1)</script>", rep.text)
                self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rep.text)
        finally:
            if prev_api_key is not None:
                os.environ["AXOMAI_API_KEY"] = prev_api_key


if __name__ == "__main__":
    unittest.main()
