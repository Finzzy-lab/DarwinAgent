"""
Darwin :: core.tools
----------------------
Basit ama genişletilebilir bir "araç" (tool / function-calling) sistemi.

Bir Tool; isim, açıklama, JSON-Schema parametre tanımı ve çalıştırılabilir
bir Python fonksiyonundan oluşur. ToolRegistry bunları toplar ve:
  - LLM'e gönderilecek OpenAI-tarzı "tools" şemasını üretir,
  - LLM bir araç çağırmak istediğinde onu isim + argümanlarla çalıştırır.

Yeni bir araç eklemek için sadece @registry.register ile dekore edilmiş
bir fonksiyon yazmak yeterlidir; Core Engine veya UI katmanında hiçbir
değişiklik gerekmez.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List


@dataclass
class Tool:
    name: str
    description: str
    parameters: Dict[str, Any]  # JSON Schema (type: object, properties: {...})
    func: Callable[..., Any]

    def to_openai_schema(self) -> dict:
        """OpenAI / Anthropic uyumlu 'function' şeması üretir."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def run(self, arguments: dict) -> str:
        try:
            result = self.func(**arguments)
        except Exception as exc:  # araç hatası LLM'e metin olarak geri bildirilir
            return f"[tool_error] {self.name} çalışırken hata oluştu: {exc}"
        if not isinstance(result, str):
            try:
                result = json.dumps(result, ensure_ascii=False, default=str)
            except TypeError:
                result = str(result)
        return result


class ToolRegistry:
    """Kullanılabilir araçların merkezi kaydı."""

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any] | None = None,
    ):
        """Dekoratör: bir Python fonksiyonunu araç olarak kaydeder.

        Kullanım:
            @registry.register("toplama", "İki sayıyı toplar", {
                "type": "object",
                "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                "required": ["a", "b"],
            })
            def add(a: float, b: float) -> float:
                return a + b
        """

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            schema = parameters or {"type": "object", "properties": {}}
            self._tools[name] = Tool(name, description, schema, func)
            return func

        return decorator

    def register_tool(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_tools(self) -> List[Tool]:
        return list(self._tools.values())

    def to_openai_schema_list(self) -> list[dict]:
        return [t.to_openai_schema() for t in self._tools.values()]

    def to_anthropic_schema_list(self) -> list[dict]:
        """Anthropic'in tool şeması OpenAI'dan biraz farklıdır (düz alanlar)."""
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.parameters,
            }
            for t in self._tools.values()
        ]

    def execute(self, name: str, arguments: dict) -> str:
        tool = self.get(name)
        if tool is None:
            return f"[tool_error] '{name}' adında kayıtlı bir araç yok."
        return tool.run(arguments)


def build_default_registry() -> ToolRegistry:
    """Darwin'in varsayılan, güvenli/yerel araç setini oluşturur.

    Bunlar sadece örnektir; kullanıcı kendi araçlarını aynı registry
    üzerinden ekleyebilir (bkz. README "Araç Ekleme").
    """
    registry = ToolRegistry()

    @registry.register(
        "get_current_time",
        "Kullanıcının yerel sunucu saatini ISO-8601 formatında döndürür.",
        {"type": "object", "properties": {}},
    )
    def get_current_time() -> str:
        return _dt.datetime.now().isoformat(timespec="seconds")

    @registry.register(
        "calculate",
        "Basit bir matematiksel ifadeyi güvenli şekilde hesaplar "
        "(ör. '12 * (3 + 4) / 2').",
        {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Hesaplanacak matematiksel ifade",
                }
            },
            "required": ["expression"],
        },
    )
    def calculate(expression: str) -> str:
        allowed = {k: v for k, v in math.__dict__.items() if not k.startswith("_")}
        allowed.update({"abs": abs, "round": round, "min": min, "max": max})
        try:
            # sadece güvenli isimlere izin veren kısıtlı bir eval
            result = eval(expression, {"__builtins__": {}}, allowed)
        except Exception as exc:
            return f"Hesaplama hatası: {exc}"
        return str(result)

    return registry
