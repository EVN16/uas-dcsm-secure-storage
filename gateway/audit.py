import os
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class AuditLogger:
    """Thread-safe structured audit logger writing to JSONL file."""

    def __init__(self, log_file_path: Optional[str] = None):
        env_path = os.getenv("AUDIT_LOG_FILE")
        if log_file_path:
            self.log_file = Path(log_file_path).resolve()
        elif env_path:
            self.log_file = Path(env_path).resolve()
        else:
            project_root = Path(__file__).resolve().parent.parent
            self.log_file = (project_root / "logs" / "audit.jsonl").resolve()

        self._lock = threading.Lock()
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def log_event(
        self,
        username: str,
        action: str,
        resource: str,
        classification: str,
        result: str,
        reason: Optional[str] = None,
    ) -> dict:
        """Record an audit event to logs/audit.jsonl."""
        timestamp = datetime.now(timezone.utc).isoformat()
        entry = {
            "timestamp": timestamp,
            "username": username,
            "action": action.upper(),
            "resource": resource,
            "classification": classification.upper(),
            "result": result.upper(),
        }
        if reason:
            entry["reason"] = reason

        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")

        return entry
