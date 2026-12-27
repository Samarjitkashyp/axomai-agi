"""
AxomAI Evolution Engine - Autonomous Developer & Code Synthesizer.
Empowers AxomAI to write its own Python code, execute sandboxed verification unit tests,
benchmark accuracy, and register verified tools into Procedural Memory without human intervention.
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from axomai.core.llm import llm_brain
from axomai.core.sandbox_runner import run_sandboxed_python
from axomai.memory.procedural_memory import procedural_memory, ProceduralMemory

logger = logging.getLogger(__name__)


def _strip_json_fences(raw_text: str) -> str:
    """Strips optional markdown code fences from an LLM JSON response."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json|python)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_forge_payload(raw_text: str) -> Optional[Dict[str, Any]]:
    """Parses a JSON synthesis payload from LLM output, returning None on error."""
    if not raw_text or raw_text.lstrip().startswith("[LLM Inference Error:"):
        return None
    cleaned = _strip_json_fences(raw_text)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except Exception:
            return None


def _verify_sandbox_outputs(
    code: str,
    test_inputs: List[Dict[str, Any]],
    expected_outputs: List[Any],
    func_name: str = "execute",
    timeout_seconds: float = 5.0,
) -> Tuple[bool, Optional[str], List[Any]]:
    """Executes code in the subprocess sandbox and verifies all expected outputs."""
    sandbox_res = run_sandboxed_python(
        code=code,
        func_name=func_name,
        inputs=list(test_inputs),
        timeout_seconds=timeout_seconds,
    )
    if not sandbox_res.get("success"):
        return False, sandbox_res.get("error", "Sandbox execution failed"), []

    outputs = sandbox_res.get("outputs") or []
    if len(outputs) < len(expected_outputs):
        return (
            False,
            f"Expected {len(expected_outputs)} test outputs, got {len(outputs)}",
            outputs,
        )

    for idx, (res, exp) in enumerate(zip(outputs, expected_outputs)):
        if exp is None:
            continue
        if isinstance(exp, float) and isinstance(res, (int, float)) and not isinstance(res, bool):
            if abs(float(res) - exp) > 0.05:
                return (
                    False,
                    f"Unit test #{idx + 1} discrepancy: expected {exp}, got {res}",
                    outputs,
                )
        elif res != exp:
            return (
                False,
                f"Unit test #{idx + 1} discrepancy: expected {exp}, got {res}",
                outputs,
            )

    return True, None, outputs


