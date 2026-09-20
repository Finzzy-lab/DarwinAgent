"""
Darwin :: interfaces.gui
---------------------------
"Jarvis" hissi veren minimal masaüstü arayüzü (CustomTkinter).

Yine burada da kural aynı: bu dosya CoreEngine'in İÇİNİ bilmez, sadece
core paketinin dışa açık sınıflarını kullanır. Tüm ağ/LLM/araç mantığı
core/ içinde kalır; burada sadece görsel katman ve olay -> widget
eşlemesi vardır.

Tasarım notları (Jarvis esintisi):
  - Koyu, neredeyse siyah arkaplan + tek bir vurgu rengi (camgöbeği/cyan)
  - Yuvarlatılmış "cam panel" hissi veren kartlar
  - Sağ üstte sağlayıcı/model seçimi, ortada büyük sohbet akışı,
    altta tek satır komut girişi ("konuş" hissi veren yer tutucu metin)
  - Ağ çağrıları (model çekme, sohbet) arka plan thread'inde çalışır;
    ana Tkinter döngüsü asla bloklanmaz.
"""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import (  # noqa: E402
    CoreEngine,
    KNOWN_PROVIDER_TEMPLATES,
    ModelFetcher,
    ModelFetchError,
    ProviderConfig,
    ProviderType,
    build_default_registry,
    config,
)

try:
    import customtkinter as ctk
except ImportError:  # pragma: no cover
    print(
        "customtkinter kurulu değil. Kurmak için: pip install customtkinter\n"
        "(requirements.txt içinde de mevcuttur.)"
    )
    raise

# ---------------------------------------------------------------------
# "Jarvis" renk paleti
# ---------------------------------------------------------------------
BG_COLOR = "#05080a"
PANEL_COLOR = "#0d1418"
ACCENT = "#00e5ff"
ACCENT_DIM = "#0891a8"
TEXT_COLOR = "#d7f7ff"
USER_BUBBLE = "#12232a"
ASSISTANT_BUBBLE = "#071a1e"
ERROR_COLOR = "#ff5c5c"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


