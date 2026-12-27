import asyncio
import logging
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from axomai.agents.cross_swarm_loop import CrossSwarmLoopEngine
from axomai.agents.mission_control.artifact_store import MissionArtifactStore
from axomai.agents.mission_control.planner import MissionPlanner
from axomai.agents.mission_control.verifier import MissionVerifier
from axomai.agents.y3_sanjeevani.agent import Y3SanjeevaniAgent
from axomai.agents.y4_vishwakarma.agent import Y4VishwakarmaAgent
from axomai.agents.z1_alpha.tools.pdf_reader import PDFReaderTool
from axomai.agents.z4_nexus.tools.time_travel_sandbox import TimeTravelSandbox
from axomai.agents.z5_chronos.tools.task_scheduler import TaskScheduler
from axomai.agents.z6_hermes.tools.voice_processor import VoiceProcessor
from axomai.agents.z7_visionary.agent import Z7VisionaryAgent
from axomai.agents.z9_cortex.agent import Z9CortexAgent
from axomai.agents.z10_matrix.agent import Z10MatrixAgent
from axomai.agents.z11_pragati.agent import Z11PragatiAgent
from axomai.agents.z12_athena.agent import Z12AthenaAgent
from axomai.agents.z15_sovereign.agent import Z15SovereignAgent
from axomai.agents.z15_sovereign.tools.cert_in_incident_reporter import CertInIncidentReporter
from axomai.agents.z17_apex_global.agent import Z17ApexGlobalAgent
from axomai.agents.z18_vanguard.agent import Z18VanguardAgent
from axomai.core.vision import VisionEngine
from axomai.proactive.goal_generator import GoalGenerator
from axomai.proactive.heartbeat_daemon import HeartbeatDaemon
from axomai.proactive.perception_radar import PerceptionRadar
from axomai.swarm_hive.agent_spawner import AgentSpawner
from axomai.swarm_hive.micro_swarm_commander import MicroSwarmCommander
from axomai.swarm_hive.swarm_consensus import SwarmConsensus
from axomai.syndicates.infrastructure_syndicate import InfrastructureEnergyShield
from axomai.syndicates.institutional_syndicate import InstitutionalSyndicate
from axomai.syndicates.revenue_syndicate import CommercialRevenueSyndicate


