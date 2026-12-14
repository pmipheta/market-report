"""Small JSON state file so a re-run never sends the same session twice."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parent.parent / "state" / "last_sent.json"


def load(path: Path = STATE_PATH) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def already_sent(session_date: str, path: Path = STATE_PATH) -> bool:
    return load(path).get("session_date") == session_date


def mark_sent(session_date: str, sent_at: datetime, path: Path = STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"session_date": session_date, "sent_at": sent_at.isoformat()}

    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".last_sent.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
