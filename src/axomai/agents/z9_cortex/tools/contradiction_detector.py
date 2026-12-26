"""
Z9 Cortex - Policy Contradiction & Strategic Conflict Detector Tool.
Evaluates proposals against past corporate memories and knowledge graph edges
to alert leadership of numeric and policy collisions.
"""

import re
from typing import Dict, Any, List, Tuple
from axomai.agents.z9_cortex.tools.memory_store import memory_store

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "to", "of", "in",
    "for", "on", "with", "that", "this", "all", "and", "or", "by", "from",
    "at", "as", "it", "we", "our", "must", "should", "can", "will", "require",
    "requires", "required", "proposal", "propose", "policy", "new",
}

_UPPER_BOUND_CUES = (
    "above", "over", "exceed", "exceeds", "exceeding", "max", "maximum",
    "cap", "capped", "limit", "limited", "no more than", "up to", "<=", "<",
)
_LOWER_BOUND_CUES = (
    "below", "under", "less than", "min", "minimum", "at least", ">=", ">",
)
_PROHIBITION_CUES = (
    "must not", "never", "prohibited", "banned", "forbidden", "disallow",
    "no ", "mandatory", "always", "must ",
)
_PERMISSIVE_CUES = (
    "allow", "permit", "skip", "bypass", "without", "disable", "waive",
    "ignore", "unlimited", "remove", "exempt",
)


def _extract_tokens(text: str) -> set[str]:
    """Extracts normalized content tokens for topic overlap comparison."""
    words = re.findall(r"[a-z]{3,}", text.lower())
    return {w for w in words if w not in _STOPWORDS}


def _extract_typed_numbers(text: str) -> List[Tuple[float, str]]:
    """Extracts (value, unit_category) pairs from text."""
    results: List[Tuple[float, str]] = []
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*%", text):
        results.append((float(m.group(1).replace(",", "")), "percent"))
    for m in re.finditer(r"(?:₹|rs\.?|inr|\$|usd|eur|€)\s*(\d[\d,]*(?:\.\d+)?)", text, flags=re.IGNORECASE):
        results.append((float(m.group(1).replace(",", "")), "currency"))
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(days?|hours?|months?|years?|weeks?)\b", text, flags=re.IGNORECASE):
        results.append((float(m.group(1).replace(",", "")), "duration"))
    return results


class ContradictionDetector:
    """Detects numeric threshold and policy conflicts against recalled corporate memory."""

    def detect_conflicts(self, proposal: str) -> Dict[str, Any]:
        """Compares proposal against recalled memories for numeric and policy contradictions."""
        past_memories = memory_store.recall(proposal)
        p_lower = proposal.lower()
        p_tokens = _extract_tokens(proposal)
        p_numbers = _extract_typed_numbers(proposal)

        conflicts: List[Dict[str, str]] = []

        for mem in past_memories:
            m_content = mem.get("content", "")
            m_lower = m_content.lower()
            m_tokens = _extract_tokens(m_content)
            overlap = p_tokens.intersection(m_tokens)

            if not overlap:
                continue

            policy_label = f"{mem.get('category', 'Policy')} ({mem.get('recorded_at', mem.get('memory_id', 'unknown'))[:10]})"
            m_numbers = _extract_typed_numbers(m_content)
            numeric_conflict_found = False

            # 1. Numeric threshold / discrepancy comparison
            for p_val, p_unit in p_numbers:
                for m_val, m_unit in m_numbers:
                    if p_unit != m_unit:
                        continue
                    is_upper = any(cue in m_lower for cue in _UPPER_BOUND_CUES)
                    is_lower = any(cue in m_lower for cue in _LOWER_BOUND_CUES)

                    if is_upper and p_val > m_val:
                        conflicts.append({
                            "policy": policy_label,
                            "memory_id": mem.get("memory_id", ""),
                            "conflict_reason": (
                                f"Proposed {p_unit} value ({p_val:g}) exceeds stored threshold ({m_val:g}) "
                                f"in memory: '{m_content}'"
                            ),
                            "severity": "HIGH",
                        })
                        numeric_conflict_found = True
                    elif is_lower and p_val < m_val:
                        conflicts.append({
                            "policy": policy_label,
                            "memory_id": mem.get("memory_id", ""),
                            "conflict_reason": (
                                f"Proposed {p_unit} value ({p_val:g}) is below stored minimum ({m_val:g}) "
                                f"in memory: '{m_content}'"
                            ),
                            "severity": "HIGH",
                        })
                        numeric_conflict_found = True
                    elif not is_upper and not is_lower and p_val != m_val:
                        conflicts.append({
                            "policy": policy_label,
                            "memory_id": mem.get("memory_id", ""),
                            "conflict_reason": (
                                f"Proposed {p_unit} value ({p_val:g}) differs from recorded value ({m_val:g}) "
                                f"in memory: '{m_content}'"
                            ),
                            "severity": "MEDIUM",
                        })
                        numeric_conflict_found = True

            # 2. Policy / directive opposition check
            if not numeric_conflict_found:
                mem_strict = any(cue in m_lower for cue in _PROHIBITION_CUES)
                prop_permissive = any(cue in p_lower for cue in _PERMISSIVE_CUES)
                mem_permissive = any(cue in m_lower for cue in _PERMISSIVE_CUES)
                prop_strict = any(cue in p_lower for cue in _PROHIBITION_CUES)

                if (mem_strict and prop_permissive) or (mem_permissive and prop_strict):
                    conflicts.append({
                        "policy": policy_label,
                        "memory_id": mem.get("memory_id", ""),
                        "conflict_reason": (
                            f"Policy stance conflicts on shared topic ({', '.join(sorted(overlap)[:4])}) "
                            f"with memory: '{m_content}'"
                        ),
                        "severity": "HIGH",
                    })

        return {
            "has_conflict": len(conflicts) > 0,
            "conflicts": conflicts,
            "recalled_memories_checked": len(past_memories),
        }


contradiction_detector = ContradictionDetector()