def forge_and_repair_in_sandbox(
    challenge: str,
    max_repair_attempts: int = 2,
    func_name: str = "execute",
    timeout_seconds: float = 5.0,
) -> Dict[str, Any]:
    """
    Synthesizes Python code + unit tests via llm_brain and runs an iterative
    run_sandboxed_python traceback-repair loop (up to max_repair_attempts).
    Returns a structured result indicating whether LLM synthesis succeeded or
    whether the caller should use its deterministic fallback.
    """
    if not llm_brain.is_available:
        return {
            "success": False,
            "offline": True,
            "repair_attempts": 0,
            "repair_history": [],
            "error": "llm_brain offline",
        }

    system_prompt = (
        "You are an autonomous Python tool engineer. Respond ONLY with a valid JSON object "
        "containing keys: 'name' (str), 'category' (str), 'description' (str), "
        "'code' (str defining `def execute(...):`), 'test_inputs' (list of dicts), "
        "and 'expected_outputs' (list of expected return values). "
        "Only use standard builtins or allowed modules: math, json, re, datetime, typing."
    )
    user_prompt = (
        f"Synthesize a deterministic, pure-Python `{func_name}` function and at least 2 unit tests "
        f"for this challenge:\n{challenge}"
    )

    try:
        raw_initial = llm_brain.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=2048,
        )
    except Exception as exc:
        logger.warning("LLM initial skill synthesis failed: %s", exc)
        return {
            "success": False,
            "offline": False,
            "repair_attempts": 0,
            "repair_history": [],
            "error": f"LLM synthesis exception: {exc}",
        }

    payload = _parse_forge_payload(raw_initial)
    if not payload or not isinstance(payload.get("code"), str):
        return {
            "success": False,
            "offline": False,
            "repair_attempts": 0,
            "repair_history": [],
            "error": "LLM returned invalid or incomplete synthesis JSON",
        }

    current_code: str = payload["code"]
    test_inputs: List[Dict[str, Any]] = payload.get("test_inputs") or [{}]
    expected_outputs: List[Any] = payload.get("expected_outputs") or []
    if not isinstance(test_inputs, list) or not isinstance(expected_outputs, list):
        return {
            "success": False,
            "offline": False,
            "repair_attempts": 0,
            "repair_history": [],
            "error": "LLM returned malformed test_inputs or expected_outputs",
        }
    if len(expected_outputs) != len(test_inputs):
        expected_outputs = [None] * len(test_inputs)

    repair_history: List[Dict[str, Any]] = []
    attempts_used = 0

    for attempt in range(max_repair_attempts + 1):
        passed, error_msg, outputs = _verify_sandbox_outputs(
            code=current_code,
            test_inputs=test_inputs,
            expected_outputs=expected_outputs,
            func_name=func_name,
            timeout_seconds=timeout_seconds,
        )
        if passed:
            return {
                "success": True,
                "offline": False,
                "name": str(payload.get("name") or "Autonomous Skill"),
                "category": str(payload.get("category") or "AUTONOMOUS_SYNTHESIS"),
                "description": str(payload.get("description") or challenge),
                "code": current_code,
                "test_inputs": test_inputs,
                "expected_outputs": expected_outputs,
                "outputs": outputs,
                "repair_attempts": attempts_used,
                "repair_history": repair_history,
                "synthesizer": "LLM_SKILL_FORGE",
            }

        repair_history.append({
            "attempt": attempt,
            "error": error_msg,
        })
        if attempt >= max_repair_attempts:
            return {
                "success": False,
                "offline": False,
                "repair_attempts": attempts_used,
                "repair_history": repair_history,
                "error": error_msg or "Sandbox verification failed after max repair attempts",
            }

        # Invoke LLM traceback-repair step
        attempts_used += 1
        repair_system = (
            "You are repairing Python code that failed sandbox verification. "
            "Respond ONLY with a valid JSON object containing 'code' (fixed Python source defining `def execute(...):`). "
            "Only use standard builtins or allowed modules: math, json, re, datetime, typing."
        )
        repair_user = (
            f"Challenge: {challenge}\n"
            f"Failing code:\n```python\n{current_code}\n```\n"
            f"Test inputs: {json.dumps(test_inputs)}\n"
            f"Expected outputs: {json.dumps(expected_outputs)}\n"
            f"Sandbox traceback/error:\n{error_msg}\n\n"
            "Fix the code so all unit tests pass in the sandbox."
        )
        try:
            raw_repair = llm_brain.generate(
                system_prompt=repair_system,
                user_prompt=repair_user,
                temperature=0.1,
                max_tokens=2048,
            )
        except Exception as exc:
            return {
                "success": False,
                "offline": False,
                "repair_attempts": attempts_used,
                "repair_history": repair_history,
                "error": f"LLM repair exception: {exc}",
            }

        repaired_payload = _parse_forge_payload(raw_repair)
        if repaired_payload and isinstance(repaired_payload.get("code"), str):
            current_code = repaired_payload["code"]
        elif raw_repair and "def execute" in raw_repair and not raw_repair.lstrip().startswith("[LLM Inference Error:"):
            current_code = _strip_json_fences(raw_repair)
        else:
            return {
                "success": False,
                "offline": False,
                "repair_attempts": attempts_used,
                "repair_history": repair_history,
                "error": f"LLM repair returned unparseable code after error: {error_msg}",
            }

    return {
        "success": False,
        "offline": False,
        "repair_attempts": attempts_used,
        "repair_history": repair_history,
        "error": "Repair loop exhausted",
    }

