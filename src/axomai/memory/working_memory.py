"""
AxomAI Cognitive Memory Engine - Tier 1: Working Memory (Short-Term & Scratchpad).
Maintains active conversation context, intermediate reasoning scratchpads,
cognitive load indexing, and rolling short-term synthesis.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
import json
import threading


class WorkingMemory:
    """Active conversational and scratchpad working memory, scoped per session_id."""

    def __init__(self, max_context_items: int = 25):
        self.max_context_items = max_context_items
        self._lock = threading.RLock()
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self.active_session_id: Optional[str] = None
        self._ensure_session("default")

    def _resolve_session_id(self, session_id: Optional[str] = None) -> str:
        return session_id or self.active_session_id or "default"

    def _ensure_session(self, session_id: str) -> Dict[str, Any]:
        if session_id not in self._sessions:
            self._sessions[session_id] = {
                "conversation_buffer": [],
                "scratchpad": {},
                "cognitive_load": 0.0,
            }
        return self._sessions[session_id]

    @property
    def conversation_buffer(self) -> List[Dict[str, Any]]:
        """Backward-compatible access to the active/default session's conversation buffer."""
        with self._lock:
            return self._ensure_session(self._resolve_session_id())["conversation_buffer"]

    @property
    def scratchpad(self) -> Dict[str, Any]:
        """Backward-compatible access to the active/default session's scratchpad."""
        with self._lock:
            return self._ensure_session(self._resolve_session_id())["scratchpad"]

    @property
    def cognitive_load(self) -> float:
        """Backward-compatible access to the active/default session's cognitive load."""
        with self._lock:
            return self._ensure_session(self._resolve_session_id())["cognitive_load"]

    def start_session(self, session_id: str = "default") -> None:
        sid = session_id or "default"
        with self._lock:
            self.active_session_id = sid
            self._sessions[sid] = {
                "conversation_buffer": [],
                "scratchpad": {},
                "cognitive_load": 0.1,
            }

    def push_turn(
        self,
        role: str,
        content: str,
        agent_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ) -> None:
        turn = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "role": role,
            "content": content,
            "agent_id": agent_id or "user",
            "metadata": metadata or {}
        }
        with self._lock:
            sid = self._resolve_session_id(session_id)
            state = self._ensure_session(sid)
            buf = state["conversation_buffer"]
            buf.append(turn)
            if len(buf) > self.max_context_items:
                buf.pop(0)
            self._update_cognitive_load(sid)

    def set_scratchpad(self, key: str, value: Any, session_id: Optional[str] = None) -> None:
        with self._lock:
            sid = self._resolve_session_id(session_id)
            state = self._ensure_session(sid)
            state["scratchpad"][key] = {
                "value": value,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }
            self._update_cognitive_load(sid)

    def get_scratchpad(self, key: str, default: Any = None, session_id: Optional[str] = None) -> Any:
        with self._lock:
            sid = self._resolve_session_id(session_id)
            state = self._ensure_session(sid)
            entry = state["scratchpad"].get(key)
            if entry:
                return entry.get("value", default)
            return default

    def get_context_snapshot(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            sid = self._resolve_session_id(session_id)
            state = self._ensure_session(sid)
            return {
                "session_id": sid,
                "buffer_depth": len(state["conversation_buffer"]),
                "cognitive_load_score": round(state["cognitive_load"], 3),
                "recent_turns": list(state["conversation_buffer"][-5:]),
                "active_scratchpad_keys": list(state["scratchpad"].keys())
            }

    def _update_cognitive_load(self, session_id: Optional[str] = None) -> None:
        sid = self._resolve_session_id(session_id)
        state = self._ensure_session(sid)
        # Cognitive load estimated by buffer size + scratchpad depth
        load = (len(state["conversation_buffer"]) / self.max_context_items) * 0.6 + (len(state["scratchpad"]) / 20.0) * 0.4
        state["cognitive_load"] = min(1.0, max(0.05, load))

    def clear(self, session_id: Optional[str] = None) -> None:
        with self._lock:
            sid = self._resolve_session_id(session_id)
            state = self._ensure_session(sid)
            state["conversation_buffer"].clear()
            state["scratchpad"].clear()
            state["cognitive_load"] = 0.0

working_memory = WorkingMemory()

