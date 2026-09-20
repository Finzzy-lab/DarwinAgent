"""
Darwin :: core.engine
-----------------------
CoreEngine: Darwin'in kalbi.

Bu sınıf hiçbir UI kütüphanesi (Tkinter/PyQt/curses...) İÇE AKTARMAZ ve
hiçbir yerde print()/input() kullanmaz. CLI ve GUI dahil her arayüz,
CoreEngine ile sadece bu dosyada tanımlı temiz Python metodları üzerinden
konuşur:

    engine = CoreEngine(provider, model, tools=build_default_registry())
    for event in engine.chat("Bugün hava nasıl?"):
        ...  # event: EngineEvent (assistant_delta / tool_call / tool_result / done)

Bu ayrım, "Core Engine ile UI katmanını kesin olarak ayır" gereksinimini
karşılar: Core, dışarıya sade veri (dataclass) olay akışı sunar; nasıl
gösterileceğine (terminale yazdırma, PyQt widget'ı güncelleme, JSON API
olarak servis etme...) tamamen arayüz katmanı karar verir.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator, List, Literal, Optional

from .adapters import AdapterError, build_adapter
from .providers import ProviderConfig, ProviderType
from .tools import ToolRegistry


Role = Literal["system", "user", "assistant", "tool"]


@dataclass
class Message:
    role: Role
    content: str
    tool_call_id: Optional[str] = None
    name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "tool_call_id": self.tool_call_id,
            "name": self.name,
        }


@dataclass
class EngineEvent:
    """UI katmanının tüketeceği tek, birleşik olay tipi."""

    type: Literal["assistant_message", "tool_call", "tool_result", "error", "done"]
    text: str = ""
    tool_name: str = ""
    payload: dict = field(default_factory=dict)


DEFAULT_SYSTEM_PROMPT = (
    "Sen Darwin adında, modüler bir kişisel AI ajanısın. "
    "Kısa, net ve yardımcı ol. Bir aracı kullanmadan önce gerçekten "
    "gerekli olup olmadığını değerlendir."
)


class CoreEngine:
    """UI bileşenleri için tek giriş noktası olan temiz Python arabirimi."""

    MAX_TOOL_ITERATIONS = 6

    def __init__(
        self,
        provider: ProviderConfig,
        model: str,
        tools: Optional[ToolRegistry] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        temperature: float = 0.7,
    ):
        self.provider = provider
        self.model = model
        self.tools = tools
        self.temperature = temperature
        self.history: List[Message] = [Message(role="system", content=system_prompt)]
        self._adapter = build_adapter(provider)

    # ------------------------------------------------------------------
    # Yapılandırma - UI, sohbet ortasında sağlayıcı/model değiştirebilir
    # ------------------------------------------------------------------
    def set_provider(self, provider: ProviderConfig, model: str) -> None:
        self.provider = provider
        self.model = model
        self._adapter = build_adapter(provider)

    def set_model(self, model: str) -> None:
        self.model = model

    def reset(self) -> None:
        system = self.history[0]
        self.history = [system]

    def set_system_prompt(self, prompt: str) -> None:
        self.history[0] = Message(role="system", content=prompt)

    # ------------------------------------------------------------------
    # Ana sohbet döngüsü
    # ------------------------------------------------------------------
    def chat(self, user_input: str) -> Iterator[EngineEvent]:
        """Kullanıcı mesajını işler; asistan + (varsa) araç olaylarını
        sırayla üretir (generator). Son olay her zaman type='done' olur.

        UI katmanı bunu şöyle tüketir:
            for event in engine.chat(text):
                if event.type == "assistant_message": ...
                elif event.type == "tool_call": ...
        """
        self.history.append(Message(role="user", content=user_input))

        tools_schema = self._current_tools_schema()

        for _ in range(self.MAX_TOOL_ITERATIONS):
            try:
                response = self._adapter.send(
                    messages=[m.to_dict() for m in self.history],
                    model=self.model,
                    tools_schema=tools_schema,
                    temperature=self.temperature,
                )
            except AdapterError as exc:
                yield EngineEvent(type="error", text=str(exc))
                yield EngineEvent(type="done")
                return

            if response.content:
                self.history.append(Message(role="assistant", content=response.content))
                yield EngineEvent(type="assistant_message", text=response.content)

            if not response.tool_calls:
                break

            # Araç çağrıları varsa: her birini çalıştır, sonucu geçmişe ekle,
            # sonra modele tekrar sor (ReAct tarzı döngü).
            for call in response.tool_calls:
                yield EngineEvent(
                    type="tool_call", tool_name=call.name, payload=call.arguments
                )
                if self.tools is None:
                    result_text = "[tool_error] Bu motor için hiç araç kayıtlı değil."
                else:
                    result_text = self.tools.execute(call.name, call.arguments)

                yield EngineEvent(
                    type="tool_result", tool_name=call.name, text=result_text
                )
                self.history.append(
                    Message(
                        role="tool",
                        content=result_text,
                        tool_call_id=call.id,
                        name=call.name,
                    )
                )
            # döngü tekrar döner: model artık araç sonucunu görüp devam eder
        else:
            yield EngineEvent(
                type="error",
                text="Araç çağrısı döngüsü maksimum tekrar sayısına ulaştı.",
            )

        yield EngineEvent(type="done")

    def chat_sync(self, user_input: str) -> str:
        """Olay akışıyla uğraşmak istemeyen basit istemciler için (ör. betikler)
        tek bir string döndüren kısayol. CLI ve GUI yine de `chat()` generator'ını
        kullanmalı; bu sadece programatik/otomasyon kullanımı içindir.
        """
        final_text = []
        for event in self.chat(user_input):
            if event.type == "assistant_message":
                final_text.append(event.text)
            elif event.type == "error":
                raise RuntimeError(event.text)
        return "\n".join(final_text)

    # ------------------------------------------------------------------
    def _current_tools_schema(self) -> Optional[list]:
        if self.tools is None or not self.tools.list_tools():
            return None
        if self.provider.type == ProviderType.ANTHROPIC:
            return self.tools.to_anthropic_schema_list()
        return self.tools.to_openai_schema_list()
