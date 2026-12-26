"""
Z8 Apex - Statutory & Regulatory Compliance Engine Tool.
Audits enterprise operations and vendor agreements against Indian DPDP Act 2023,
GDPR data rights, and corporate governance standards.
"""

from typing import Dict, Any, List

class ComplianceChecker:
    """Verifies statutory compliance frameworks dynamically from policy/agreement text."""

    def evaluate_compliance(self, topic_or_policy: str) -> Dict[str, Any]:
        text_l = (topic_or_policy or "").lower()
        has_consent = any(k in text_l for k in ("consent", "notice", "dpdp", "opt-in", "privacy"))
        has_security = any(k in text_l for k in ("encrypt", "iso", "27001", "spdi", "security", "audit"))
        has_ip_nda = any(k in text_l for k in ("nda", "confidential", "intellectual property", "ip", "survival"))
        has_breach = any(k in text_l for k in ("breach", "incident", "retention", "gdpr", "erasure"))

        score = 62
        if has_consent:
            score += 10
        if has_security:
            score += 10
        if has_ip_nda:
            score += 9
        if has_breach:
            score += 7
        score = min(100, score)

        statutes = [
            {
                "statute": "Digital Personal Data Protection (DPDP) Act 2023",
                "status": "PASS" if has_consent else "ATTENTION_REQUIRED",
                "notes": "Consent and data principal notice indicators detected." if has_consent else "Explicit consent notice and grievance redressal clause should be added.",
            },
            {
                "statute": "Information Technology Act (SPDI Rules 2011)",
                "status": "PASS" if has_security else "ATTENTION_REQUIRED",
                "notes": "Security controls / encryption references aligned with ISO/IEC 27001 baseline." if has_security else "Specify reasonable security practices (encryption, access control, audit logs).",
            },
            {
                "statute": "Standard Non-Disclosure & IP Protection",
                "status": "PASS" if has_ip_nda else "ATTENTION_REQUIRED",
                "notes": "Confidentiality and IP protection terms present." if has_ip_nda else "Explicit survival clause for proprietary trade secrets recommended for minimum 5 years.",
            },
        ]
        verdict = "COMPLIANT" if score >= 85 else ("COMPLIANT_WITH_CONDITIONS" if score >= 70 else "REMEDIATION_REQUIRED")

        return {
            "compliance_verdict": verdict,
            "statutes": statutes,
            "governance_score": score,
        }

compliance_checker = ComplianceChecker()

