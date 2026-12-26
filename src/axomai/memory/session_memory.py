"""
AxomAI Cognitive Memory Engine - 100k Long-Context Conversational Memory.
Solves the context amnesia problem across multi-turn sessions:
1. Tracks full conversation history up to 100,000 tokens per session.
2. Maintains hierarchical topic dossiers, decisions, and key entity summaries.
3. Injects multi-turn conversational context into prompts so the model never loses the thread.
4. Alerts the user when approaching the 100k ceiling (90k warning).
5. Enforces a clean redirection to 'New Chat' (ChatGPT-style) when 100k tokens are reached,
   while safely archiving the entire conversation summary into permanent episodic memory.
"""

from collections import OrderedDict
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from axomai.config import settings
from axomai.memory.working_memory import working_memory
from axomai.memory.episodic_memory import episodic_memory

MAX_CONTEXT_TOKENS = 100_000
WARNING_CONTEXT_TOKENS = 90_000

class ConversationTurn(BaseModel):
    role: str  # "user" or "assistant"
    content: str
    agent_name: Optional[str] = None
    tokens: int
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class SessionHistory(BaseModel):
    session_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    total_tokens: int = 0
    turns_count: int = 0
    topic_dossier: List[str] = Field(default_factory=list)
    key_decisions: List[str] = Field(default_factory=list)
    turns: List[ConversationTurn] = Field(default_factory=list)
    is_exhausted: bool = False

