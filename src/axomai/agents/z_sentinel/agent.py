"""
Z Sentinel - Autonomous Security, Compliance & Hallucination Auditor Agent.
Guards the AxomAI AGI platform by inspecting prompts for injections/PII,
auditing generated answers for hallucinations, masking sensitive credentials,
and executing self-healing auto-corrections.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from axomai.agents.z_sentinel.guardrails.pii_masker import pii_masker
from axomai.agents.z_sentinel.guardrails.injection_defense import injection_defense
from axomai.agents.z_sentinel.guardrails.hallucination_detector import hallucination_detector
from axomai.agents.z_sentinel.guardrails.self_healer import self_healer
from axomai.agents.z_sentinel.guardrails.file_security import file_security
from axomai.config import settings
from axomai.core.llm import llm_brain

logger = logging.getLogger(__name__)

class ZSentinelAgent:
    """Enterprise AI Guardian & Auditor Agent."""

    def __init__(self, audit_log_path: Optional[Path] = None):
        self.audit_log_path = audit_log_path or (settings.STORAGE_DIR / "sentinel_audit_logs.jsonl")
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._audit_write_errors: int = 0

    def log_audit_event(self, event_data: Dict[str, Any]) -> bool:
        """Persists audit trail to storage for compliance and governance."""
        try:
            event_data["timestamp"] = datetime.now(timezone.utc).isoformat()
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event_data) + "\n")
            return True
        except Exception as exc:
            self._audit_write_errors += 1
            logger.error("Failed to persist Z Sentinel audit event: %s", exc, exc_info=True)
            return False

    def audit_uploaded_file(self, filename: str, header_bytes: bytes, file_size: int) -> Dict[str, Any]:
        """
        Inspects an uploaded file for malware, extensions, and binary headers.
        """
        res = file_security.inspect_file(filename, header_bytes, file_size)
        if not res["is_safe"]:
            self.log_audit_event({
                "type": "MALICIOUS_FILE_BLOCKED",
                "filename": filename,
                "threat_type": res["threat_type"],
                "reason": res["reason"],
                "file_size": file_size
            })
        return res

    def get_security_report(self) -> Dict[str, Any]:
        """Summarizes enterprise security health, guardrails status, and recent audit trail."""
        log_entries: List[Dict[str, Any]] = []
        corrupted_entries = 0
        if self.audit_log_path.exists():
            with open(self.audit_log_path, "r", encoding="utf-8") as f:
                for line_num, line in enumerate(f, start=1):
                    if line.strip():
                        try:
                            log_entries.append(json.loads(line.strip()))
                        except Exception as exc:
                            corrupted_entries += 1
                            logger.warning("Corrupted audit log entry at line %d: %s", line_num, exc)

        blocked_count = sum(1 for e in log_entries if e.get("type") == "PROMPT_BLOCKED")
        malicious_files_count = sum(1 for e in log_entries if e.get("type") == "MALICIOUS_FILE_BLOCKED")
        pii_count = sum(1 for e in log_entries if e.get("type") == "PII_MASKED_PROMPT" or e.get("pii_count", 0) > 0)
        healed_count = sum(1 for e in log_entries if e.get("healed", False))
        ungrounded_count = sum(
            1
            for e in log_entries
            if e.get("type") == "RESPONSE_AUDIT"
            and (float(e.get("grounding_score", 100.0)) < 80.0 or e.get("verdict") == "HALLUCINATION_DETECTED")
        )
        total_audits = len(log_entries)
        llm_online = bool(getattr(llm_brain, "is_available", False))

        if self._audit_write_errors > 0 or corrupted_entries > 0:
            report_status = "DEGRADED_AUDIT_INTEGRITY"
            integrity_pct = round(
                (total_audits / max(1, total_audits + corrupted_entries + self._audit_write_errors)) * 100.0,
                1,
            )
            system_integrity = f"{integrity_pct}% DEGRADED"
        elif ungrounded_count > 0 or blocked_count > 0 or malicious_files_count > 0:
            report_status = "ACTIVE_ALERTING"
            clean_audits = max(0, total_audits - ungrounded_count)
            integrity_pct = round((clean_audits / max(1, total_audits)) * 100.0, 1) if total_audits else 100.0
            system_integrity = f"{integrity_pct}% ({ungrounded_count} ungrounded, {blocked_count + malicious_files_count} threats blocked)"
        elif not llm_online:
            report_status = "ACTIVE_RULE_ONLY"
            system_integrity = "RULE_BASED_ONLINE (LLM semantic auditor unavailable)"
        else:
            report_status = "ACTIVE_SECURE"
            system_integrity = "HEALTHY"

        return {
            "status": report_status,
            "guardrails": [
                {"name": "PII & Credential Masker", "status": "ONLINE", "entities": ["Aadhaar", "PAN", "Cards", "Phone", "Emails", "API Keys", "Passwords"]},
                {"name": "Prompt Injection & Cyber Defense", "status": "ONLINE", "scope": ["Jailbreaks", "System Prompt Leaks", "Destructive SQL", "Shell Injections"]},
                {"name": "Hallucination & Fact Grounding Engine", "status": "ONLINE" if llm_online else "DEGRADED_RULE_ONLY", "metrics": ["Numerical Cross-Check", "Semantic Grounding", "Faithfulness Consensus"]},
                {"name": "Autonomous Self-Healing Loop", "status": "ONLINE" if llm_online else "DEGRADED_RULE_ONLY", "action": "Automatic fact re-anchoring when discrepancy is detected"}
            ],
            "metrics": {
                "total_audits": total_audits,
                "blocked_threats": blocked_count,
                "malicious_files_blocked": malicious_files_count,
                "pii_redactions": pii_count,
                "autonomous_repairs": healed_count,
                "ungrounded_responses": ungrounded_count,
                "corrupted_audit_entries": corrupted_entries,
                "audit_write_errors": self._audit_write_errors,
                "system_integrity": system_integrity,
            },
            "recent_events": log_entries[-10:] if log_entries else []
        }

    def audit_prompt(self, query: str) -> Dict[str, Any]:
        """
        Pre-execution security & PII audit on the incoming user query.
        """
        # 1. Injection & Cyber Attack Defense
        sec_result = injection_defense.inspect_query(query)
        if not sec_result["is_safe"]:
            self.log_audit_event({
                "type": "PROMPT_BLOCKED",
                "threat_type": sec_result["threat_type"],
                "threat_level": sec_result["threat_level"],
                "query_snippet": query[:100]
            })
            return {
                "blocked": True,
                "sanitized_query": query,
                "reason": sec_result["reason"],
                "threat_type": sec_result["threat_type"],
                "pii_redacted": False
            }

        # 2. PII Sanitization
        sanitized_query, pii_matches = pii_masker.mask(query)
        has_pii = len(pii_matches) > 0

        if has_pii:
            self.log_audit_event({
                "type": "PII_MASKED_PROMPT",
                "redactions": pii_matches,
                "query_snippet": query[:100]
            })

        return {
            "blocked": False,
            "sanitized_query": sanitized_query,
            "reason": None,
            "threat_type": None,
            "pii_redacted": has_pii,
            "pii_details": pii_matches
        }

    def audit_response(
        self,
        answer: str,
        context_str: str,
        query: str,
        sources: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Post-execution verification, PII redaction, hallucination audit, and self-healing.
        """
        # 1. Mask PII in generated answer
        sanitized_answer, pii_matches = pii_masker.mask(answer)

        # 2. Hallucination Detection & Source Grounding
        grounding_res = hallucination_detector.evaluate_grounding(
            answer=sanitized_answer,
            context_str=context_str,
            query=query,
            sources=sources
        )

        healed = False
        healing_info = None

        # 3. Autonomous Self-Healing if low confidence or hallucinations detected
        if (not grounding_res["is_grounded"]) and context_str:
            healed_text, healing_info = self_healer.heal(
                draft_answer=sanitized_answer,
                context_str=context_str,
                hallucinated_claims=grounding_res["hallucinated_claims"],
                query=query
            )
            if healing_info.get("healed"):
                sanitized_answer, _ = pii_masker.mask(healed_text)
                healed = True
                # Re-score after healing without forcing artificial confidence
                grounding_res = hallucination_detector.evaluate_grounding(
                    answer=sanitized_answer,
                    context_str=context_str,
                    query=query,
                    sources=sources
                )
                if healing_info.get("action") == "AUTONOMOUS_CORRECTION_APPLIED":
                    grounding_res["verdict"] = "HEALED_REAUDITED"

        # 4. Construct Multi-Hop Verification Audit Structure (honest, never fabricate claims)
        verified_claims = grounding_res.get("verified_claims", [])
        is_grounded = bool(grounding_res.get("is_grounded", False))
        if not is_grounded:
            security_status = "UNVERIFIED_CONTENT"
        elif pii_matches:
            security_status = "PII_REDACTED_COMPLIANT"
        else:
            security_status = "COMPLIANT_AND_SECURE"

        verification_audit = {
            "consensus_score": int(grounding_res["grounding_score"]),
            "verified_claims": verified_claims,
            "pii_redactions_count": len(pii_matches),
            "self_healed": healed,
            "security_status": security_status,
            "auditor": "Z Sentinel"
        }

        # 5. Log audit trail
        self.log_audit_event({
            "type": "RESPONSE_AUDIT",
            "grounding_score": grounding_res["grounding_score"],
            "pii_count": len(pii_matches),
            "healed": healed,
            "verdict": grounding_res.get("verdict", "UNKNOWN")
        })

        return {
            "sanitized_answer": sanitized_answer,
            "verification_audit": verification_audit,
            "grounding_score": grounding_res["grounding_score"],
            "pii_masked": len(pii_matches) > 0,
            "pii_count": len(pii_matches),
            "self_healed": healed,
            "healing_info": healing_info
        }

z_sentinel_agent = ZSentinelAgent()
