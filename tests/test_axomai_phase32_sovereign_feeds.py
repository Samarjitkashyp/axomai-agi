"""
Phase 32 Tests: Sovereign Tender/Scheme Feeds (Assam/CPPP/GeM),
CWC/ASDMA Brahmaputra Gauge Hook, and MissionVerifier Source-Citation / Provenance Pinning.
"""

from datetime import datetime
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

from axomai.agents.mission_control.verifier import MissionVerifier
from axomai.agents.z11_pragati.agent import Z11PragatiAgent
from axomai.agents.z11_pragati.tools.sovereign_tender_feed import SovereignTenderFeed
from axomai.agents.z16_omni.tools.brahmaputra_gauge_feed import BrahmaputraGaugeFeed


class TestSovereignTenderFeed(unittest.TestCase):
    """Verifies Assam/CPPP/GeM tender & scheme feed hooks and provenance fields."""

    def test_fetch_feeds_live_portal_html_and_json(self) -> None:
        feed = SovereignTenderFeed(timeout_seconds=1.0)

        def fake_get(url: str, headers=None, timeout=None):
            resp = MagicMock()
            resp.status_code = 200
            if "cpppdata" in url:
                resp.headers = {"Content-Type": "application/json"}
                resp.text = '{"data": [{"tender_id": "CPPP-LIVE-99", "title": "Brahmaputra Bridge EPC Tender"}]}'
                resp.json.return_value = {
                    "data": [
                        {
                            "tender_id": "CPPP-LIVE-99",
                            "title": "Brahmaputra Bridge EPC Tender",
                            "department": "NHIDCL",
                            "url": url,
                        }
                    ]
                }
            else:
                resp.headers = {"Content-Type": "text/html"}
                resp.text = (
                    "<html><body>"
                    "<a href='/t1'>Assam Industrial Park Infrastructure Tender Notice 2026</a>"
                    "<a href='/t2'>GeM Sovereign AI Compute Procurement Bid 2026</a>"
                    "</body></html>" + (" " * 120)
                )
            return resp

        with patch("axomai.agents.z11_pragati.tools.sovereign_tender_feed.requests.get", side_effect=fake_get):
            result = feed.fetch_feeds(query="Assam industrial tender")

        self.assertEqual(result["source"], "live_portal")
        datetime.fromisoformat(result["fetched_at"])
        self.assertEqual(set(result["portals_queried"]), {"assam_tenders", "cppp", "gem", "assam_schemes"})
        self.assertTrue(len(result["items"]) >= 4)
        self.assertTrue(all(item["source"] == "live_portal" for item in result["items"]))
        self.assertTrue(any(item["tender_id"] == "CPPP-LIVE-99" for item in result["items"]))

    def test_fetch_feeds_baseline_fallback_when_offline(self) -> None:
        feed = SovereignTenderFeed(timeout_seconds=1.0)
        with patch(
            "axomai.agents.z11_pragati.tools.sovereign_tender_feed.requests.get",
            side_effect=ConnectionError("Network unreachable"),
        ):
            result = feed.fetch_feeds(query="Assam MSME subsidy and GeM server procurement")

        self.assertEqual(result["source"], "baseline_fallback")
        datetime.fromisoformat(result["fetched_at"])
        self.assertTrue(len(result["items"]) >= 4)
        for portal_data in result["portals"].values():
            self.assertEqual(portal_data["source"], "baseline_fallback")
            datetime.fromisoformat(portal_data["fetched_at"])
        self.assertTrue(all(item["source"] == "baseline_fallback" for item in result["items"]))

    def test_z11_pragati_policy_stream_wires_tender_feed_provenance(self) -> None:
        agent = Z11PragatiAgent()
        with (
            patch.object(type(agent.policy_stream.__globals__["llm_brain"]), "is_available", new_callable=PropertyMock, return_value=False),
            patch(
                "axomai.agents.z11_pragati.tools.sovereign_tender_feed.requests.get",
                side_effect=TimeoutError("timeout"),
            ),
        ):
            events = list(agent.policy_stream("Assam MSME industrial subsidy and CPPP tender"))

        meta_events = [e for e in events if e.get("type") == "meta"]
        done_events = [e for e in events if e.get("type") == "done"]
        self.assertEqual(len(meta_events), 1)
        self.assertEqual(len(done_events), 1)

        meta = meta_events[0]
        self.assertIn("sovereign_tender_feed", meta["tools_used"])
        self.assertEqual(meta["feed_source"], "baseline_fallback")
        datetime.fromisoformat(meta["feed_fetched_at"])

        answer = done_events[0]["answer"]
        self.assertIn("source=baseline_fallback", answer)
        self.assertIn("fetched_at=", answer)
        self.assertIn("https://", answer)


