"""Local task outcome records used to measure and evolve Darwin safely."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


class EvaluationStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "evaluations.jsonl"

    def record(self, *, session_id: str, request: str, success: bool, model: str, steps: int, tool_calls: int, errors: int = 0, changed_files: int = 0) -> dict[str, Any]:
        payload = {
            "id": str(uuid4()), "created_at": datetime.now(timezone.utc).isoformat(),
            "session_id": session_id, "request": request[:2000], "success": bool(success),
            "model": model, "steps": int(steps), "tool_calls": int(tool_calls),
            "errors": int(errors), "changed_files": int(changed_files),
        }
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
        if os.name == "posix":
            self.path.chmod(0o600)
        return payload

    def summary(self) -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        total = len(records)
        successes = sum(bool(item.get("success")) for item in records)
        return {"total": total, "successes": successes, "failures": total - successes, "success_rate": successes / total if total else 0.0}
