import json
import os
import tempfile
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional
from .memory_store import resolve_tess_home

REDACTED_KEYS = {
    "secret",
    "password",
    "token",
    "api_key",
    "key_value",
    "value",
    "authorization",
}


def redact_params(data: Any) -> Any:
    """Recursively mask sensitive values in action parameters before logging."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in REDACTED_KEYS or any(s in kl for s in ("secret", "password", "token", "api_key")):
                out[k] = "***REDACTED***"
            else:
                out[k] = redact_params(v)
        return out
    if isinstance(data, list):
        return [redact_params(item) for item in data]
    return data


class ActionAuditLog:
    """Thread-safe JSONL audit log for all dispatched TESS actions."""

    def __init__(self, log_path: Optional[str] = None):
        if log_path is None:
            log_path = os.path.join(resolve_tess_home(), "action_log.jsonl")
        self.log_path = log_path
        parent = os.path.dirname(os.path.abspath(self.log_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.Lock()

    def record(
        self,
        action: str,
        risk_level: str,
        security_verdict: str,
        status: str,
        params: Optional[Dict[str, Any]] = None,
        reason: str = "",
        result_preview: str = "",
        duration_ms: float = 0.0,
        step: Optional[int] = None,
    ) -> Dict[str, Any]:
        entry = {
            "timestamp": datetime.now().isoformat(),
            "step": step,
            "action": action,
            "risk_level": risk_level,
            "security_verdict": security_verdict,
            "status": status,
            "reason": reason,
            "params": redact_params(params or {}),
            "result_preview": str(result_preview or "")[:300],
            "duration_ms": round(float(duration_ms), 2),
        }
        line = json.dumps(entry, default=str) + "\n"
        with self._lock:
            try:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(line)
            except (PermissionError, OSError):
                fallback = os.path.join(tempfile.gettempdir(), "tess_fallback", "action_log.jsonl")
                os.makedirs(os.path.dirname(fallback), exist_ok=True)
                self.log_path = fallback
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(line)
        return entry

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        if not os.path.exists(self.log_path):
            return []
        with self._lock:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        items = []
        for raw in lines[-int(limit):]:
            raw = raw.strip()
            if not raw:
                continue
            try:
                items.append(json.loads(raw))
            except Exception:
                continue
        return items