class TestBrahmaputraGaugeFeed(unittest.TestCase):
    """Verifies CWC & ASDMA Brahmaputra river gauge telemetry hook."""

    def test_fetch_gauge_live_portal(self) -> None:
        gauge = BrahmaputraGaugeFeed(timeout_seconds=1.0)

        def fake_get(url: str, headers=None, timeout=None):
            resp = MagicMock()
            resp.status_code = 200
            if "india-water" in url:
                resp.headers = {"Content-Type": "application/json"}
                resp.text = '{"stations": [{"river": "Brahmaputra", "water_level_m": 104.85}]}'
                resp.json.return_value = {
                    "stations": [
                        {
                            "river": "Brahmaputra",
                            "station_name": "Dibrugarh",
                            "water_level_m": 104.85,
                            "trend": "RISING",
                        }
                    ]
                }
            else:
                resp.headers = {"Content-Type": "text/html"}
                resp.text = "<html><head><title>ASDMA Flood Portal</title></head><body>" + ("x" * 120) + "</body></html>"
            return resp

        with patch("axomai.agents.z16_omni.tools.brahmaputra_gauge_feed.requests.get", side_effect=fake_get):
            data = gauge.fetch_gauge_telemetry(target_location="Dibrugarh")

        self.assertEqual(data["source"], "live_portal")
        datetime.fromisoformat(data["fetched_at"])
        self.assertEqual(data["station_name"], "Dibrugarh")
        self.assertEqual(data["water_level_m"], 104.85)
        self.assertEqual(data["flood_status"], "WARNING")
        self.assertEqual(data["cwc_portal_status"], "live_portal")
        self.assertEqual(data["asdma_portal_status"], "live_portal")

    def test_fetch_gauge_baseline_fallback(self) -> None:
        gauge = BrahmaputraGaugeFeed(timeout_seconds=1.0)
        with patch(
            "axomai.agents.z16_omni.tools.brahmaputra_gauge_feed.requests.get",
            side_effect=RuntimeError("CWC/ASDMA unreachable"),
        ):
            data = gauge.fetch_gauge_telemetry(target_location="Guwahati")

        self.assertEqual(data["source"], "baseline_fallback")
        datetime.fromisoformat(data["fetched_at"])
        self.assertEqual(data["river"], "Brahmaputra")
        self.assertIn("Guwahati", data["station_name"])
        self.assertEqual(data["cwc_portal_status"], "baseline_fallback")
        self.assertEqual(data["asdma_portal_status"], "baseline_fallback")
        self.assertEqual(len(data["fallback_errors"]), 2)


class TestMissionVerifierProvenancePinning(unittest.TestCase):
    """Verifies MissionVerifier enforces source-citation & provenance pinning when expected."""

    def setUp(self) -> None:
        self.verifier = MissionVerifier()

    def test_rejects_missing_citations_when_expected(self) -> None:
        output = (
            "Assam industrial policy offers capital subsidy and SGST reimbursement under statutory rules "
            "for eligible manufacturing units across Kamrup and Dibrugarh."
        )
        with patch.object(
            self.verifier.sentinel,
            "audit_response",
            return_value={"sanitized_answer": output, "grounding_score": 95.0, "verification_audit": {}},
        ):
            res = self.verifier.verify_milestone(
                output=output,
                milestone_title="Assam Policy & Tender Audit",
                milestone_objective="Cite official portals and provenance",
                target_agent="z11_pragati",
            )

        self.assertFalse(res.passed)
        self.assertIn("source_provenance_pinned", res.missing_criteria)
        self.assertIn("source_provenance_pinned", res.feedback)

    def test_passes_with_explicit_citation_and_provenance_pin(self) -> None:
        output = (
            "### Assam & CPPP Sovereign Procurement Dossier\n\n"
            "- **Statutory Policy:** Under Industrial Policy Act clause 4, units qualify for capital subsidy.\n"
            "- **Source:** https://assamtenders.gov.in/nicgep/app (`source=live_portal`, `fetched_at=2026-12-27T17:00:00+00:00`)\n"
        )
        with patch.object(
            self.verifier.sentinel,
            "audit_response",
            return_value={"sanitized_answer": output, "grounding_score": 95.0, "verification_audit": {}},
        ):
            res = self.verifier.verify_milestone(
                output=output,
                milestone_title="Assam Policy & Tender Audit",
                milestone_objective="Cite official portals and provenance",
                target_agent="z11",
            )

        self.assertTrue(res.passed)
        self.assertIn("source_provenance_pinned", res.criteria_met)
        self.assertTrue(any("assamtenders.gov.in" in pin for pin in res.provenance_pins))

    def test_does_not_require_citations_when_explicitly_disabled(self) -> None:
        output = (
            "Enterprise quarterly financial summary: Revenue is 120 Crore with EBITDA margin 18.5% "
            "and projected IRR 16.2% across Q1-Q4 operations."
        )
        with patch.object(
            self.verifier.sentinel,
            "audit_response",
            return_value={"sanitized_answer": output, "grounding_score": 92.0, "verification_audit": {}},
        ):
            res = self.verifier.verify_milestone(
                output=output,
                milestone_title="Internal Financial Summary",
                milestone_objective="Compute EBITDA and IRR",
                target_agent="z3",
                require_citations=False,
            )

        self.assertTrue(res.passed)
        self.assertNotIn("source_provenance_pinned", res.missing_criteria)


if __name__ == "__main__":
    unittest.main()
