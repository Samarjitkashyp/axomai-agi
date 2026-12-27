"""Phase 23 unit tests for Assam/NE linguistic resonance, ontology tags, and mandi world-model sync."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from axomai.agents.z13_quantum.tools.mandi_tracker import (
    MandiTracker,
    sync_regional_telemetry_to_world_model,
)
from axomai.cognition.cognitive_intent_profiler import cognitive_intent_profiler
from axomai.cognition.world_model import WorldModel


class TestAxomAIPhase23AssamMoat(unittest.TestCase):
    """Verifies Romanized Assamese, Hinglish, Assam/NE ontology tags, and Mandi -> WorldModel sync."""

    def test_romanized_assamese_and_hinglish_and_unicode_detection(self) -> None:
        ro_as = cognitive_intent_profiler.profile_query(
            "mur kheti karone guwahati cha batori kiba taka ase ne"
        )
        self.assertEqual(ro_as.language, "romanized_assamese")
        self.assertIn("Romanized Assamese", ro_as.language_prompt_directive)

        ro_as_short = cognitive_intent_profiler.profile_query("brahmaputra batori")
        self.assertEqual(ro_as_short.language, "romanized_assamese")

        hinglish = cognitive_intent_profiler.profile_query(
            "mujhe batao kya stack use karna chahiye"
        )
        self.assertEqual(hinglish.language, "hinglish")

        uni_as = cognitive_intent_profiler.profile_query("অসমৰ চাহ খেতিৰ বতৰ কেনেকুৱা?")
        self.assertEqual(uni_as.language, "assamese_bengali")
        self.assertIn("Assamese", uni_as.language_prompt_directive)

        uni_hi = cognitive_intent_profiler.profile_query("गुवाहाटी चाय नीलामी का भाव क्या है?")
        self.assertEqual(uni_hi.language, "hindi")

        en_assam = cognitive_intent_profiler.profile_query(
            "Analyze the quarterly revenue performance of Assam tea estates"
        )
        self.assertEqual(en_assam.language, "english")

    def test_assam_ne_domain_ontology_tags(self) -> None:
        cases = [
            ("Check GTAC tea auction CTC and orthodox prices", "GTAC_TEA_AUCTIONS"),
            ("Plan barge cargo along Brahmaputra NW-2 Pandu to Jogighopa", "BRAHMAPUTRA_NW2"),
            ("Calculate APDCL solar open-access wheeling tariff under AERC", "APDCL_SOLAR_OPEN_ACCESS"),
            ("Verify IS-7894 flood geotech embankment slope stability", "IS_7894_FLOOD_GEOTECH"),
            ("Model Siliguri Corridor multimodal supply resilience", "SILIGURI_CORRIDOR"),
        ]
        for query, expected_tag in cases:
            with self.subTest(expected_tag=expected_tag):
                profile = cognitive_intent_profiler.profile_query(query)
                self.assertIn(expected_tag, profile.domain_ontology_tags)
                self.assertTrue(len(profile.domain_invariants) >= 1)

        # Standalone strategic query should route to assam_ne_strategic
        apdcl_profile = cognitive_intent_profiler.profile_query(
            "APDCL solar open-access captive plant compliance"
        )
        self.assertEqual(apdcl_profile.domain, "assam_ne_strategic")

        # Logistics + NW-2 query should retain logistics domain AND include BRAHMAPUTRA_NW2 tag
        nw2_freight = cognitive_intent_profiler.profile_query(
            "Optimize freight corridor on Brahmaputra NW-2"
        )
        self.assertEqual(nw2_freight.domain, "logistics")
        self.assertIn("BRAHMAPUTRA_NW2", nw2_freight.domain_ontology_tags)

    def test_sync_regional_telemetry_to_world_model_offline_benchmarks(self) -> None:
        tracker = MandiTracker()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wm = WorldModel(db_path=Path(tmp) / "world_model.db")
            res = tracker.sync_regional_telemetry_to_world_model(
                query="assam tea",
                include_live=False,
                target_world_model=wm,
            )

            self.assertEqual(res["status"], "SYNCED")
            self.assertGreaterEqual(res["samples_recorded"], 2)
            self.assertEqual(res["live_samples"], 0)
            self.assertGreaterEqual(res["benchmark_samples"], 2)
            self.assertIn("mandi_assam_gtac_ctc_orthodox_tea_price", wm.metric_trajectories)
            sample = wm.metric_trajectories["mandi_assam_gtac_ctc_orthodox_tea_price"][-1]
            self.assertEqual(sample["value"], 255.0)
            self.assertEqual(sample["source_ref"], "Z13_MANDI_BENCHMARK")

    def test_sync_regional_telemetry_to_world_model_with_live_mock(self) -> None:
        tracker = MandiTracker()
        mock_live = [
            {
                "commodity": "Assam Tea",
                "market": "Guwahati, Kamrup, Assam",
                "wholesale_price_inr": 268.5,
                "unit": "per kg (Agmarknet modal/100)",
                "arrival_date": "27/12/2026",
                "source": "AGMARKNET_LIVE",
            }
        ]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wm = WorldModel(db_path=Path(tmp) / "world_model.db")
            with (
                patch.object(tracker, "fetch_agmarknet_mandi_quote", return_value=mock_live),
                patch.object(tracker, "fetch_live_commodity_quote", return_value=None),
            ):
                res = tracker.sync_regional_telemetry_to_world_model(
                    query="assam tea",
                    include_live=True,
                    target_world_model=wm,
                )

            self.assertEqual(res["status"], "SYNCED")
            self.assertEqual(res["live_samples"], 1)
            self.assertIn("mandi_assam_tea_price", wm.metric_trajectories)
            live_sample = wm.metric_trajectories["mandi_assam_tea_price"][-1]
            self.assertEqual(live_sample["value"], 268.5)
            self.assertEqual(live_sample["source_ref"], "AGMARKNET_LIVE")
            self.assertEqual(live_sample["uncertainty"], 0.02)

    def test_module_level_sync_helper_and_error_resilience(self) -> None:
        bad_wm = MagicMock()
        bad_wm.record_metric_sample.side_effect = RuntimeError("sqlite busy")
        with self.assertLogs("axomai.agents.z13_quantum.tools.mandi_tracker", level="WARNING") as cm:
            res = sync_regional_telemetry_to_world_model(
                query="assam tea",
                include_live=False,
                target_world_model=bad_wm,
            )
        self.assertEqual(res["status"], "SYNCED")
        self.assertEqual(res["samples_recorded"], 0)
        self.assertTrue(any("sqlite busy" in msg for msg in cm.output))


if __name__ == "__main__":
    unittest.main()
