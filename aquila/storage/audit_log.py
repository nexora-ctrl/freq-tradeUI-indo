"""Mencatat setiap keputusan entry (approve/reject) ke JSONL audit trail."""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict


def record_audit_event(path: str, event: Dict[str, Any]) -> None:
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **event,
        }
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        # Audit log tidak boleh menyebabkan crash eksekusi stop-loss/exit
        pass
