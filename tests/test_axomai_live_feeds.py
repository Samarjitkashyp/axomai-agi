"""Tests for Z16 AISSTREAM, Z13 Agmarknet, Y1/Y2 Open-Meteo, and Z6 Hermes TTS audio."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from axomai.agents.y1_annapurna.tools.weather_microclimate import WeatherMicroclimateEngine
from axomai.agents.y2_urja.tools.solar_hydro_feasibility import SolarHydroFeasibilityEngine
from axomai.agents.z6_hermes.tools.voice_processor import AUDIO_OUTPUT_DIR, VoiceProcessor
from axomai.agents.z13_quantum.tools.mandi_tracker import MandiTracker
from axomai.agents.z16_omni.tools.maritime_ais_tracker import MaritimeAISTracker
from axomai.api.app import app


class TestAxomAILiveFeeds(unittest.TestCase):
    """Verify live API feed wiring and graceful offline fallbacks."""

    def test_z16_ais_live_mock_and_offline_fallback(self) -> None:
        tracker = MaritimeAISTracker()
        with patch.object(tracker, "_fetch_live_ais_telemetry", return_value=None):
            offline = tracker.track_vessel_telemetry("test_brahmaputra_barge")
            self.assertEqual(offline["telemetry_source"], "SYNTHESIZED_BASELINE")

        live_payload = {
            "mmsi": "230985490",
            "name": "MV ASSAM TRADER",
            "speed_over_ground_knots": 16.4,
            "course_over_ground_deg": 180.0,
            "latitude": 60.15,
            "longitude": 24.92,
            "telemetry_source": "DIGITRAFFIC_OPEN_AIS_LIVE",
        }
        with patch.object(tracker, "_fetch_live_ais_telemetry", return_value=live_payload):
            live = tracker.track_vessel_telemetry("230985490")
            self.assertEqual(live["telemetry_source"], "DIGITRAFFIC_OPEN_AIS_LIVE")
            self.assertEqual(live["vessel_name"], "MV ASSAM TRADER")
            self.assertEqual(live["coordinates"], {"lat": 60.15, "lon": 24.92})

    def test_z13_agmarknet_live_merge_and_fallback(self) -> None:
        mt = MandiTracker()
        mock_records = [
            {
                "commodity": "Tea",
                "market": "Guwahati, Kamrup, Assam",
                "wholesale_price_inr": 245.0,
                "unit": "per kg (Agmarknet modal/100)",
                "arrival_date": "26/12/2026",
                "source": "AGMARKNET_LIVE",
            }
        ]
        with patch.object(mt, "fetch_agmarknet_mandi_quote", return_value=mock_records), patch.object(
            mt, "fetch_live_commodity_quote", return_value=None
        ):
            res = mt.get_benchmarks("tea")
            self.assertGreaterEqual(len(res), 1)
            self.assertEqual(res[0]["source"], "AGMARKNET_LIVE")

    def test_y1_weather_and_y2_solar_live_hooks(self) -> None:
        y1 = WeatherMicroclimateEngine()
        with patch.object(
            y1,
            "_fetch_open_meteo_7d",
            return_value={"qpf_7d_mm": 42.0, "avg_temp_c": 24.5, "humidity_pct": 76.0},
        ):
            res = y1.forecast_agronomic_weather("dibrugarh")
            self.assertEqual(res["weather_source"], "OPEN_METEO_LIVE")
            self.assertEqual(res["projected_cumulative_rainfall_mm"], 42.0)

        with patch.object(y1, "_fetch_open_meteo_7d", return_value=None):
            fallback = y1.forecast_agronomic_weather("dibrugarh")
            self.assertEqual(fallback["weather_source"], "REGIONAL_BASELINE")

        y2 = SolarHydroFeasibilityEngine()
        with patch.object(y2, "_fetch_live_solar_irradiance", return_value=5.2):
            solar = y2.evaluate_rooftop_solar_pv(roof_area_sqft=10000.0, lat=26.14, lon=91.73)
            self.assertGreater(solar["annual_generation_kwh"], 100000.0)

    def test_z6_hermes_audio_route_and_traversal_guard(self) -> None:
        vp = VoiceProcessor()
        dummy_name = "hermes_test_unit.mp3"
        dummy_path = Path(AUDIO_OUTPUT_DIR) / dummy_name
        dummy_path.write_bytes(b"ID3test-mp3-bytes")
        try:
            with patch.object(vp, "synthesize_audio_file", return_value=dummy_name):
                res = vp.prepare_speech_script("Namaskar Assam", language="as", synthesize_audio=True)
                self.assertEqual(res["audio_status"], "AUDIO_MP3_READY")
                self.assertEqual(res["audio_url"], f"/api/voice/audio/{dummy_name}")

            with TestClient(app) as client:
                ok_resp = client.get(f"/api/voice/audio/{dummy_name}")
                self.assertEqual(ok_resp.status_code, 200)
                self.assertEqual(ok_resp.content, b"ID3test-mp3-bytes")

                bad_resp = client.get("/api/voice/audio/evil.txt")
                self.assertEqual(bad_resp.status_code, 400)
        finally:
            if dummy_path.exists():
                dummy_path.unlink()


if __name__ == "__main__":
    unittest.main()
