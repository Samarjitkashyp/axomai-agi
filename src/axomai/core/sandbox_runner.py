"""Isolated Docker / subprocess Python sandbox for untrusted / synthesized code execution."""

import ast
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List

ALLOWED_MODULES = {"math", "json", "re", "datetime", "typing"}
DANGEROUS_BUILTINS = {
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
    "__builtins__",
}


def validate_python_ast(code: str) -> None:
    """Validates Python source against AST sandbox rules; raises ValueError on violation."""
    tree = ast.parse(code, mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ValueError(f"Disallowed dunder attribute access: '{node.attr}'")
        if isinstance(node, ast.Name) and node.id in DANGEROUS_BUILTINS:
            raise ValueError(f"Disallowed builtin reference: '{node.id}'")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    raise ValueError(f"Disallowed import of module: '{alias.name}'")
        if isinstance(node, ast.ImportFrom):
            if node.level != 0 or not node.module or node.module.split(".")[0] not in ALLOWED_MODULES:
                raise ValueError(f"Disallowed import from module: '{node.module}'")


_SUBPROCESS_HARNESS = """
import json, math, sys, time

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level == 0 and name.split('.')[0] in {'math', 'json', 're', 'datetime', 'typing'}:
        return __import__(name, globals, locals, fromlist, level)
    raise ImportError(f"Import '{name}' restricted")

safe_builtins = {
    '__import__': _safe_import, 'math': math, 'range': range, 'len': len,
    'min': min, 'max': max, 'sum': sum, 'round': round, 'abs': abs,
    'float': float, 'int': int, 'str': str, 'list': list, 'dict': dict,
    'tuple': tuple, 'set': set, 'bool': bool, 'isinstance': isinstance,
    'enumerate': enumerate, 'zip': zip, 'sorted': sorted,
}

payload = json.loads(sys.stdin.read())
scope = {}
exec(payload['code'], {'__builtins__': safe_builtins}, scope)
fn = scope.get(payload['func_name'])
if not callable(fn):
    print(json.dumps({'success': False, 'error': f"Missing callable '{payload['func_name']}'"}))
    sys.exit(0)

outputs = []
latencies = []
for inp in payload['inputs']:
    t0 = time.perf_counter()
    res = fn(**inp)
    latencies.append(round((time.perf_counter() - t0) * 1000.0, 3))
    outputs.append(res)

print(json.dumps({'success': True, 'outputs': outputs, 'latencies_ms': latencies}))
"""


def _docker_image_ready(image: str) -> bool:
    """Returns True only if Docker daemon is reachable and the sandbox image is already present locally."""
    try:
        probe = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        return probe.returncode == 0
    except Exception:
        return False


def _build_docker_command(image: str) -> List[str]:
    """Builds a rootless, network-disabled, read-only Docker command for sandboxed Python execution."""
    return [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=256m",
        "--cpus=0.5",
        "--pids-limit=32",
        "--user=65534:65534",
        image,
        "python",
        "-I",
        "-c",
        _SUBPROCESS_HARNESS,
    ]


def run_sandboxed_python(
    code: str,
    func_name: str,
    inputs: List[Dict[str, Any]],
    timeout_seconds: float = 5.0,
) -> Dict[str, Any]:
    """
    Validates AST and executes Python function inside a hardened Docker container
    (when AXOMAI_SANDBOX_MODE=docker or auto with docker present), or falls back
    to an isolated `-I` subprocess with POSIX resource limits.
    """
    try:
        validate_python_ast(code)
    except (SyntaxError, ValueError) as exc:
        return {"success": False, "error": str(exc), "outputs": [], "latencies_ms": []}

    req_json = json.dumps({"code": code, "func_name": func_name, "inputs": inputs})
    if len(req_json.encode("utf-8")) > 131072:
        return {"success": False, "error": "Sandbox input payload exceeds 128 KB limit", "outputs": [], "latencies_ms": []}

    mode = os.getenv("AXOMAI_SANDBOX_MODE", "auto").strip().lower()
    docker_bin = shutil.which("docker")
    docker_image = os.getenv("AXOMAI_SANDBOX_IMAGE", "python:3.11-slim").strip() or "python:3.11-slim"
    use_docker = (mode == "docker") or (mode == "auto" and bool(docker_bin) and _docker_image_ready(docker_image))

    if mode == "docker" and not docker_bin:
        return {"success": False, "error": "Docker binary not found while AXOMAI_SANDBOX_MODE=docker", "outputs": [], "latencies_ms": []}

    minimal_env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}

    def _apply_posix_limits() -> None:
        try:
            import resource
            cpu_lim = max(1, int(timeout_seconds) + 1)
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_lim, cpu_lim))
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        except Exception as exc:
            sys.stderr.write(f"[sandbox_runner] Warning: failed to apply POSIX rlimits: {exc}\n")

    try:
        if use_docker:
            cmd = _build_docker_command(docker_image)
            run_kwargs: Dict[str, Any] = {
                "input": req_json,
                "capture_output": True,
                "text": True,
                "timeout": timeout_seconds,
                "env": minimal_env,
            }
            backend = "docker"
        else:
            cmd = [sys.executable, "-I", "-c", _SUBPROCESS_HARNESS]
            run_kwargs = {
                "input": req_json,
                "capture_output": True,
                "text": True,
                "timeout": timeout_seconds,
                "env": minimal_env,
            }
            if os.name == "posix":
                run_kwargs["preexec_fn"] = _apply_posix_limits
            backend = "subprocess"

        proc = subprocess.run(cmd, **run_kwargs)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
            return {"success": False, "error": err[:300], "outputs": [], "latencies_ms": [], "sandbox_backend": backend}
        if len(proc.stdout.encode("utf-8")) > 65536:
            return {"success": False, "error": "Sandbox output exceeds 64 KB limit", "outputs": [], "latencies_ms": [], "sandbox_backend": backend}
        parsed = json.loads(proc.stdout.strip())
        if isinstance(parsed, dict):
            parsed["sandbox_backend"] = backend
        return parsed
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"Sandbox execution timed out after {timeout_seconds}s", "outputs": [], "latencies_ms": []}
    except Exception as exc:
        return {"success": False, "error": str(exc), "outputs": [], "latencies_ms": []}