class DarwinGUI(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("DARWIN")
        self.geometry("980x680")
        self.configure(fg_color=BG_COLOR)
        self.minsize(760, 520)

        self.engine: CoreEngine | None = None
        self.current_provider: ProviderConfig | None = None
        self._event_queue: "queue.Queue" = queue.Queue()

        self._build_layout()
        self._load_saved_providers()
        self.after(100, self._poll_queue)

    # ------------------------------------------------------------------
    # Arayüz düzeni
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # --- Üst bar: durum + sağlayıcı/model seçimi ---
        top = ctk.CTkFrame(self, fg_color=PANEL_COLOR, corner_radius=0, height=64)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(3, weight=1)

        self.status_dot = ctk.CTkLabel(
            top, text="●", text_color="#555", font=ctk.CTkFont(size=20)
        )
        self.status_dot.grid(row=0, column=0, padx=(20, 6), pady=14)

        ctk.CTkLabel(
            top,
            text="D A R W I N",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=ACCENT,
        ).grid(row=0, column=1, padx=(0, 24), pady=14)

        self.provider_menu = ctk.CTkOptionMenu(
            top,
            values=["Sağlayıcı yükleniyor..."],
            command=self._on_provider_selected,
            fg_color=USER_BUBBLE,
            button_color=ACCENT_DIM,
            button_hover_color=ACCENT,
            width=200,
        )
        self.provider_menu.grid(row=0, column=2, padx=6, pady=14)

        self.model_menu = ctk.CTkOptionMenu(
            top,
            values=["Model bekleniyor..."],
            command=self._on_model_selected,
            fg_color=USER_BUBBLE,
            button_color=ACCENT_DIM,
            button_hover_color=ACCENT,
            width=220,
        )
        self.model_menu.grid(row=0, column=3, padx=6, pady=14, sticky="w")

        add_btn = ctk.CTkButton(
            top,
            text="+ Sağlayıcı",
            width=110,
            fg_color="transparent",
            border_width=1,
            border_color=ACCENT_DIM,
            hover_color=USER_BUBBLE,
            command=self._open_add_provider_dialog,
        )
        add_btn.grid(row=0, column=4, padx=(6, 20), pady=14, sticky="e")

        # --- Orta: sohbet akışı ---
        self.chat_frame = ctk.CTkScrollableFrame(
            self, fg_color=BG_COLOR, scrollbar_button_color=ACCENT_DIM
        )
        self.chat_frame.grid(row=1, column=0, sticky="nsew", padx=16, pady=(12, 0))
        self.chat_frame.grid_columnconfigure(0, weight=1)
        self._chat_row = 0

        self._add_system_line(
            "Darwin çevrimiçi. Yukarıdan bir sağlayıcı ve model seçip konuşmaya başlayın."
        )

        # --- Alt: giriş çubuğu ---
        bottom = ctk.CTkFrame(self, fg_color=PANEL_COLOR, corner_radius=0, height=72)
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.grid_columnconfigure(0, weight=1)

        self.input_box = ctk.CTkEntry(
            bottom,
            placeholder_text="Darwin'e bir şey söyle...",
            fg_color=USER_BUBBLE,
            border_color=ACCENT_DIM,
            text_color=TEXT_COLOR,
            height=40,
        )
        self.input_box.grid(row=0, column=0, padx=(20, 8), pady=16, sticky="ew")
        self.input_box.bind("<Return>", lambda _e: self._on_send())

        send_btn = ctk.CTkButton(
            bottom,
            text="Gönder",
            width=100,
            fg_color=ACCENT_DIM,
            hover_color=ACCENT,
            command=self._on_send,
        )
        send_btn.grid(row=0, column=1, padx=(0, 20), pady=16)

    # ------------------------------------------------------------------
    # Sağlayıcı / model seçimi
    # ------------------------------------------------------------------
    def _load_saved_providers(self) -> None:
        self._provider_lookup: dict[str, ProviderConfig] = {}
        for p in config.load_providers():
            self._provider_lookup[p.name] = p
        for key, template in KNOWN_PROVIDER_TEMPLATES.items():
            label = f"{template.name} (yeni)"
            self._provider_lookup[label] = ProviderConfig(
                name=template.name,
                type=template.type,
                base_url=template.base_url,
                requires_key=template.requires_key,
                extra_headers=dict(template.extra_headers),
            )

        names = list(self._provider_lookup.keys())
        if not names:
            names = ["Sağlayıcı bulunamadı"]
        self.provider_menu.configure(values=names)
        self.provider_menu.set(names[0])
        self._on_provider_selected(names[0])

    def _on_provider_selected(self, label: str) -> None:
        provider = self._provider_lookup.get(label)
        if provider is None:
            return

        if provider.requires_key and not provider.api_key:
            key = self._ask_api_key(provider.name)
            if not key:
                self._add_system_line(f"{provider.name} için anahtar girilmedi.", error=True)
                return
            provider.api_key = key
            config.add_or_update_provider(provider)

        self.current_provider = provider
        self.model_menu.configure(values=["Modeller çekiliyor..."])
        self.model_menu.set("Modeller çekiliyor...")
        self.status_dot.configure(text_color="#e6c200")  # sarı = bağlanıyor

        threading.Thread(target=self._fetch_models_bg, args=(provider,), daemon=True).start()

    def _fetch_models_bg(self, provider: ProviderConfig) -> None:
        fetcher = ModelFetcher()
        try:
            models = fetcher.fetch(provider)
            self._event_queue.put(("models_ok", [m.id for m in models]))
        except ModelFetchError as exc:
            self._event_queue.put(("models_err", str(exc)))

    def _on_model_selected(self, model_id: str) -> None:
        if self.current_provider is None or model_id.startswith("Model"):
            return
        if self.engine is None:
            self.engine = CoreEngine(
                provider=self.current_provider,
                model=model_id,
                tools=build_default_registry(),
            )
        else:
            self.engine.set_provider(self.current_provider, model_id)
        self.status_dot.configure(text_color="#2ecc71")  # yeşil = hazır
        self._add_system_line(f"Bağlandı: {self.current_provider.name} / {model_id}")

    def _open_add_provider_dialog(self) -> None:
        dialog = ctk.CTkInputDialog(
            text="Sağlayıcı adı (ör. 'Ev Sunucum'):", title="Yeni Sağlayıcı"
        )
        name = dialog.get_input()
        if not name:
            return
        base_url_dialog = ctk.CTkInputDialog(
            text="Base URL (ör. https://api.example.com/v1):", title="Base URL"
        )
        base_url = base_url_dialog.get_input()
        if not base_url:
            return
        key_dialog = ctk.CTkInputDialog(
            text="API anahtarı (yoksa boş geçin):", title="API Anahtarı"
        )
        api_key = key_dialog.get_input() or None

        provider = ProviderConfig(
            name=name,
            type=ProviderType.OPENAI_COMPATIBLE,
            base_url=base_url,
            api_key=api_key,
            requires_key=bool(api_key),
        )
        config.add_or_update_provider(provider)
        self._load_saved_providers()

    def _ask_api_key(self, provider_name: str) -> str | None:
        dialog = ctk.CTkInputDialog(
            text=f"{provider_name} için API anahtarınızı girin:", title="API Anahtarı"
        )
        return dialog.get_input()

    # ------------------------------------------------------------------
    # Sohbet
    # ------------------------------------------------------------------
    def _on_send(self) -> None:
        text = self.input_box.get().strip()
        if not text:
            return
        if self.engine is None:
            self._add_system_line("Önce bir sağlayıcı ve model seçin.", error=True)
            return

        self.input_box.delete(0, "end")
        self._add_bubble(text, is_user=True)
        self.status_dot.configure(text_color=ACCENT)  # "düşünüyor" -> parlak cyan

        threading.Thread(target=self._chat_bg, args=(text,), daemon=True).start()

    def _chat_bg(self, text: str) -> None:
        assert self.engine is not None
        for event in self.engine.chat(text):
            self._event_queue.put(("engine_event", event))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._event_queue.get_nowait()
                if kind == "models_ok":
                    values = payload or ["Model bulunamadı"]
                    self.model_menu.configure(values=values)
                    self.model_menu.set(values[0])
                    self._on_model_selected(values[0])
                elif kind == "models_err":
                    self.model_menu.configure(values=["Hata"])
                    self.model_menu.set("Hata")
                    self._add_system_line(f"Model çekilemedi: {payload}", error=True)
                    self.status_dot.configure(text_color=ERROR_COLOR)
                elif kind == "engine_event":
                    self._handle_engine_event(payload)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _handle_engine_event(self, event) -> None:
        if event.type == "assistant_message":
            self._add_bubble(event.text, is_user=False)
            self.status_dot.configure(text_color="#2ecc71")
        elif event.type == "tool_call":
            self._add_system_line(f"⚙ araç çağrısı: {event.tool_name}{event.payload}")
        elif event.type == "tool_result":
            self._add_system_line(f"⚙ {event.tool_name} -> {event.text}")
        elif event.type == "error":
            self._add_system_line(event.text, error=True)
            self.status_dot.configure(text_color=ERROR_COLOR)

    # ------------------------------------------------------------------
    # Sohbet baloncukları
    # ------------------------------------------------------------------
    def _add_bubble(self, text: str, is_user: bool) -> None:
        bubble = ctk.CTkFrame(
            self.chat_frame,
            fg_color=USER_BUBBLE if is_user else ASSISTANT_BUBBLE,
            corner_radius=14,
        )
        bubble.grid(
            row=self._chat_row,
            column=0,
            sticky="e" if is_user else "w",
            padx=8,
            pady=6,
        )
        label = ctk.CTkLabel(
            bubble,
            text=text,
            text_color=TEXT_COLOR if is_user else ACCENT,
            wraplength=560,
            justify="left",
            font=ctk.CTkFont(size=13),
        )
        label.pack(padx=14, pady=10)
        self._chat_row += 1
        self.chat_frame._parent_canvas.yview_moveto(1.0)

    def _add_system_line(self, text: str, error: bool = False) -> None:
        label = ctk.CTkLabel(
            self.chat_frame,
            text=text,
            text_color=ERROR_COLOR if error else "#5f8b93",
            font=ctk.CTkFont(size=11, slant="italic"),
        )
        label.grid(row=self._chat_row, column=0, sticky="w", padx=8, pady=2)
        self._chat_row += 1
        self.chat_frame._parent_canvas.yview_moveto(1.0)


def run() -> None:
    app = DarwinGUI()
    app.mainloop()


if __name__ == "__main__":
    run()