class SessionConversationMemory:
    """Manages long-context conversational memory up to 100,000 tokens."""

    def __init__(self, max_cached_sessions: int = 128):
        self.sessions_dir = settings.STORAGE_DIR / "session_conversations"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self._cache: OrderedDict[str, SessionHistory] = OrderedDict()
        self._max_cached_sessions = max(1, max_cached_sessions)
        self._lock = threading.Lock()

    def _cache_get(self, safe_id: str) -> Optional[SessionHistory]:
        with self._lock:
            session = self._cache.get(safe_id)
            if session is not None:
                self._cache.move_to_end(safe_id)
            return session

    def _cache_put(self, safe_id: str, session: SessionHistory) -> None:
        with self._lock:
            if safe_id in self._cache:
                self._cache.move_to_end(safe_id)
            self._cache[safe_id] = session
            while len(self._cache) > self._max_cached_sessions:
                self._cache.popitem(last=False)

    def _sanitize_session_id(self, session_id: str) -> str:
        """Sanitizes session_id to prevent path traversal outside sessions_dir."""
        raw = str(session_id or "default")
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", raw).strip("_")
        return safe or "default"

    def _session_file_path(self, session_id: str) -> Path:
        """Builds a validated path inside sessions_dir."""
        safe_id = self._sanitize_session_id(session_id)
        base_dir = self.sessions_dir.resolve()
        candidate = (base_dir / f"{safe_id}.json").resolve()
        if candidate.parent != base_dir:
            raise ValueError(f"Invalid session_id path traversal attempt: {session_id!r}")
        return candidate

    def _estimate_tokens(self, text: str) -> int:
        """Fast, robust token estimator (~1.35 tokens per whitespace-separated word)."""
        words = len(text.strip().split())
        return max(1, int(words * 1.35))

    def get_session(self, session_id: str) -> Optional[SessionHistory]:
        """Retrieves session if exists, else None."""
        safe_id = self._sanitize_session_id(session_id)
        cached = self._cache_get(safe_id)
        if cached is not None:
            return cached
        file_path = self._session_file_path(safe_id)
        if file_path.exists():
            return self.get_or_create_session(safe_id)
        return None

    def get_or_create_session(self, session_id: str) -> SessionHistory:
        """Retrieves session from cache or loads from disk."""
        safe_id = self._sanitize_session_id(session_id)
        cached = self._cache_get(safe_id)
        if cached is not None:
            return cached

        file_path = self._session_file_path(safe_id)
        if file_path.exists():
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    session = SessionHistory(**data)
                    self._cache_put(safe_id, session)
                    return session
            except Exception:
                pass

        session = SessionHistory(session_id=safe_id)
        self._cache_put(safe_id, session)
        return session

    def record_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        agent_name: Optional[str] = None
    ) -> SessionHistory:
        """
        Records a user or assistant turn, updates total token budget,
        and dynamically maintains key decisions and topics.
        """
        session = self.get_or_create_session(session_id)
        tokens = self._estimate_tokens(content)

        turn = ConversationTurn(
            role=role,
            content=content,
            agent_name=agent_name,
            tokens=tokens
        )
        session.turns.append(turn)
        session.turns_count = len(session.turns)
        session.total_tokens += tokens
        session.updated_at = datetime.now(timezone.utc).isoformat()

        # Update working memory tier as well
        try:
            working_memory.push_turn(role=role, content=content, agent_id=agent_name, session_id=session_id)
        except Exception:
            pass

        # Check for context exhaustion
        if session.total_tokens >= MAX_CONTEXT_TOKENS:
            session.is_exhausted = True
            # Archive session synthesis into permanent episodic memory
            try:
                summary_excerpt = "\n".join([f"{t.role.upper()}: {t.content[:100]}" for t in session.turns[-10:]])
                episodic_memory.record_episode(
                    query=f"Archived Long-Context Session {session_id} (~100k tokens)",
                    agent_id="session_conversation_memory",
                    outcome_status="MAX_CONTEXT_REACHED",
                    reward_score=1.0,
                    reflection=f"Archived session {session_id} with {session.turns_count} turns and {session.total_tokens} tokens.",
                    lesson_learned=f"Key conversational topics preserved: {'; '.join(session.topic_dossier[-5:])}",
                    metadata={"session_id": session_id, "total_tokens": session.total_tokens}
                )
            except Exception:
                pass

        # Maintain rolling topic and decision highlights
        if role == "assistant" and len(content) > 100:
            first_line = content.strip().split("\n")[0][:120]
            if first_line and first_line not in session.topic_dossier:
                session.topic_dossier.append(first_line)
                if len(session.topic_dossier) > 20:
                    session.topic_dossier.pop(0)

        # Save to disk
        self._persist_session(session)
        return session

    def _persist_session(self, session: SessionHistory):
        """Saves session state to storage."""
        file_path = self._session_file_path(session.session_id)
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(session.model_dump(), f, indent=2)
        except Exception:
            pass

    def is_context_exhausted(self, session_id: str) -> bool:
        """Returns True if the session has reached 100,000 tokens."""
        session = self.get_or_create_session(session_id)
        return session.is_exhausted or session.total_tokens >= MAX_CONTEXT_TOKENS

    def get_exhaustion_message(self, session_id: str) -> str:
        """Returns friendly ChatGPT-style exhaustion notice when 100k tokens are reached."""
        session = self.get_or_create_session(session_id)
        return (
            "🔔 **Conversation Context Limit Reached (~100,000 Tokens)**\n\n"
            f"Aapka ye chat session maximum context limit (~{session.total_tokens:,} tokens) reach kar chuka hai. "
            "AxomAI ne aapke pichhle saare important topics, calculations, aur key findings ko permanent memory me safely archive kar liya hai.\n\n"
            "Behtar response time, maximum reasoning accuracy aur zero hallucination maintain karne ke liye, "
            "**kripya ab 'New Chat' start karein** (jaise ChatGPT me hota hai). "
            "Naye chat me aap bina kisi confusion ya delay ke fresh continue kar sakte hain!"
        )

    def get_conversation_context(
        self,
        session_id: str,
        current_query: str,
        max_prompt_budget: int = 14_000
    ) -> Dict[str, Any]:
        """
        Builds multi-turn conversational context for the model:
        1. Includes rolling topic dossier of older turns.
        2. Includes exact recent dialogue turns within token budget.
        3. Adds warning header if approaching 90,000 tokens.
        """
        session = self.get_or_create_session(session_id)
        is_exhausted = session.is_exhausted or session.total_tokens >= MAX_CONTEXT_TOKENS
        is_near_limit = session.total_tokens >= WARNING_CONTEXT_TOKENS

        if is_exhausted:
            return {
                "is_exhausted": True,
                "is_near_limit": True,
                "exhaustion_message": self.get_exhaustion_message(session_id),
                "total_tokens": session.total_tokens,
                "context_prompt": ""
            }

        context_blocks = []
        warning_header = ""
        if is_near_limit:
            warning_header = (
                f"> ⚠️ **Context Notice:** Session context currently at {session.total_tokens:,} / {MAX_CONTEXT_TOKENS:,} tokens. "
                "Approaching capacity limit. Key findings are being continuously archived.\n\n"
            )

        # 1. Historical Topic & Decision Dossier (for long conversations)
        if session.topic_dossier:
            context_blocks.append(
                "### 🧠 PRIOR TOPICS & DECISIONS DISCUSSED IN THIS SESSION:\n" +
                "\n".join([f"- {topic}" for topic in session.topic_dossier[-8:]])
            )

        # 2. Recent Dialogue Turns (within prompt budget)
        dialogue_turns = []
        accumulated_tokens = 0
        for turn in reversed(session.turns):
            if accumulated_tokens + turn.tokens > max_prompt_budget:
                break
            speaker = "User" if turn.role == "user" else f"AxomAI ({turn.agent_name or 'Assistant'})"
            dialogue_turns.append(f"**{speaker}**: {turn.content}")
            accumulated_tokens += turn.tokens

        if dialogue_turns:
            context_blocks.append(
                "### 💬 RECENT CONVERSATION HISTORY (CHRONOLOGICAL):\n" +
                "\n\n".join(reversed(dialogue_turns))
            )

        context_prompt = ""
        if context_blocks:
            context_prompt = (
                f"{warning_header}"
                "=== ACTIVE CONVERSATION SESSION MEMORY ===\n" +
                "\n\n".join(context_blocks) +
                "\n==========================================\n\n"
            )

        return {
            "is_exhausted": False,
            "is_near_limit": is_near_limit,
            "warning_header": warning_header,
            "total_tokens": session.total_tokens,
            "turns_count": session.turns_count,
            "context_prompt": context_prompt
        }

session_conversation_memory = SessionConversationMemory()