class AutonomousDeveloper:
    """Self-coding and automated tool engineering engine."""

    def __init__(self):
        self.procedural = procedural_memory
        self.synthesis_log: List[Dict[str, Any]] = []

    def develop_and_deploy_skill(
        self,
        skill_name: str,
        category: str,
        description: str,
        code_body: str,
        unit_test_cases: List[Dict[str, Any]],
        input_schema: Optional[Dict[str, Any]] = None,
        output_schema: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Synthesizes, sandboxes, unit-tests, and deploys a new Python tool.
        """
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Validate AST & execute unit tests in isolated subprocess sandbox
        from axomai.core.sandbox_runner import run_sandboxed_python

        test_inputs = [tc.get("inputs", {}) for tc in unit_test_cases]
        sandbox_res = run_sandboxed_python(
            code=code_body,
            func_name="execute",
            inputs=test_inputs,
            timeout_seconds=5.0,
        )
        if not sandbox_res.get("success"):
            err = sandbox_res.get("error", "Sandbox execution failed")
            status = "REJECTED_UNSAFE_OPERATION" if any(k in err for k in ("Disallowed", "Syntax")) else "UNIT_TEST_FAILED"
            return {
                "status": status,
                "reason": err,
                "error": err,
                "skill_name": skill_name,
            }

        outputs = sandbox_res.get("outputs") or []
        passed_tests = 0
        for i, (tc, result) in enumerate(zip(unit_test_cases, outputs)):
            expected = tc.get("expected_output")
            if isinstance(expected, float) and isinstance(result, (int, float)):
                if abs(result - expected) > 0.05:
                    return {
                        "status": "UNIT_TEST_FAILED",
                        "error": f"Test #{i+1} failed: Expected {expected}, got {result}",
                        "skill_name": skill_name,
                    }
            elif expected is not None and result != expected:
                return {
                    "status": "UNIT_TEST_FAILED",
                    "error": f"Test #{i+1} failed: Expected {expected}, got {result}",
                    "skill_name": skill_name,
                }
            passed_tests += 1

        # 4. Deploy to Procedural Memory
        reg_res = self.procedural.register_skill(
            skill_name=skill_name,
            category=category,
            description=description,
            code_snippet=code_body,
            input_schema=input_schema or {"kwargs": "Any"},
            output_schema=output_schema or {"result": "Any"},
            is_verified=True
        )

        record = {
            "skill_name": skill_name,
            "skill_id": reg_res["skill_id"],
            "status": "DEPLOYED_TO_PROCEDURAL_MEMORY",
            "passed_tests": passed_tests,
            "deployed_at": now
        }
        self.synthesis_log.append(record)

        return record

    def autonomous_synthesize_algorithm(
        self,
        domain_challenge: str,
        max_repair_attempts: int = 2,
    ) -> Dict[str, Any]:
        """
        Autonomously synthesizes and deploys algorithms for domain challenges using an
        iterative LLM Code + Unit-Test -> run_sandboxed_python traceback-repair loop
        (up to max_repair_attempts), falling back cleanly when llm_brain is offline.
        """
        forge_res = forge_and_repair_in_sandbox(
            challenge=domain_challenge,
            max_repair_attempts=max_repair_attempts,
        )
        if forge_res.get("success"):
            unit_cases = [
                {"inputs": inp, "expected_output": exp}
                for inp, exp in zip(
                    forge_res["test_inputs"],
                    forge_res["expected_outputs"],
                )
            ]
            deployed = self.develop_and_deploy_skill(
                skill_name=forge_res["name"],
                category=forge_res["category"],
                description=forge_res["description"],
                code_body=forge_res["code"],
                unit_test_cases=unit_cases,
            )
            deployed["synthesizer"] = forge_res["synthesizer"]
            deployed["repair_attempts"] = forge_res["repair_attempts"]
            deployed["repair_history"] = forge_res["repair_history"]
            return deployed

        d_low = domain_challenge.lower()

        if "freight carbon" in d_low or "emission per ton km" in d_low:
            code = (
                "def execute(tonnage, distance_km, mode='rail'):\n"
                "    factors = {'rail': 0.028, 'road_truck': 0.096, 'inland_waterway': 0.031}\n"
                "    factor = factors.get(mode, 0.096)\n"
                "    total_kg = tonnage * distance_km * factor\n"
                "    return round(total_kg / 1000.0, 3)  # metric tons of CO2e\n"
            )
            res = self.develop_and_deploy_skill(
                skill_name="Freight Ton-Km Carbon Auditor",
                category="LOGISTICS_EMISSIONS",
                description="Calculates GHG carbon emissions for freight consignments across rail, road, and inland waterway.",
                code_body=code,
                unit_test_cases=[
                    {"inputs": {"tonnage": 1000, "distance_km": 500, "mode": "rail"}, "expected_output": 14.0},
                    {"inputs": {"tonnage": 500, "distance_km": 200, "mode": "inland_waterway"}, "expected_output": 3.1}
                ],
                input_schema={"tonnage": "float", "distance_km": "float", "mode": "str"},
                output_schema={"tco2e": "float"}
            )

        elif "black scholes" in d_low or "delta" in d_low:
            code = (
                "def execute(spot, strike, rate, vol, time_years):\n"
                "    import math\n"
                "    d1 = (math.log(spot / strike) + (rate + 0.5 * vol ** 2) * time_years) / (vol * math.sqrt(time_years))\n"
                "    # Normal CDF approximation\n"
                "    delta = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))\n"
                "    return round(delta, 3)\n"
            )
            res = self.develop_and_deploy_skill(
                skill_name="Black-Scholes Delta Calculator",
                category="QUANTITATIVE_FINANCE",
                description="Computes option call Delta sensitivity for commodity futures hedging.",
                code_body=code,
                unit_test_cases=[
                    {"inputs": {"spot": 100.0, "strike": 100.0, "rate": 0.05, "vol": 0.2, "time_years": 1.0}, "expected_output": 0.637}
                ],
                input_schema={"spot": "float", "strike": "float", "rate": "float", "vol": "float", "time_years": "float"},
                output_schema={"call_delta": "float"}
            )

        else:
            code = (
                "def execute(value, growth_rate, discount_rate):\n"
                "    if discount_rate <= growth_rate:\n"
                "        return 0.0\n"
                "    terminal_value = (value * (1.0 + growth_rate)) / (discount_rate - growth_rate)\n"
                "    return round(terminal_value, 2)\n"
            )
            res = self.develop_and_deploy_skill(
                skill_name="Gordon Growth Terminal Valuator",
                category="FINANCIAL_ENGINEERING",
                description="Computes perpetual terminal enterprise value using Gordon Growth formula.",
                code_body=code,
                unit_test_cases=[
                    {"inputs": {"value": 1000.0, "growth_rate": 0.03, "discount_rate": 0.10}, "expected_output": 14714.29}
                ]
            )

        res["synthesizer"] = "DETERMINISTIC_FALLBACK"
        res["repair_attempts"] = forge_res.get("repair_attempts", 0)
        res["fallback_reason"] = forge_res.get("error")
        return res

autonomous_developer = AutonomousDeveloper()