class TestPhase21BugFixes(unittest.TestCase):
    """Verifies Part 1 fixes across agents, core/vision, and .dockerignore."""

    def test_voice_processor_safe_inside_running_event_loop_and_logs_errors(self) -> None:
        vp = VoiceProcessor()

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str = "") -> None:
                self.text = text
                self.voice = voice

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3fake_mp3_payload")

        fake_edge_tts = types.SimpleNamespace(Communicate=_FakeCommunicate)

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("axomai.agents.z6_hermes.tools.voice_processor.AUDIO_OUTPUT_DIR", Path(tmpdir)):
                with patch.dict(sys.modules, {"edge_tts": fake_edge_tts}):
                    async def _run_inside_loop() -> str | None:
                        return vp.synthesize_audio_file("Namaste AxomAI", "en-IN")

                    result = asyncio.run(_run_inside_loop())
                    self.assertIsNotNone(result)
                    self.assertTrue((Path(tmpdir) / result).exists())

        class _FailingCommunicate:
            def __init__(self, text: str, voice: str = "") -> None:
                pass

            async def save(self, out_path: str) -> None:
                raise RuntimeError("tts synthesis failed")

        failing_edge_tts = types.SimpleNamespace(Communicate=_FailingCommunicate)
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("axomai.agents.z6_hermes.tools.voice_processor.AUDIO_OUTPUT_DIR", Path(tmpdir)):
                with patch.dict(sys.modules, {"edge_tts": failing_edge_tts}):
                    with self.assertLogs("axomai.agents.z6_hermes.tools.voice_processor", level="WARNING") as cm:
                        res = vp.synthesize_audio_file("Failing audio test", "en-IN")
                        self.assertIsNone(res)
                    self.assertTrue(any("Audio synthesis failed" in msg for msg in cm.output))

    def test_task_scheduler_acquires_lock_and_handles_concurrent_access(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            jobs_file = Path(tmpdir) / "chronos_jobs.json"
            with patch.object(TaskScheduler, "__init__", lambda self: None):
                sched = TaskScheduler()
                sched.jobs_file = jobs_file
                sched._stop_event = threading.Event()
                sched._daemon_thread = None
                sched._lock = threading.RLock()
                sched._active_runs = {}
                sched._executor = None
                sched._init_default_jobs()

                called = []
                sched.set_executor(lambda job: f"ok:{job['job_id']}")
                self.assertIsNotNone(sched._executor)

                def _worker(idx: int) -> None:
                    job = sched.add_job(
                        title=f"Job {idx}",
                        schedule_human="Every hour",
                        target_agent="Z3 Echo",
                        action="Audit",
                        cron_expression="0 * * * *",
                    )
                    called.append(job["job_id"])
                    _ = sched.list_jobs()

                threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

                self.assertEqual(len(called), 4)
                all_jobs = sched.list_jobs()
                self.assertEqual(len(all_jobs), 7)

    def test_cert_in_reporter_no_hardcoded_dummy_iocs(self) -> None:
        reporter = CertInIncidentReporter()
        dossier = reporter.generate_statutory_incident_dossier(
            incident_type="Unauthorized access",
            affected_system_name="auth-gateway-01",
            threat_vector="Credential stuffing",
        )
        sec3 = dossier["section_3_technical_indicators"]
        self.assertEqual(sec3["affected_ip_addresses"], [])
        self.assertEqual(sec3["indicators_of_compromise"], [])
        self.assertEqual(sec3["ioc_status"], "NOT_PROVIDED_PENDING_FORENSICS")
        self.assertEqual(sec3["affected_ips_status"], "NOT_PROVIDED_PENDING_TRIAGE")
        serialized = str(dossier)
        for forbidden in ("185.220.101.45", "AxomAI_Trap_Mutex_99", "10.14.20.11"):
            self.assertNotIn(forbidden, serialized)

    def test_cross_swarm_loop_context_overrides_and_baseline_tagging(self) -> None:
        engine = CrossSwarmLoopEngine()
        outcome = engine.execute_swarm_loop(
            event_trigger="Flood alert in Assam corridor",
            context_overrides={
                "origin": "Guwahati",
                "destination": "Siliguri",
                "spot_fx": 87.25,
                "mc_iterations": 200,
            },
        )
        self.assertEqual(outcome["swarm_status"], "MISSION_AUTONOMOUSLY_RESOLVED")
        self.assertEqual(outcome["parsed_parameters"]["origin"], "Guwahati")
        self.assertEqual(outcome["parsed_parameters"]["destination"], "Siliguri")
        self.assertEqual(outcome["parsed_parameters"]["spot_fx"], 87.25)
        self.assertEqual(outcome["assumption_provenance"]["origin"], "context_override")
        self.assertEqual(outcome["assumption_provenance"]["spot_fx"], "context_override")
        self.assertEqual(outcome["assumption_mode"], "MIXED_BASELINE_DEFAULTS")
        self.assertIn("cargo_tons", outcome["baseline_defaults_used"])

    def test_vision_encode_image_guards_oserror(self) -> None:
        ve = VisionEngine()
        with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
            with patch("builtins.open", side_effect=PermissionError("access denied")):
                with self.assertRaises(OSError) as ctx:
                    ve.encode_image(tmp.name)
                self.assertIn("Unable to read image file", str(ctx.exception))

    def test_silent_except_blocks_log_warnings(self) -> None:
        # 1. MissionPlanner LLM fallback logs warning
        planner = MissionPlanner()
        with patch("axomai.agents.mission_control.planner.llm_brain") as mock_brain:
            mock_brain.is_available = True
            mock_brain.generate.side_effect = RuntimeError("llm down")
            with self.assertLogs("axomai.agents.mission_control.planner", level="WARNING") as cm:
                plan = planner.plan_mission("Build custom compliance workflow")
                self.assertGreater(plan.total_steps, 0)
            self.assertTrue(any("LLM mission decomposition failed" in m for m in cm.output))

        # 2. MissionArtifactStore DB failure logs warning
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            store = MissionArtifactStore(db_path=Path(tmpdir) / "test_artifacts.db")
            with patch.object(store, "_get_connection", side_effect=RuntimeError("db locked")):
                with self.assertLogs("axomai.agents.mission_control.artifact_store", level="WARNING") as cm:
                    _ = store.get_stats()
                self.assertTrue(any("Failed to query mission artifact stats" in m for m in cm.output))

        # 3. MissionVerifier epistemic grounding logs warning
        verifier = MissionVerifier()
        with patch("axomai.memory.semantic_graph_memory.semantic_graph_memory.search_knowledge", side_effect=RuntimeError("graph error")):
            with self.assertLogs("axomai.agents.mission_control.verifier", level="WARNING") as cm:
                ok, _ = verifier._verify_epistemic_grounding("Enterprise revenue forecast validation")
                self.assertTrue(ok)
            self.assertTrue(any("Epistemic grounding check failed" in m for m in cm.output))

        # 4. TimeTravelSandbox rollback failure logs warning
        sandbox = TimeTravelSandbox()
        sandbox._snapshots["chk_test"] = {
            "snapshot_id": "chk_test",
            "state_hash": "abc",
            "file_data": {"/nonexistent/dir/file.txt": "hello"},
        }
        with patch.object(Path, "write_text", side_effect=OSError("disk readonly")):
            with self.assertLogs("axomai.agents.z4_nexus.tools.time_travel_sandbox", level="WARNING") as cm:
                res = sandbox.rollback("chk_test")
                self.assertEqual(res["restored_files"], 0)
            self.assertTrue(any("Failed to rollback file" in m for m in cm.output))

        # 5. PDFReaderTool pdfplumber failure logs warning
        pdf_tool = PDFReaderTool()
        fake_page = MagicMock()
        fake_page.get_text.side_effect = lambda mode="text": "Sample text" if mode == "text" else []
        fake_page.get_images.return_value = []
        fake_doc = MagicMock()
        fake_doc.__len__.return_value = 1
        fake_doc.__getitem__.return_value = fake_page
        fake_doc.metadata = {}
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "sample.pdf"
            pdf_path.write_bytes(b"%PDF-1.4\n")
            with patch("axomai.agents.z1_alpha.tools.pdf_reader.fitz.open", return_value=fake_doc):
                with patch("axomai.agents.z1_alpha.tools.pdf_reader.pdfplumber.open", side_effect=RuntimeError("plumber err")):
                    with self.assertLogs("axomai.agents.z1_alpha.tools.pdf_reader", level="WARNING") as cm:
                        udm = pdf_tool.parse(pdf_path)
                        self.assertEqual(udm.page_count, 1)
                    self.assertTrue(any("Failed to open PDF with pdfplumber" in m for m in cm.output))

    def test_dockerignore_exists_with_essential_exclusions(self) -> None:
        dockerignore_path = Path(__file__).resolve().parents[1] / ".dockerignore"
        self.assertTrue(dockerignore_path.exists())
        content = dockerignore_path.read_text(encoding="utf-8")
        for pattern in (".git/", ".venv/", ".env", "storage/", "tests/", "__pycache__/"):
            self.assertIn(pattern, content)


class TestUntestedAgentsSmoke(unittest.TestCase):
    """Smoke tests for y3, y4, z7, z9, z10, z11, z12, z15, z17, z18."""

    def test_agent_instantiation_and_metadata(self) -> None:
        agents = [
            Y3SanjeevaniAgent(),
            Y4VishwakarmaAgent(),
            Z7VisionaryAgent(),
            Z9CortexAgent(),
            Z10MatrixAgent(),
            Z11PragatiAgent(),
            Z12AthenaAgent(),
            Z15SovereignAgent(),
            Z17ApexGlobalAgent(),
            Z18VanguardAgent(),
        ]
        for agent in agents:
            self.assertTrue(getattr(agent, "name", None), f"{agent.__class__.__name__} missing name")
            self.assertTrue(getattr(agent, "role", None), f"{agent.__class__.__name__} missing role")

    def test_agent_streams_emit_expected_events(self) -> None:
        y3_events = list(Y3SanjeevaniAgent().healthcare_stream("Audit vaccine cold chain temperature excursion"))
        self.assertTrue(any(e.get("type") == "final" for e in y3_events))

        y4_events = list(Y4VishwakarmaAgent().infra_stream("Evaluate FIDIC delay and seismic embankment safety"))
        self.assertTrue(any(e.get("type") == "final" for e in y4_events))

        z11_events = list(Z11PragatiAgent().policy_stream("Find MSME and industrial subsidy schemes in Assam"))
        self.assertTrue(any(e.get("type") in ("final", "done") for e in z11_events))

        z12_events = list(Z12AthenaAgent().hr_stream("Calculate CTC payroll breakdown for 1200000 INR"))
        self.assertTrue(any(e.get("type") in ("final", "done") for e in z12_events))


class TestProactiveSwarmHiveAndSyndicates(unittest.TestCase):
    """Unit and smoke tests for proactive, swarm_hive, and syndicates packages."""

    def test_proactive_components(self) -> None:
        radar = PerceptionRadar()
        telemetry = radar.check_network_telemetry()
        self.assertIn("online", telemetry)

        gen = GoalGenerator()
        goals = gen.evaluate_signals_and_generate_goals([
            {
                "category": "SECURITY_THREAT",
                "severity": "HIGH",
                "summary": "Unusual outbound traffic spike",
                "source": "unit_test",
            }
        ])
        self.assertIsInstance(goals, list)
        self.assertGreaterEqual(len(goals), 1)

        hb = HeartbeatDaemon()
        telem = hb.get_heartbeat_telemetry()
        self.assertIn("daemon_running", telem)
        with patch("axomai.proactive.perception_radar.perception_radar.scan_environment", return_value=[]):
            pulse = hb.trigger_pulse()
        self.assertIn("pulse_index", pulse)
        self.assertFalse(hb.is_running())

    def test_swarm_hive_components(self) -> None:
        spawner = AgentSpawner()
        spawned = spawner.spawn_swarm_cluster(["z10_logistics", "z15_cyber"])
        self.assertEqual(len(spawned), 2)
        self.assertEqual(spawner.get_spawner_telemetry()["currently_active_clones"], 2)
        spawner.decommission_clones([c.clone_id for c in spawned], preserve_to_memory=False)
        self.assertEqual(spawner.get_spawner_telemetry()["currently_active_clones"], 0)

        commander = MicroSwarmCommander()
        campaign = commander.dispatch_micro_swarm_army(
            "Evaluate regional vendor quotes",
            target_slices=[
                {"domain": "logistics", "target": "Guwahati"},
                {"domain": "finance", "target": "USDINR"},
            ],
        )
        self.assertIn("mission_title", campaign)

        consensus = SwarmConsensus()
        result = consensus.execute_swarm_mission(["z10_logistics", "z14_fx"], "Assess quarterly liquidity risk")
        self.assertIn("consensus_score", result)
        self.assertEqual(result["status"], "SWARM_CONSENSUS_REACHED_AND_DECOMMISSIONED")

    def test_syndicates_components(self) -> None:
        infra = InfrastructureEnergyShield()
        infra_res = infra.execute_shield_analysis("Assam NH-27 highway bridge")
        self.assertIn("syndicate", infra_res)

        inst = InstitutionalSyndicate()
        inst_res = inst.execute_institutional_diligence("ACME Logistics Ltd", 500.0)
        self.assertIn("syndicate", inst_res)

        rev = CommercialRevenueSyndicate()
        rev_res = rev.execute_farm_to_export_pipeline("Assam Orthodox Tea")
        self.assertIn("syndicate", rev_res)


if __name__ == "__main__":
    unittest.main()
