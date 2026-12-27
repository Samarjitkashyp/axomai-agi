import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from axomai.core.sandbox_runner import _build_docker_command, run_sandboxed_python


class TestAxomAIPhase20DockerSandbox(unittest.TestCase):
    def test_docker_command_enforces_hardened_isolation_flags(self) -> None:
        cmd = _build_docker_command("python:3.11-slim")
        for flag in (
            "--rm",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=256m",
            "--cpus=0.5",
            "--pids-limit=32",
            "--user=65534:65534",
        ):
            self.assertIn(flag, cmd)

    def test_docker_mode_runs_container_and_fails_closed_when_missing(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_SANDBOX_MODE": "docker"}, clear=False):
            with patch("axomai.core.sandbox_runner.shutil.which", return_value=None):
                missing = run_sandboxed_python("def f(x):\n return x", "f", [{"x": 1}])
                self.assertFalse(missing["success"])
                self.assertIn("Docker binary not found", missing["error"])

            fake_proc = SimpleNamespace(
                returncode=0,
                stdout='{"success": true, "outputs": [42], "latencies_ms": [1.0]}',
                stderr="",
            )
            with patch("axomai.core.sandbox_runner.shutil.which", return_value="/usr/bin/docker"):
                with patch("axomai.core.sandbox_runner.subprocess.run", return_value=fake_proc) as mock_run:
                    ok = run_sandboxed_python("def f(x):\n return x + 1", "f", [{"x": 41}])
                    self.assertTrue(ok["success"])
                    self.assertEqual(ok["sandbox_backend"], "docker")
                    self.assertEqual(ok["outputs"], [42])
                    self.assertIn("--network=none", mock_run.call_args[0][0])

    def test_auto_mode_falls_back_to_subprocess_when_no_docker(self) -> None:
        with patch.dict(os.environ, {"AXOMAI_SANDBOX_MODE": "auto"}, clear=False):
            with patch("axomai.core.sandbox_runner.shutil.which", return_value=None):
                res = run_sandboxed_python("def f(x):\n return x * 2", "f", [{"x": 7}])
                self.assertTrue(res["success"])
                self.assertEqual(res["sandbox_backend"], "subprocess")
                self.assertEqual(res["outputs"], [14])


if __name__ == "__main__":
    unittest.main()
