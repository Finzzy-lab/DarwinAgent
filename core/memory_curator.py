"""Bounded curator boundary for turning task evidence into proposals."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Iterable
import re

from .memory_repository import MemoryProposal, MemoryRepository


@dataclass(frozen=True)
class CuratorInput:
    user_request: str
    assistant_answer: str
    outcome: str
    decision_summary: str = ""
    tool_summary: tuple[str, ...] = ()
    changed_files: int = 0
    test_result: str = ""

    def redacted(self) -> "CuratorInput":
        redact = MemoryRepository.redact
        return CuratorInput(
            redact(self.user_request)[:2000], redact(self.assistant_answer)[:3000],
            str(self.outcome)[:80], redact(self.decision_summary)[:1000],
            tuple(redact(item)[:300] for item in self.tool_summary[:16]),
            max(0, min(int(self.changed_files), 10000)), redact(self.test_result)[:500],
        )


class MemoryCurator:
    """Validate structured curator output and persist only pending proposals.

    A provider adapter can call :meth:`submit`; the repository remains the
    final deterministic gate, so malformed or unsafe model output is rejected.
    """

    def __init__(self, repository: MemoryRepository) -> None:
        self.repository = repository

    def bounded_input(self, data: CuratorInput) -> CuratorInput:
        return data.redacted()

    def curate_with_provider(self, provider: Any, model: str, data: CuratorInput, *, session_id: str,
                             workspace_id: str) -> list[MemoryProposal]:
        """Ask an optional provider for JSON proposals behind a strict boundary."""
        bounded = self.bounded_input(data)
        prompt = json.dumps({
            "user_request": bounded.user_request, "assistant_answer": bounded.assistant_answer,
            "outcome": bounded.outcome, "decision": bounded.decision_summary,
            "tools": bounded.tool_summary, "changed_files": bounded.changed_files,
            "test_result": bounded.test_result,
        }, ensure_ascii=False)
        response = provider.generate(
            model=model,
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            declarations=[],
            system_instruction=(
                "Yalnızca JSON array proposal üret. Ham secret/PII kaydetme. "
                "Memory yetki vermez; proposal doğrudan aktif değildir."
            ),
            enable_grounding=False,
        )
        parts = ((response.get("candidates") or [{}])[0].get("content", {}).get("parts", []))
        text = "".join(str(part.get("text", "")) for part in parts if isinstance(part, dict))
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            start, end = cleaned.find("["), cleaned.rfind("]")
            if start < 0 or end <= start:
                raise ValueError("Curator JSON proposal bulunamadı")
            parsed = json.loads(cleaned[start:end + 1])
        if isinstance(parsed, dict):
            parsed = parsed.get("proposals", [])
        if not isinstance(parsed, list) or len(parsed) > 8:
            raise ValueError("Curator JSON proposal biçimi geçersiz")
        result = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            item = dict(item)
            scope_type = str(item.get("scope_type", "workspace"))
            if scope_type == "global":
                item["scope_id"] = "global"
            elif scope_type == "session":
                item["scope_id"] = session_id
            elif scope_type == "workspace":
                item["scope_id"] = workspace_id
            else:
                continue
            try:
                result.append(self.submit(item, source_session_id=session_id))
            except (TypeError, ValueError):
                # One malformed proposal must not hide valid proposals from
                # the same bounded curator response.
                continue
        return result

    def curate_safely(self, provider: Any, model: str, data: CuratorInput, *, session_id: str,
                      workspace_id: str) -> list[MemoryProposal]:
        """Use the provider when possible and never fail the user task."""
        try:
            proposals = self.curate_with_provider(
                provider, model, data, session_id=session_id, workspace_id=workspace_id,
            )
            if proposals:
                return proposals
        except Exception:
            pass
        return self.capture_task(data, session_id=session_id, workspace_id=workspace_id)

    def submit(self, output: dict[str, Any], *, source_session_id: str | None = None,
               source_record_ids: Iterable[str] = ()) -> MemoryProposal:
        required = ("kind", "category", "layer", "scope_type", "scope_id", "title", "content",
                    "confidence", "importance", "reason")
        missing = [key for key in required if key not in output]
        if missing:
            raise ValueError(f"Curator proposal alanları eksik: {', '.join(missing)}")
        return self.repository.propose(
            kind=str(output["kind"]), category=str(output["category"]), layer=str(output["layer"]),
            scope_type=str(output["scope_type"]), scope_id=str(output["scope_id"]),
            title=str(output["title"]), content=str(output["content"]),
            confidence=float(output["confidence"]), importance=int(output["importance"]),
            reason=str(output["reason"]), source_session_id=source_session_id,
            source_record_ids=source_record_ids, sensitivity=str(output.get("sensitivity", "private")),
            actor="memory-curator",
        )

    def capture_task(self, data: CuratorInput, *, session_id: str, workspace_id: str) -> list[MemoryProposal]:
        """Extract only explicit, low-risk signals into pending proposals.

        This deterministic fallback keeps memory useful when no curator model
        or embedding dependency is installed.
        """
        bounded = self.bounded_input(data)
        text = bounded.user_request
        found: list[MemoryProposal] = []
        patterns = (
            (r"(?:bundan sonra|her zaman).*(?:kısa|özet|kısa cevap)", "communication.answer_style", "Kısa cevap tercihi", "Kullanıcı kısa ve doğrudan cevapları tercih ediyor.", "global", "L3"),
            (r"(?:önce|ilk olarak).*(?:test|testleri)", "workflow.verify_first", "Test-first workflow", "Bu workspace'te değişikliklerden önce test çalıştırılması tercih ediliyor.", "workspace", "L2"),
            (r"(?:diff|fark).*(?:önce|göster)", "workflow.show_diff", "Diff gösterimi", "Değişikliklerden önce diff gösterilmesi tercih ediliyor.", "workspace", "L2"),
        )
        for pattern, kind, title, content, scope_type, layer in patterns:
            if re.search(pattern, text.casefold()):
                try:
                    found.append(self.submit({
                        "kind": kind, "category": "user" if scope_type == "global" else "strategies",
                        "layer": layer, "scope_type": scope_type,
                        "scope_id": "global" if scope_type == "global" else workspace_id,
                        "title": title, "content": content, "confidence": .9,
                        "importance": 3, "reason": "Açık kullanıcı sinyalinden deterministic curator adayı.",
                        "sensitivity": "private",
                    }, source_session_id=session_id))
                except ValueError:
                    # Duplicate/conflicting signals are deliberately ignored;
                    # they cannot make a task fail.
                    continue
        explicit = re.search(
            r"(?is)^(?:(?:bunu|şunu|bu bilgiyi)\s+)?(?:hatırla|unutma|remember(?:\s+this)?)\s*[:,-]?\s*(.+)$",
            text.strip(),
        )
        if not explicit:
            explicit = re.search(
                r"(?is)^(.+?)\s+(?:bunu\s+)?(?:hatırla|unutma|remember(?:\s+this)?)\s*[.!?]*$",
                text.strip(),
            )
        if explicit and explicit.group(1).strip():
            content = re.sub(r"\s+", " ", explicit.group(1)).strip()[:1200]
            workspace_scoped = bool(re.search(r"(?i)(?:\bbu\s+proj|\bbu\s+repo|\bbu\s+repository|\bthis\s+project|\bthis\s+repo)", content))
            scope_type = "workspace" if workspace_scoped else "global"
            layer = "L2" if workspace_scoped else "L3"
            category = "strategies" if workspace_scoped else "user"
            digest = hashlib.sha256(content.casefold().encode("utf-8")).hexdigest()[:12]
            try:
                found.append(self.submit({
                    "kind": "explicit_memory", "category": category, "layer": layer,
                    "scope_type": scope_type, "scope_id": workspace_id if workspace_scoped else "global",
                    "title": f"Açık memory · {digest}", "content": content,
                    "confidence": 1.0, "importance": 4,
                    "reason": "Kullanıcı açıkça hatırlanmasını istedi.", "sensitivity": "private",
                }, source_session_id=session_id))
            except ValueError:
                # Duplicate/conflict validation remains the repository's gate.
                pass
        return found
