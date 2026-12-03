"""Control-plane contracts for Darwin's bounded ReAct loop."""

from __future__ import annotations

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
]
