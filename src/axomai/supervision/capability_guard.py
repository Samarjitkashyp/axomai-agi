"""
AxomAI Supervision Engine - Capability-Based Access Control (RBAC) Guard.
Enforces fine-grained cryptographic and capability token verification:
- READ: Telemetry, logs, semantic memory
- WRITE: Compiling artifacts, updating memory
- EXECUTE: Spawning sub-agents, running benchmarks, sandboxed functions
- DELETE: Cache purging, ephemeral artifact unlinking
- NETWORK: Outbound API querying, external radar scans
Prevents unauthorized actions or destructive deletions across all agent operations.
"""

import logging
import posixpath
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from axomai.config import settings

logger = logging.getLogger(__name__)

MAX_TOKEN_TTL_SECONDS: int = 86400  # 24 hours max TTL
SYSTEM_AGENT_IDS: Set[str] = {"master_orchestrator", "system_janitor"}
JANITOR_ALLOWED_RESOURCES: List[str] = ["system_vitals", "storage/temp", "storage/cache", "logs"]


class Capability(str, Enum):
    READ = "READ"
    WRITE = "WRITE"
    EXECUTE = "EXECUTE"
    DELETE = "DELETE"
    NETWORK = "NETWORK"


class CapabilityToken:
    """Security token granting bounded, resource-scoped operational capabilities to an agent."""

    def __init__(
        self,
        agent_id: str,
        capabilities: Set[Capability],
        ttl_seconds: int = 3600,
        allowed_resources: Optional[List[str]] = None,
        task_id: Optional[str] = None,
        user_id: Optional[str] = None,
        is_system_token: bool = False,
    ):
        bounded_ttl = min(max(1, int(ttl_seconds)), MAX_TOKEN_TTL_SECONDS)
        self.token_id = f"cap_{uuid.uuid4().hex}"
        self.agent_id = agent_id
        self.capabilities = capabilities
        self.allowed_resources = list(allowed_resources) if allowed_resources else None
        self.task_id = task_id
        self.user_id = user_id
        self.is_system_token = is_system_token
        self.issued_at = time.time()
        self.expires_at = self.issued_at + bounded_ttl

    def is_valid(self) -> bool:
        return time.time() < self.expires_at

    def has_capability(self, capability: Capability) -> bool:
        return self.is_valid() and capability in self.capabilities

    def is_resource_allowed(self, resource_target: Optional[str]) -> bool:
        if not self.allowed_resources:
            return self.is_system_token
        if not resource_target:
            return False
        raw = resource_target.replace("\\", "/").strip()
        if ".." in raw.split("/"):
            return False
        norm_target = posixpath.normpath(raw).lstrip("./").lower()
        for pat in self.allowed_resources:
            if pat.strip() == "*":
                if self.is_system_token:
                    return True
                continue
            pat_clean = posixpath.normpath(pat.replace("\\", "/").strip().rstrip("*")).lstrip("./").lower()
            if not pat_clean or pat_clean == ".":
                continue
            if norm_target == pat_clean or norm_target.startswith(pat_clean + "/"):
                return True
        return False


