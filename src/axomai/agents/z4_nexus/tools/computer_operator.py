"""
Z4 Nexus - Autonomous Computer Use & Workspace Operator (Claude 3.5 Sonnet Style).
Inspects workspace environment, audits listening ports, runs package management,
executes builds and test suites, and operates local developer tools autonomously.
"""

import sys
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
from axomai.config import BASE_DIR

class ComputerOperator:
    """Autonomous workspace and host developer operator."""

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = workspace_root or str(BASE_DIR)

    def get_workspace_vitals(self) -> Dict[str, Any]:
        """Audits host runtime environment, disk space, and open dev ports."""
        vitals = {
            "python_executable": sys.executable,
            "node_available": bool(shutil.which("node")),
            "npm_available": bool(shutil.which("npm")),
            "git_available": bool(shutil.which("git")),
            "operating_system": os.name,
            "timestamp": time.time()
        }

        # Check listening developer ports on localhost
        open_ports = []
        for port in [8080, 8000, 3000, 5173, 5000]:
            try:
                import socket
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.15)
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        open_ports.append(port)
            except Exception:
                pass

        vitals["active_dev_ports"] = open_ports
        return vitals

    ALLOWED_COMMANDS = {
        "git": {"status", "log", "branch", "diff", "--version"},
        "python": {"--version", "-m"},
        "python3": {"--version", "-m"},
        "node": {"--version"},
        "npm": {"--version"},
    }
    ALLOWED_PY_MODULES = {"compileall", "py_compile", "unittest"}

    def run_workspace_command(self, command: str, timeout_seconds: int = 25) -> Dict[str, Any]:
        """
        Executes an allowlisted, structured developer command in workspace without invoking a shell.
        Arbitrary shell strings and natural-language commands are strictly rejected.
        """
        import shlex

        raw = (command or "").strip()
        if not raw or any(ch in raw for ch in (";", "&", "|", "`", "$", ">", "<", "\n", "\r")):
            return {
                "success": False,
                "stdout": "",
                "stderr": "Security Guardrail: Shell metacharacters or empty commands are blocked.",
                "exit_code": 403,
            }

        try:
            tokens = shlex.split(raw)
        except ValueError as exc:
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Command parse error: {exc}",
                "exit_code": 400,
            }

        if not tokens:
            return {"success": False, "stdout": "", "stderr": "Empty command", "exit_code": 400}

        if any(".." in tok or tok in ("-c", "--eval", "--exec") for tok in tokens):
            return {
                "success": False,
                "stdout": "",
                "stderr": "Security Guardrail: Unsafe argument or path traversal blocked.",
                "exit_code": 403,
            }

        exe = Path(tokens[0]).name.lower()
        if exe.endswith(".exe"):
            exe = exe[:-4]
        if exe not in self.ALLOWED_COMMANDS:
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Security Guardrail: Executable '{exe}' is not in the workspace allowlist.",
                "exit_code": 403,
            }

        allowed_subs = self.ALLOWED_COMMANDS[exe]
        if allowed_subs:
            if len(tokens) < 2 or tokens[1] not in allowed_subs:
                return {
                    "success": False,
                    "stdout": "",
                    "stderr": f"Security Guardrail: Subcommand for '{exe}' is not allowlisted.",
                    "exit_code": 403,
                }
            if exe in ("python", "python3") and tokens[1] == "-m":
                if len(tokens) < 3 or tokens[2] not in self.ALLOWED_PY_MODULES:
                    return {
                        "success": False,
                        "stdout": "",
                        "stderr": "Security Guardrail: Python -m module is not allowlisted.",
                        "exit_code": 403,
                    }
                tokens[0] = sys.executable
            elif exe in ("python", "python3"):
                tokens[0] = sys.executable

        start_t = time.perf_counter()
        try:
            res = subprocess.run(
                tokens,
                cwd=self.workspace_root,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=False,
            )
            elapsed = round((time.perf_counter() - start_t) * 1000, 2)
            return {
                "success": res.returncode == 0,
                "stdout": res.stdout.strip()[:16000],
                "stderr": res.stderr.strip()[:16000],
                "exit_code": res.returncode,
                "runtime_ms": elapsed,
            }
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "stdout": "",
                "stderr": f"Command timed out after {timeout_seconds}s",
                "exit_code": -1,
                "runtime_ms": timeout_seconds * 1000
            }
        except Exception as e:
            return {
                "success": False,
                "stdout": "",
                "stderr": str(e),
                "exit_code": 1,
                "runtime_ms": 0.0
            }

computer_operator = ComputerOperator()
