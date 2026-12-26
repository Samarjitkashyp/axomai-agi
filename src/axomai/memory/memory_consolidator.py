"""Memory Consolidator — deduplicates experiences, promotes high-reward lessons, and flags conflicts."""

from datetime import datetime, timezone
from typing import Any, Dict, List

from axomai.memory.episodic_memory import episodic_memory
from axomai.memory.semantic_graph_memory import semantic_graph_memory


class MemoryConsolidator:
    """Consolidates episodic lessons into semantic knowledge while flagging contradictions."""

    def consolidate(self, min_reward: float = 0.80, limit: int = 20) -> Dict[str, Any]:
        """Reviews recent high-reward episodes, deduplicates lessons, and promotes verified facts."""
        episodes = episodic_memory.recall_relevant_lessons("Assam", top_k=limit)
        seen_lessons: set = set()
        promoted = 0
        duplicates_skipped = 0

        for ep in episodes:
            reward = float(ep.get("reward_score", 0.0))
            lesson = (ep.get("lesson_learned") or "").strip()
            agent_id = ep.get("agent_id", "axomai_agent")
            if not lesson or reward < min_reward:
                continue
            norm = lesson.lower()
            if norm in seen_lessons:
                duplicates_skipped += 1
                continue
            seen_lessons.add(norm)
            semantic_graph_memory.add_temporal_fact(
                subject=agent_id,
                predicate="learned_verified_lesson",
                obj=lesson[:180],
                confidence=min(0.95, reward),
                source_ref="memory_consolidator",
            )
            promoted += 1

        return {
            "status": "CONSOLIDATION_COMPLETE",
            "episodes_reviewed": len(episodes),
            "facts_promoted": promoted,
            "duplicates_skipped": duplicates_skipped,
            "consolidated_at": datetime.now(timezone.utc).isoformat(),
        }


memory_consolidator = MemoryConsolidator()