class CapabilityGuard:
    """Fine-grained capability verification and authorization perimeter with persistent revocation & audit logs."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or (settings.STORAGE_DIR / "capability_guard.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._tokens: Dict[str, CapabilityToken] = {}
        self._revoked_tokens: Set[str] = set()
        self._init_db()

        # Bootstrap trusted system tokens with <= 24h TTL and least-privilege defaults
        self._master_token_id = self._issue_system_token(
            agent_id="master_orchestrator",
            capabilities=[Capability.READ, Capability.WRITE, Capability.EXECUTE, Capability.DELETE, Capability.NETWORK],
            ttl_seconds=MAX_TOKEN_TTL_SECONDS,
        )
        self._janitor_token_id = self._issue_system_token(
            agent_id="system_janitor",
            capabilities=[Capability.READ, Capability.DELETE],
            ttl_seconds=MAX_TOKEN_TTL_SECONDS,
            allowed_resources=JANITOR_ALLOWED_RESOURCES,
        )

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS revoked_tokens (
                        token_id TEXT PRIMARY KEY,
                        agent_id TEXT NOT NULL,
                        revoked_at TEXT NOT NULL,
                        reason TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS capability_audit_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        token_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        capability TEXT NOT NULL,
                        resource TEXT NOT NULL,
                        granted INTEGER NOT NULL,
                        reason TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
                rows = conn.execute("SELECT token_id FROM revoked_tokens").fetchall()
                self._revoked_tokens = {row["token_id"] for row in rows}

    def _issue_system_token(
        self,
        agent_id: str,
        capabilities: List[Capability],
        ttl_seconds: int = MAX_TOKEN_TTL_SECONDS,
        allowed_resources: Optional[List[str]] = None,
    ) -> str:
        token = CapabilityToken(
            agent_id=agent_id,
            capabilities=set(capabilities),
            ttl_seconds=min(ttl_seconds, MAX_TOKEN_TTL_SECONDS),
            allowed_resources=allowed_resources,
            is_system_token=True,
        )
        with self._lock:
            self._tokens[token.token_id] = token
        return token.token_id

    @property
    def master_token(self) -> str:
        with self._lock:
            tok = self._tokens.get(self._master_token_id)
            if tok is None or not tok.is_valid() or self.is_token_revoked(self._master_token_id):
                self._master_token_id = self._issue_system_token(
                    agent_id="master_orchestrator",
                    capabilities=[Capability.READ, Capability.WRITE, Capability.EXECUTE, Capability.DELETE, Capability.NETWORK],
                    ttl_seconds=MAX_TOKEN_TTL_SECONDS,
                )
            return self._master_token_id

    @property
    def janitor_token(self) -> str:
        with self._lock:
            tok = self._tokens.get(self._janitor_token_id)
            if tok is None or not tok.is_valid() or self.is_token_revoked(self._janitor_token_id):
                self._janitor_token_id = self._issue_system_token(
                    agent_id="system_janitor",
                    capabilities=[Capability.READ, Capability.DELETE],
                    ttl_seconds=MAX_TOKEN_TTL_SECONDS,
                    allowed_resources=JANITOR_ALLOWED_RESOURCES,
                )
            return self._janitor_token_id

    def issue_token(
        self,
        agent_id: str,
        capabilities: List[Capability],
        ttl_seconds: int = 3600,
        allowed_resources: Optional[List[str]] = None,
        task_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> str:
        """Issues a new least-privilege capability token with bounded TTL (<=24h) and optional resource scope."""
        if allowed_resources and any(str(p).strip() == "*" for p in allowed_resources):
            raise ValueError("Least-privilege violation: wildcard '*' resource scope is forbidden.")
        bounded_ttl = min(max(1, int(ttl_seconds)), MAX_TOKEN_TTL_SECONDS)
        token = CapabilityToken(
            agent_id=agent_id,
            capabilities=set(capabilities),
            ttl_seconds=bounded_ttl,
            allowed_resources=allowed_resources,
            task_id=task_id,
            user_id=user_id,
            is_system_token=False,
        )
        with self._lock:
            self._tokens[token.token_id] = token
        return token.token_id

    def is_token_revoked(self, token_id: Optional[str]) -> bool:
        """Checks whether a token has been persistently revoked."""
        if not token_id:
            return False
        with self._lock:
            if token_id in self._revoked_tokens:
                return True
            with self._get_connection() as conn:
                row = conn.execute(
                    "SELECT 1 FROM revoked_tokens WHERE token_id = ?", (token_id,)
                ).fetchone()
                if row:
                    self._revoked_tokens.add(token_id)
                    return True
        return False

    def revoke_token(self, token_id: Optional[str], reason: str = "TOKEN_REVOKED") -> bool:
        """Immediately revokes an active capability token, persists revocation, and logs audit."""
        if not token_id:
            return False
        with self._lock:
            token = self._tokens.pop(token_id, None)
            if token is None:
                return False
            revoked_at = datetime.now(timezone.utc).isoformat()
            self._revoked_tokens.add(token_id)
            with self._get_connection() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO revoked_tokens (token_id, agent_id, revoked_at, reason) VALUES (?, ?, ?, ?)",
                    (token_id, token.agent_id, revoked_at, reason),
                )
                conn.commit()
        self._log_audit(
            token_id,
            token.agent_id,
            Capability.EXECUTE,
            "token_revocation",
            granted=True,
            reason=reason,
        )
        return True

    def verify_capability(
        self,
        token_id: Optional[str],
        required_cap: Capability,
        resource_target: Optional[str] = None,
        caller_agent_id: Optional[str] = None,
        caller_user_id: Optional[str] = None,
        caller_task_id: Optional[str] = None,
    ) -> bool:
        """
        Verifies if the provided token holds the required capability.
        Persists security audit trail for every verification attempt.
        """
        if not token_id:
            self._log_audit(token_id, "ANONYMOUS", required_cap, resource_target, granted=False, reason="INVALID_OR_MISSING_TOKEN")
            return False

        if self.is_token_revoked(token_id):
            self._log_audit(token_id, caller_agent_id or "REVOKED", required_cap, resource_target, granted=False, reason="TOKEN_REVOKED")
            return False

        with self._lock:
            token = self._tokens.get(token_id)

        if token is None:
            self._log_audit(token_id, "ANONYMOUS", required_cap, resource_target, granted=False, reason="INVALID_OR_MISSING_TOKEN")
            return False

        if not token.is_valid():
            self._log_audit(token_id, token.agent_id, required_cap, resource_target, granted=False, reason="TOKEN_EXPIRED")
            return False

        if not token.is_system_token and not caller_agent_id:
            self._log_audit(token_id, token.agent_id, required_cap, resource_target, granted=False, reason="CALLER_AGENT_ID_REQUIRED")
            return False

        if (
            (caller_agent_id and token.agent_id != caller_agent_id)
            or (token.user_id and caller_user_id != token.user_id)
            or (token.task_id and caller_task_id != token.task_id)
        ):
            self._log_audit(token_id, token.agent_id, required_cap, resource_target, granted=False, reason="IDENTITY_BINDING_MISMATCH")
            return False

        if not token.is_resource_allowed(resource_target):
            self._log_audit(token_id, token.agent_id, required_cap, resource_target, granted=False, reason="RESOURCE_SCOPE_DENIED")
            return False

        granted = token.has_capability(required_cap)
        reason = "AUTHORIZED" if granted else "CAPABILITY_DENIED"
        self._log_audit(token_id, token.agent_id, required_cap, resource_target, granted=granted, reason=reason)
        return granted

    def enforce_capability(
        self,
        token_id: Optional[str],
        required_cap: Capability,
        resource_target: Optional[str] = None,
        caller_agent_id: Optional[str] = None,
        caller_user_id: Optional[str] = None,
        caller_task_id: Optional[str] = None,
    ) -> None:
        """
        Enforces capability check; raises PermissionError on violation.
        """
        if not self.verify_capability(
            token_id,
            required_cap,
            resource_target,
            caller_agent_id=caller_agent_id,
            caller_user_id=caller_user_id,
            caller_task_id=caller_task_id,
        ):
            raise PermissionError(
                f"Security Perimeter Violation: Operation requires capability '{required_cap.value}' "
                f"for resource '{resource_target or 'system'}', but token was unauthorized or missing."
            )

    def _log_audit(
        self,
        token_id: Optional[str],
        agent_id: str,
        cap: Capability,
        resource: Optional[str],
        granted: bool,
        reason: str,
    ) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        tok = token_id or "NONE"
        res = resource or "GLOBAL"
        try:
            with self._lock:
                with self._get_connection() as conn:
                    conn.execute(
                        """
                        INSERT INTO capability_audit_log
                        (timestamp, token_id, agent_id, capability, resource, granted, reason)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (timestamp, tok, agent_id, cap.value, res, 1 if granted else 0, reason),
                    )
                    conn.commit()
        except Exception as exc:
            logger.error("Failed to persist capability audit log: %s", exc, exc_info=True)

    def get_security_audit_log(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns recent persistent capability audit records in chronological order."""
        bounded_limit = max(1, int(limit))
        with self._lock:
            with self._get_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT timestamp, token_id, agent_id, capability, resource, granted, reason
                    FROM capability_audit_log
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (bounded_limit,),
                ).fetchall()
        records = [
            {
                "timestamp": r["timestamp"],
                "token_id": r["token_id"],
                "agent_id": r["agent_id"],
                "capability": r["capability"],
                "resource": r["resource"],
                "granted": bool(r["granted"]),
                "reason": r["reason"],
            }
            for r in reversed(rows)
        ]
        return records


capability_guard = CapabilityGuard()

