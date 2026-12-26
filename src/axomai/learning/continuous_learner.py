"""
AxomAI Continuous Learning Engine - Autonomous Self-Learning Controller.
Coordinates the closed-loop cycle of internet exploration, anti-poisoning sanitization,
factual extraction, and autonomous memory consolidation.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from axomai.learning.web_harvester import web_harvester, WebHarvester
from axomai.learning.knowledge_sanitizer import knowledge_sanitizer, KnowledgeSanitizer
from axomai.memory.semantic_graph_memory import semantic_graph_memory, SemanticGraphMemory
from axomai.memory.episodic_memory import episodic_memory, EpisodicMemory

class ContinuousLearner:
    """Master controller for autonomous knowledge assimilation."""

    def __init__(self):
        self.harvester = web_harvester
        self.sanitizer = knowledge_sanitizer
        self.semantic = semantic_graph_memory
        self.episodic = episodic_memory
        self.cycle_count: int = 0
        self.total_facts_learned: int = 0

    def run_learning_cycle(self, custom_topic: Optional[str] = None) -> Dict[str, Any]:
        """
        Executes a complete autonomous self-learning cycle:
        Harvest -> Sanitize -> Extract Triples -> Consolidate to Graph & Episodic Memory.
        """
        self.cycle_count += 1
        now = datetime.now(timezone.utc).isoformat()
        
        # 1. Select topic
        topic = custom_topic
        if not topic:
            topics = self.harvester.get_discovery_topics()
            topic = topics[(self.cycle_count - 1) % len(topics)]

        # 2. Harvest raw intelligence
        harvest_res = self.harvester.harvest_topic(topic)
        raw_text = harvest_res["raw_text"]
        source = harvest_res["source_authority"]

        # 3. Sanitize and anti-poisoning check
        san_res = self.sanitizer.sanitize_text(raw_text)
        if not san_res["is_safe"]:
            return {
                "status": "BLOCKED_BY_SAFETY_GUARD",
                "topic": topic,
                "reason": san_res.get("reason"),
                "cycle": self.cycle_count
            }

        cleaned_text = san_res["cleaned_text"]

        # 4. Extract ontological knowledge triples with verified evidence spans
        evidence_triples = self.sanitizer.extract_evidence_triples(cleaned_text)
        
        # Epistemic Honesty: If no verifiable relations are discovered, do NOT hallucinate fake correlations!
        if not evidence_triples:
            return {
                "status": "INSUFFICIENT_EVIDENCE",
                "topic": topic,
                "epistemic_state": "UNKNOWN",
                "confidence": 0.0,
                "source_authority": source,
                "facts_ingested_count": 0,
                "reason": "No verifiable subject-predicate-object relations extracted from raw content with sufficient empirical confidence.",
                "research_target_queued": True,
                "cycle_index": self.cycle_count,
                "timestamp": now
            }

        # 5. Ingest into Semantic Knowledge Graph with calibrated confidence & evidence quote
        ingested = []
        for it in evidence_triples:
            s, p, o = it["subject"], it["predicate"], it["object"]
            conf = it["confidence"]
            evidence_quote = it.get("evidence_span", "")[:120]
            source_citation = f"{source} | Evidence: '{evidence_quote}'"
            res = self.semantic.add_fact(s, p, o, confidence=conf, source_ref=source_citation)
            ingested.append(res)
            self.total_facts_learned += 1

        # 6. Record learning episode in Episodic Memory
        self.episodic.record_episode(
            query=f"Autonomous Internet Learning: {topic}",
            agent_id="continuous_learner",
            outcome_status="KNOWLEDGE_EXPANDED",
            reward_score=0.95,
            reflection=f"Harvested and sanitized {len(cleaned_text.split())} words from {source}.",
            lesson_learned=f"Consolidated {len(ingested)} verified domain relations into semantic memory.",
            metadata={"cycle": self.cycle_count, "topic": topic}
        )

        return {
            "status": "LEARNING_CYCLE_SUCCESSFUL",
            "cycle_index": self.cycle_count,
            "topic": topic,
            "source_authority": source,
            "facts_ingested_count": len(ingested),
            "ingested_triples": ingested,
            "safety_clearance_score": san_res["safety_score"],
            "timestamp": now
        }

    def get_learning_telemetry(self) -> Dict[str, Any]:
        return {
            "total_learning_cycles": self.cycle_count,
            "total_facts_assimilated": self.total_facts_learned,
            "status": "ACTIVE_AUTONOMOUS_RADAR"
        }

continuous_learner = ContinuousLearner()

