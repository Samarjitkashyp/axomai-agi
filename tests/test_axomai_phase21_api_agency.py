"""Phase 21 regression tests for API, DB, Agency, and Proactive Part 1 fixes."""

import asyncio
import importlib
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from axomai.api.app import app, lifespan
from axomai.api import routes as api_routes
from axomai.agency.web_operator.browser_navigator import AutonomousBrowserNavigator
from axomai.agency.web_operator.credential_vault import SovereignCredentialVault
from axomai.config import settings
from axomai.db.session import _build_engine_kwargs
from axomai.proactive.heartbeat_daemon import HeartbeatDaemon
from axomai.proactive.perception_radar import PerceptionRadar
from axomai.supervision.autonomy_governor import autonomy_governor


class TestPhase21ApiAgencyFixes(unittest.TestCase):
    """Regression suite for Part 1 API, DB, Agency, and Proactive bug fixes."""

    def test_status_and_voice_audio_require_api_key_when_configured(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_API_KEY": "secret-phase21-key"}, clear=False):
            with TestClient(app) as client:
                r_status_unauth = client.get("/api/status")
                self.assertEqual(r_status_unauth.status_code, 401)

                r_audio_unauth = client.get("/api/voice/audio/missing.mp3")
                self.assertEqual(r_audio_unauth.status_code, 401)

                # /api/system-health remains public for health checks
                r_health = client.get("/api/system-health")
                self.assertEqual(r_health.status_code, 200)

                # Authorized audio request reaches handler (404 for missing file)
                r_audio_auth = client.get(
                    "/api/voice/audio/missing.mp3",
                    headers={"X-API-Key": "secret-phase21-key"},
                )
                self.assertEqual(r_audio_auth.status_code, 404)

    def test_voice_audio_uses_is_relative_to_and_serves_valid_mp3(self) -> None:
        audio_dir = settings.STORAGE_DIR / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        sample_name = "phase21_test_voice.mp3"
        sample_file = audio_dir / sample_name
        sample_file.write_bytes(b"ID3test")
        try:
            with patch.dict(os.environ, {"AXOMAI_API_KEY": "k1"}, clear=False):
                with TestClient(app) as client:
                    ok = client.get(
                        f"/api/voice/audio/{sample_name}",
                        headers={"X-API-Key": "k1"},
                    )
                    self.assertEqual(ok.status_code, 200)
        finally:
            sample_file.unlink(missing_ok=True)

    def test_system_health_reads_active_quarantines(self) -> None:
        fake_tel = {
            "total_inspections": 5,
            "circuit_breaker_status": {
                "active_quarantines": ["z1"],
                "total_incidents": 1,
                "recent_incidents": [],
                "system_integrity_status": "QUARANTINE_ACTIVE",
            },
            "watchdog_health": "100%_OPERATIONAL_NOMINAL",
        }
        with patch.object(api_routes.agent_watchdog, "get_telemetry", return_value=fake_tel):
            with TestClient(app) as client:
                resp = client.get("/api/system-health")
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                z1_entry = next(a for a in data["active_agents"] if a["id"] == "z1")
                self.assertEqual(z1_entry["status"], "QUARANTINED")

    def test_rate_limit_public_lock_and_stale_ip_eviction(self) -> None:
        with api_routes._PUBLIC_RATE_LOCK:
            api_routes._PUBLIC_RATE_WINDOWS.clear()
            api_routes._PUBLIC_RATE_WINDOWS["10.0.0.1"] = [time.time() - 120.0]

        fake_req = SimpleNamespace(
            headers={},
            client=SimpleNamespace(host="10.0.0.2"),
        )
        api_routes._rate_limit_public(fake_req)
        with api_routes._PUBLIC_RATE_LOCK:
            self.assertNotIn("10.0.0.1", api_routes._PUBLIC_RATE_WINDOWS)
            self.assertIn("10.0.0.2", api_routes._PUBLIC_RATE_WINDOWS)
            api_routes._PUBLIC_RATE_WINDOWS.clear()

    def test_lifespan_disposes_async_engine(self) -> None:
        async def _run() -> None:
            mock_async_engine = MagicMock()
            mock_async_engine.dispose = AsyncMock()
            with (
                patch("axomai.api.app.task_scheduler.set_executor"),
                patch("axomai.api.app.task_scheduler.start_background_daemon"),
                patch("axomai.api.app.task_scheduler.stop_background_daemon"),
                patch("axomai.api.app.sync_engine.dispose") as mock_sync_dispose,
                patch("axomai.api.app.async_engine", mock_async_engine),
            ):
                async with lifespan(app):
                    pass
                mock_sync_dispose.assert_called_once()
                mock_async_engine.dispose.assert_awaited_once()

        asyncio.run(_run())

    def test_db_engine_kwargs_sqlite_vs_postgres(self) -> None:
        sqlite_kwargs = _build_engine_kwargs("sqlite:///./test.db")
        self.assertEqual(sqlite_kwargs, {"pool_pre_ping": True})

        aiosqlite_kwargs = _build_engine_kwargs("sqlite+aiosqlite:///./test.db")
        self.assertEqual(aiosqlite_kwargs, {"pool_pre_ping": True})

        pg_kwargs = _build_engine_kwargs("postgresql://user:pass@localhost:5432/axomai")
        self.assertEqual(pg_kwargs, {"pool_pre_ping": True, "pool_size": 10, "max_overflow": 20})

    def test_browser_navigator_test_local_exact_host_and_consent_gate(self) -> None:
        nav_mod = importlib.import_module("axomai.agency.web_operator.browser_navigator")
        nav = AutonomousBrowserNavigator()
        self.assertIs(nav_mod.autonomy_governor, autonomy_governor)

        # Spoofed prefix host must NOT be treated as test.local
        with patch.object(nav, "_validate_url_ssrf", return_value="SSRF_BLOCKED_TEST") as mock_ssrf:
            res_evil = nav.navigate_and_inspect("http://test.local.evil.com/login")
            self.assertEqual(res_evil["status"], "SSRF_BLOCKED")
            mock_ssrf.assert_called_once()

        # Exact test.local works for navigation
        res_ok = nav.navigate_and_inspect("http://test.local/portal")
        self.assertEqual(res_ok["status_code"], 200)

        # POST form submission triggers HUMAN_CONSENT_REQUIRED unless approved=True
        res_blocked = nav.fill_and_submit_form(
            target_url="http://test.local/portal",
            action_url="http://test.local/submit",
            form_fields={"a": "1"},
            method="POST",
        )
        self.assertEqual(res_blocked["status"], "HUMAN_CONSENT_REQUIRED")

        res_approved = nav.fill_and_submit_form(
            target_url="http://test.local/portal",
            action_url="http://test.local/submit",
            form_fields={"a": "1"},
            method="POST",
            approved=True,
        )
        self.assertEqual(res_approved["status"], "FORM_SUBMITTED_SUCCESSFULLY")

    def test_vault_heartbeat_and_radar_locks_and_logging(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            with (
                patch("axomai.agency.web_operator.credential_vault.VAULT_DIR", tmp),
                patch("axomai.agency.web_operator.credential_vault.VAULT_KEY_PATH", tmp / ".vault_key"),
                patch("axomai.agency.web_operator.credential_vault.VAULT_DATA_PATH", tmp / "vault.enc"),
            ):
                vault = SovereignCredentialVault()
                self.assertTrue(hasattr(vault, "_lock"))
                stored = vault.store_credential("svc1", "Service 1", "user1", "sec1")
                self.assertEqual(stored["status"], "SECURED_IN_ENCRYPTED_VAULT")
                fetched = vault.get_credential("svc1")
                self.assertIsNotNone(fetched)
                self.assertEqual(fetched["secret"], "sec1")

        hb = HeartbeatDaemon()
        self.assertTrue(hasattr(hb, "_lock"))
        with self.assertLogs("axomai.proactive.heartbeat_daemon", level="WARNING"):
            with patch("axomai.cognition.cognitive_core.cognitive_core.deliberate_and_act", side_effect=RuntimeError("boom")):
                pulse = hb.trigger_pulse(custom_signals=[])
                self.assertEqual(pulse["status"], "COGNITIVE_PULSE_NOMINAL")

        radar = PerceptionRadar(storage_dir=Path("."))
        self.assertTrue(hasattr(radar, "_lock"))
        with self.assertLogs("axomai.proactive.perception_radar", level="WARNING"):
            with patch("socket.create_connection", side_effect=OSError("offline")):
                net = radar.check_network_telemetry()
                self.assertFalse(net["online"])


if __name__ == "__main__":
    unittest.main()
