"""Control-plane contracts for Darwin's bounded ReAct loop."""

from __future__ import annotations

from typing import Any


CONTROL_DECLARATIONS = [
    {
        "name": "discover_tools",
        "description": "Kullanılabilir araçların adını ve amacını keşfet; bu çağrı yetki vermez.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": []},
    },
    {
        "name": "update_plan",
        "description": "Görevin çalışma planını güncelle; yan etkili işlem yapmaz.",
        "parameters": {"type": "object", "properties": {"steps": {"type": "array", "items": {"type": "object"}}}, "required": ["steps"]},
    },
    {
        "name": "reflect",
        "description": "Son gözlemi plana kaydet ve bir sonraki adımı belirle.",
        "parameters": {"type": "object", "properties": {"observation": {"type": "string"}, "step_id": {"type": "string"}}, "required": ["observation"]},
    },
    {
        "name": "finish_task",
        "description": "Görevi kanıtla doğrulayarak bitir; başarılı bitiriş için evidence gereklidir.",
        "parameters": {"type": "object", "properties": {"summary": {"type": "string"}, "success": {"type": "boolean"}, "evidence": {"type": "array", "items": {"type": "string"}}}, "required": ["summary", "success", "evidence"]},
    },
]


def validate_finish(summary: Any, success: Any, evidence: Any, pending_steps: int) -> str | None:
    if not isinstance(summary, str) or not summary.strip():
        return "finish_task summary boş olamaz."
    if not isinstance(success, bool):
        return "finish_task success boolean olmalıdır."
    if not isinstance(evidence, list) or any(not isinstance(item, str) or not item.strip() for item in evidence):
        return "finish_task evidence boş olmayan string listesi olmalıdır."
    if success and pending_steps:
        return f"{pending_steps} plan adımı hâlâ tamamlanmadı; önce gözlemle ve doğrula."
    return None
