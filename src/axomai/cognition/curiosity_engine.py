"""Curiosity Engine — identifies knowledge gaps and formulates active information-gathering queries."""

from typing import Any, Dict, List


class CuriosityEngine:
    """Detects epistemic gaps in beliefs and signals to guide active learning."""

    def identify_knowledge_gaps(
        self,
        beliefs: Dict[str, Any],
        signals: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Returns prioritized knowledge gaps from disputed/low-confidence beliefs and anomalous signals."""
        gaps: List[Dict[str, Any]] = []

        for bid, belief in beliefs.items():
            conf = float(getattr(belief, "confidence", 1.0))
            status = getattr(belief, "epistemic_type", "HYPOTHESIS")
            if status in ("DISPUTED", "UNKNOWN", "HYPOTHESIS") and conf < 0.75:
                gaps.append({
                    "gap_id": f"gap_{bid}",
                    "domain": getattr(belief, "topic", "general"),
                    "reason": f"Belief '{bid}' has status={status} with low confidence={round(conf, 3)}",
                    "suggested_research_query": f"Verify empirical evidence for: {getattr(belief, 'statement', bid)}",
                    "priority": "HIGH" if status == "DISPUTED" else "MEDIUM",
                })

        for sig in signals:
            if sig.get("severity") in ("HIGH", "CRITICAL") and not sig.get("verified_source"):
                gaps.append({
                    "gap_id": f"gap_sig_{sig.get('domain', 'unknown')}",
                    "domain": sig.get("domain", "general"),
                    "reason": f"High-severity signal '{sig.get('title', 'anomaly')}' lacks verified external provenance",
                    "suggested_research_query": f"Investigate root cause of {sig.get('domain', '')} signal: {sig.get('title', '')}",
                    "priority": "HIGH",
                })

        return gaps[:10]


curiosity_engine = CuriosityEngine()
