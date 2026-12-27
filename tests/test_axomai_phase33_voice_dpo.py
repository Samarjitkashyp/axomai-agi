"""Phase 33 tests: Bhashini Assamese/Bodo voice hooks and DPO/SFT trainer prep."""

import base64
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from axomai.agents.z6_hermes.tools.voice_processor import VoiceProcessor
from axomai.learning.dpo_trainer_prep import DPOTrainerPrep, dpo_trainer_prep
from axomai.learning.trajectory_collector import TrajectoryCollector


class TestPhase33VoiceBhashini(unittest.TestCase):
    """Tests Bhashini/AI4Bharat Assamese (as-IN) and Bodo (brx-IN) TTS/ASR and honest fallback."""

    def test_honest_edge_tts_fallback_when_bhashini_creds_absent(self) -> None:
        vp = VoiceProcessor()

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str = "") -> None:
                self.text = text
                self.voice = voice

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3fake_edge_tts")

        fake_edge_tts = types.SimpleNamespace(Communicate=_FakeCommunicate)

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"BHASHINI_API_KEY": "", "BHASHINI_USER_ID": ""}, clear=False):
                with patch("axomai.agents.z6_hermes.tools.voice_processor.AUDIO_OUTPUT_DIR", Path(tmpdir)):
                    with patch.dict(sys.modules, {"edge_tts": fake_edge_tts}):
                        res_as = vp.prepare_speech_script("নমস্কাৰ অসম", language="as", synthesize_audio=True)
                        res_brx = vp.prepare_speech_script("खुलुमबाय बर'", language="brx", synthesize_audio=True)

        self.assertEqual(res_as["language_code"], "as-IN")
        self.assertFalse(res_as["bhashini_configured"])
        self.assertTrue(res_as["fallback_used"])
        self.assertEqual(res_as["tts_provider"], "edge-tts")
        self.assertEqual(res_as["audio_status"], "AUDIO_MP3_READY")

        self.assertEqual(res_brx["language_code"], "brx-IN")
        self.assertFalse(res_brx["bhashini_configured"])
        self.assertTrue(res_brx["fallback_used"])
        self.assertEqual(res_brx["tts_provider"], "edge-tts")
        self.assertEqual(res_brx["audio_status"], "AUDIO_MP3_READY")

    def test_bhashini_native_tts_used_when_creds_present(self) -> None:
        vp = VoiceProcessor()
        audio_b64 = base64.b64encode(b"RIFFfake_bhashini_wav").decode("ascii")
        fake_resp = {"pipelineResponse": [{"audio": [{"audioContent": audio_b64}]}]}

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(
                os.environ,
                {"BHASHINI_API_KEY": "test-bhashini-key", "BHASHINI_USER_ID": "test-user-id"},
                clear=False,
            ):
                with patch("axomai.agents.z6_hermes.tools.voice_processor.AUDIO_OUTPUT_DIR", Path(tmpdir)):
                    with patch.object(vp, "_post_bhashini_pipeline", return_value=fake_resp) as mock_post:
                        res = vp.prepare_speech_script("অসমীয়া কণ্ঠস্বৰ পৰীক্ষা", language="as", synthesize_audio=True)
                        self.assertEqual(mock_post.call_count, 1)
                        sent_payload = mock_post.call_args[0][0]
                        self.assertEqual(sent_payload["pipelineTasks"][0]["config"]["language"]["sourceLanguage"], "as")

                        self.assertTrue(res["bhashini_configured"])
                        self.assertFalse(res["fallback_used"])
                        self.assertEqual(res["tts_provider"], "bhashini")
                        self.assertEqual(res["audio_status"], "AUDIO_MP3_READY")
                        filename = res["audio_url"].rsplit("/", 1)[-1]
                        self.assertTrue((Path(tmpdir) / filename).exists())

    def test_bhashini_tts_failure_falls_back_to_edge_tts(self) -> None:
        vp = VoiceProcessor()

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str = "") -> None:
                pass

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3fallback_edge_tts")

        fake_edge_tts = types.SimpleNamespace(Communicate=_FakeCommunicate)

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(
                os.environ,
                {"BHASHINI_API_KEY": "test-bhashini-key", "BHASHINI_USER_ID": "test-user-id"},
                clear=False,
            ):
                with patch("axomai.agents.z6_hermes.tools.voice_processor.AUDIO_OUTPUT_DIR", Path(tmpdir)):
                    with patch.object(vp, "_post_bhashini_pipeline", side_effect=RuntimeError("timeout")):
                        with patch.dict(sys.modules, {"edge_tts": fake_edge_tts}):
                            res = vp.prepare_speech_script("Bodo fallback test", language="brx", synthesize_audio=True)

        self.assertTrue(res["bhashini_configured"])
        self.assertTrue(res["fallback_used"])
        self.assertEqual(res["tts_provider"], "edge-tts")
        self.assertEqual(res["audio_status"], "AUDIO_MP3_READY")

    def test_bhashini_asr_honest_missing_creds_and_success(self) -> None:
        vp = VoiceProcessor()

        with patch.dict(os.environ, {"BHASHINI_API_KEY": "", "BHASHINI_USER_ID": ""}, clear=False):
            missing = vp.transcribe_audio(b"RIFF1234", language="as-IN")
            self.assertFalse(missing["success"])
            self.assertIsNone(missing["transcript"])
            self.assertEqual(missing["status"], "CREDENTIALS_MISSING")
            self.assertFalse(vp.get_capabilities()["asr_available"])

        with patch.dict(
            os.environ,
            {"BHASHINI_API_KEY": "test-key", "BHASHINI_USER_ID": "test-user"},
            clear=False,
        ):
            empty = vp.transcribe_audio(b"", language="brx-IN")
            self.assertFalse(empty["success"])
            self.assertEqual(empty["status"], "EMPTY_AUDIO")

            fake_asr_resp = {"pipelineResponse": [{"output": [{"source": "खुलुमबाय"}]}]}
            with patch.object(vp, "_post_bhashini_pipeline", return_value=fake_asr_resp) as mock_post:
                ok = vp.transcribe_audio(b"RIFFaudio", language="brx")
                sent_payload = mock_post.call_args[0][0]
                self.assertEqual(sent_payload["pipelineTasks"][0]["config"]["language"]["sourceLanguage"], "brx")
                self.assertTrue(ok["success"])
                self.assertEqual(ok["language_code"], "brx-IN")
                self.assertEqual(ok["transcript"], "खुलुमबाय")
                self.assertEqual(ok["status"], "TRANSCRIBED")


class TestPhase33DPOTrainerPrep(unittest.TestCase):
    """Tests TrajectoryCollector mining into DPO pairs, SFT records, and readiness metrics."""

    def test_singleton_exists(self) -> None:
        self.assertIsInstance(dpo_trainer_prep, DPOTrainerPrep)

    def test_mine_datasets_and_readiness(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_dir = Path(tmp)
            traj_path = tmp_dir / "training_trajectories.jsonl"
            dpo_path = tmp_dir / "dpo_pairs.jsonl"
            sft_path = tmp_dir / "sft_dataset.jsonl"

            tc = TrajectoryCollector(path=traj_path)
            tc.record_trajectory(
                prompt="Summarize Assam solar subsidy",
                chosen_response="Verified MNRE PM Surya Ghar subsidy details.",
                rejected_response="Unverified guess about subsidy.",
                agent_id="y2",
                verified=True,
                reward=0.95,
            )
            # Two trajectories for the same prompt with different rewards -> implicit DPO pair
            tc.record_trajectory(
                prompt="Check tea auction price",
                chosen_response="Guwahati Tea Auction average is 245 INR/kg.",
                agent_id="z13",
                verified=True,
                reward=0.9,
            )
            tc.record_trajectory(
                prompt="Check tea auction price",
                chosen_response="Maybe around 100 INR/kg.",
                agent_id="z13",
                verified=False,
                reward=0.2,
            )
            # Append a malformed line to ensure graceful skipping
            with open(traj_path, "a", encoding="utf-8") as f:
                f.write("{bad json line\n")

            self.assertEqual(len(tc.read_trajectories()), 3)
            self.assertEqual(len(tc.read_trajectories(verified_only=True)), 2)

            prep = DPOTrainerPrep(
                trajectories_path=traj_path,
                dpo_output_path=dpo_path,
                sft_output_path=sft_path,
                min_dpo_pairs_ready=2,
                min_sft_records_ready=3,
            )

            pre_readiness = prep.get_training_readiness()
            self.assertEqual(pre_readiness["status"], "NEEDS_MINING")
            self.assertFalse(pre_readiness["ready_for_training"])

            summary = prep.mine_datasets()
            self.assertEqual(summary["status"], "MINED")
            self.assertEqual(summary["skipped_malformed"], 1)
            self.assertEqual(summary["explicit_dpo_pairs"], 1)
            self.assertEqual(summary["implicit_dpo_pairs"], 1)
            self.assertEqual(summary["dpo_pairs_written"], 2)
            self.assertEqual(summary["sft_records_written"], 3)

            dpo_rows = [json.loads(line) for line in dpo_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            sft_rows = [json.loads(line) for line in sft_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(dpo_rows), 2)
            self.assertEqual(len(sft_rows), 3)
            self.assertIn("messages", sft_rows[0])
            self.assertEqual(sft_rows[0]["messages"][0]["role"], "user")

            post_readiness = prep.get_training_readiness()
            self.assertEqual(post_readiness["status"], "READY")
            self.assertTrue(post_readiness["ready_for_training"])
            self.assertTrue(post_readiness["dpo_ready"])
            self.assertTrue(post_readiness["sft_ready"])
            self.assertEqual(post_readiness["dpo_progress_pct"], 100.0)
            self.assertEqual(post_readiness["sft_progress_pct"], 100.0)

    def test_mine_datasets_missing_source(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_dir = Path(tmp)
            prep = DPOTrainerPrep(
                trajectories_path=tmp_dir / "missing.jsonl",
                dpo_output_path=tmp_dir / "dpo.jsonl",
                sft_output_path=tmp_dir / "sft.jsonl",
            )
            res = prep.mine_datasets()
            self.assertEqual(res["status"], "NO_SOURCE_DATA")
            readiness = prep.get_training_readiness()
            self.assertEqual(readiness["status"], "COLLECTING")
            self.assertFalse(readiness["ready_for_training"])


if __name__ == "__main__":
    unittest.main()
