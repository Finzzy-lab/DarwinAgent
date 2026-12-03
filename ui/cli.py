#!/usr/bin/env python3
"""
darwin_cli.py — Darwin için Claude Code / Hermes tarzı CLI.

Tasarım : agent_cli.py (karşılama paneli, durum çubuğu, ● araç çağrıları, ⎿ sonuçlar,
          diff / bash / görev panelleri, izin paneli, akan Markdown yanıt)
Backend : eski CLI'daki DarwinRuntime + AgentEvent akışı (core.*)

Event → arayüz eşlemesi
    assistant_delta  -> akan Markdown (● balonu) + token tahmini
    decision         -> ✻ karar satırı
    step             -> spinner etiketi (tur n/m)
    plan             -> "Görevler" paneli (runtime.agent.current_plan)
    tool_call        -> ● araç(arg)
    tool_result      -> ⎿ özet  |  diff paneli  |  bash paneli
    error            -> ⚠ sağlayıcı hatası satırı
    model_fallback   -> ↺ model değişikliği satırı
    completed        -> spinner etiketi
    approve()        -> ⚠ İzin gerekli paneli (Live geçici durdurulur)
"""
from __future__ import annotations

import argparse
import hmac
import json
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from getpass import getpass, getuser
from pathlib import Path
from typing import Any, Iterator

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import Condition
from prompt_toolkit.filters.app import has_focus
from prompt_toolkit.shortcuts import choice
from prompt_toolkit.styles import Style as PTStyle
from prompt_toolkit.layout.containers import FloatContainer, HSplit
from prompt_toolkit.layout.menus import CompletionsMenu
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt
from rich.rule import Rule
from rich.spinner import Spinner
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from core.agent import Agent
from core.authorization import AuthorizationError, SectionAuthorizer
from core.config import Settings, save_model_to_dotenv
from core.decision import DecisionEngine
from core.event_bus import EventBus
from core.doctor import run_doctor
from core.events import AgentEvent
from core.gemini import GeminiError, ModelInfo
from core.provider import Provider
from core.provider_factory import create_provider
from core.runtime import DarwinRuntime

# ───────────────────────────── Ayarlar ──────────────────────────────
DARWIN_VERSION = "0.8.4"
ACCENT = "#33d6c9"     # ana renk  (agent_cli.py'de turuncuydu; buradan değiştirin)
ACCENT_2 = "#8a63d2"   # ikincil renk

# NOT: rich'te "bold accent" gibi tema adı + öznitelik karışımı çalışmaz;
#      bu yüzden birleşik stiller ayrı tema adı olarak tanımlı.
theme = Theme(
    {
        "accent": ACCENT,
        "accent.bold": f"bold {ACCENT}",
        "accent2": ACCENT_2,
        "dim": "grey50",
        "muted": "grey30",
        "ok": "green",
        "warn": "yellow",
        "err": "red",
        "tool": "bold white",
        "prompt": f"bold {ACCENT}",
        "pill": f"black on {ACCENT}",
        "thought": "italic grey50",
    }
)
console = Console(theme=theme, highlight=False)

# Arayüz tercihleri
SHOW_DECISION_LINE = False   # True: her turda "✻ karar · …" satırını akışa da bas
PLAN_MIN_STEPS = 2           # Bu sayıdan az adımlı planlar için "Görevler" paneli gösterilmez

PT_STYLE = PTStyle.from_dict({"prompt": f"bold {ACCENT}", "placeholder": "#6b6b6b"})

# ───────────────────────────── Küçük yardımcılar ────────────────────
def gradient(text: str, c1=(51, 214, 201), c2=(138, 99, 210)) -> Text:
    out = Text()
    n = max(len(text) - 1, 1)
    for i, ch in enumerate(text):
        r, g, b = (int(c1[k] + (c2[k] - c1[k]) * i / n) for k in range(3))
        out.append(ch, style=f"bold rgb({r},{g},{b})")
    return out


BANNER = [
    "█▀▄ ▄▀█ █▀█ █ █ █ █ █▄ █",
    "█▄▀ █▀█ █▀▄ ▀▄▀▄▀ █ █ ▀█",
]


def short_path(p: Any) -> str:
    s, home = str(p), str(Path.home())
    return "~" + s[len(home):] if s.startswith(home) else s


def clip(s: str, n: int) -> str:
    s = s.replace("\n", " ⏎ ")
    return s if len(s) <= n else s[: n - 1] + "…"


def fmt_tokens(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def T(value: Any, style: str = "") -> Text:
    """Rich markup'ı devre dışı bırakan güvenli metin (araç/model çıktıları için)."""
    return Text(str(value), style=style)


def note_ok(msg: str) -> None:
    console.print(Text.assemble(("✔ ", "ok"), msg))


def note_warn(msg: str) -> None:
    console.print(Text.assemble(("⚠ ", "warn"), msg))


def note_err(msg: str) -> None:
    console.print(Text.assemble(("✘ ", "err"), (msg, "err")))


def note_dim(msg: str) -> None:
    console.print(Text(msg, style="dim"))


def panel(title: str, body: Any, border: str = "grey42") -> Panel:
    return Panel(body, title=f"[tool]{escape(title)}[/]", title_align="left",
                 border_style=border, box=box.ROUNDED)


def kv_table(rows: list[tuple[str, Any]]) -> Table:
    t = Table.grid(padding=(0, 2))
    t.add_column(style="dim", no_wrap=True)
    t.add_column()
    for k, v in rows:
        t.add_row(T(k), T(v))
    return t


def data_table(*columns: str) -> Table:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    for i, c in enumerate(columns):
        t.add_column(c, style="accent" if i == 0 else "", overflow="fold")
    return t


def assistant_block(md: str) -> Table:
    """Claude Code tarzı asılı madde imi: ● + Markdown."""
    g = Table.grid(padding=(0, 1), expand=True)
    g.add_column(width=1, no_wrap=True)
    g.add_column(ratio=1)
    g.add_row(Text("●", style="accent2"), Markdown(md))
    return g


# ───────────────────────────── Araç çağrısı / sonuç biçimleme ───────
_PRIMARY_KEYS = ("command", "cmd", "path", "file_path", "filepath", "file", "query",
                 "pattern", "url", "checkpoint_id", "name", "text", "prompt")
_SHELL_HINTS = ("terminal", "bash", "shell", "exec", "command")
_QUIET_HINTS = ("read", "fetch", "search", "grep", "list", "find", "browse",
                "memory", "skill", "glob", "open")
_FULL_OUTPUT_TOOLS = {"list_files", "read_file"}
_MAX_VISIBLE_RESULT_LINES = 1000


def pick_arg(args: Any, *keys: str) -> str:
    if isinstance(args, dict):
        for k in keys:
            if args.get(k) not in (None, ""):
                return str(args[k])
    return ""


def summarize_args(args: Any) -> str:
    if args is None or args == "":
        return ""
    if isinstance(args, dict):
        for k in _PRIMARY_KEYS:
            if args.get(k) not in (None, ""):
                return clip(str(args[k]), 80)
        return clip(", ".join(f"{k}={clip(str(v), 24)}" for k, v in args.items()), 80)
    return clip(str(args), 80)


def result_text(result: dict) -> str:
    body = result.get("result")
    if body is None:
        return ""
    if isinstance(body, str):
        return body
    try:
        return json.dumps(body, ensure_ascii=False, indent=2, default=str)
    except (TypeError, ValueError):
        return str(body)


def looks_like_diff(text: str) -> bool:
    lines = text.splitlines()
    return any(l.startswith("@@") for l in lines) or (
        any(l.startswith("--- ") for l in lines) and any(l.startswith("+++ ") for l in lines)
    )


def result_lines(name: str, text: str) -> list[str]:
    lines = text.rstrip().splitlines()
    if not lines:
        return ["tamamlandı"]
    if len(lines) <= 3:
        return [clip(l, 110) for l in lines]
    if name.lower() in _FULL_OUTPUT_TOOLS:
        visible = lines[:_MAX_VISIBLE_RESULT_LINES]
        if len(lines) > _MAX_VISIBLE_RESULT_LINES:
            visible.append(f"… +{len(lines) - _MAX_VISIBLE_RESULT_LINES} satır güvenli çıktı sınırı nedeniyle gizlendi")
        return visible
    if any(h in name.lower() for h in _QUIET_HINTS):
        return [f"{len(lines)} satır döndü"]
    return [clip(l, 110) for l in lines[:3]] + [f"… +{len(lines) - 3} satır"]


def print_result_lines(lines: list[str], style: str = "dim") -> None:
    for i, ln in enumerate(lines):
        console.print(T(("  ⎿  " if i == 0 else "     ") + ln, style))


def diff_panel(title: str, diff: str) -> Panel:
    syn = Syntax(diff, "diff", theme="ansi_dark", line_numbers=False, word_wrap=True)
    return panel(f"Diff {title}".strip(), syn)


def shell_panel(cmd: str, output: str, code: Any) -> Panel:
    lines = output.rstrip().splitlines()
    limit = 18
    parts: list[Any] = []
    if cmd:
        parts.append(Text.assemble(("$ ", "accent"), (cmd, "bold")))
    if lines:
        parts.append(T("\n".join(lines[:limit]), "grey70"))
        if len(lines) > limit:
            parts.append(T(f"… +{len(lines) - limit} satır", "dim"))
    else:
        parts.append(T("(çıktı yok)", "dim"))
    subtitle = None
    if isinstance(code, int):
        subtitle = Text("✔ exit 0", style="ok") if code == 0 else Text(f"✘ exit {code}", style="err")
    return Panel(Group(*parts), title="[tool]Terminal[/]", subtitle=subtitle, title_align="left",
                 subtitle_align="right", border_style="grey42", box=box.ROUNDED)


_DONE_MARKS = ("✓", "✔", "☒", "[x]", "[X]")
_ACTIVE_MARKS = ("→", "▶", "◐", "[~]", "[>]")


def plan_panel(plan: Any, *, detailed: bool = False) -> Panel:
    rows, done = [], 0
    lines = [str(l) for l in plan.display_lines()]
    for line in lines:
        if any(m in line for m in _DONE_MARKS):
            done += 1
            rows.append(T(line, "dim"))
        elif any(m in line for m in _ACTIVE_MARKS):
            rows.append(T(line, "accent.bold"))
        else:
            rows.append(T(line))
    title = f"Görevler · {done}/{len(lines)}"
    if detailed:  # :plan komutunda status ve id de görünür
        title += f" · {plan.status} · {str(plan.id)[:8]}"
    return panel(title, Group(*rows), border="accent2")


# ───────────────────────────── Karşılama + durum çubuğu ─────────────
def render_welcome(settings: Settings, runtime: DarwinRuntime) -> None:
    tools = runtime.tools.declarations()
    tool_names = ", ".join(str(t["name"]) for t in tools) or "yok"
    if len(tool_names) > 60:
        tool_names = tool_names[:57].rsplit(",", 1)[0] + ", ..."
    sources = runtime.skill_registry.source_counts()
    skills = ", ".join(f"{k}: {v}" for k, v in sources.items()) or "yok"

    try:
        user = getuser()
    except Exception:  # noqa: BLE001
        user = "dev"

    left = Group(
        T(f"\nHoş geldin, {user}!\n", "bold"),
        Group(*[gradient(l) for l in BANNER]),
        Text(""),
        T(f"Darwin-Agent v{DARWIN_VERSION}", "accent.bold"),
        T(f"{runtime.model} · {settings.provider}", "dim"),
        T(short_path(settings.workspace), "dim"),
    )

    info = Table.grid(padding=(0, 1))
    info.add_column(style="dim", no_wrap=True)
    info.add_column()
    info.add_row("Araçlar", T(f"{len(tools)} · {tool_names}"))
    info.add_row("Skill'ler", T(f"{len(runtime.skill_registry.skills)} · {skills}"))
    info.add_row("Hafıza", T(f"{sum(runtime.memory.counts().values())} kayıt · {getattr(runtime.agent, 'memory_mode', 'full')}"))
    info.add_row("Sandbox", T("açık" if settings.terminal_sandbox else "kapalı"))

    tips = Table.grid(padding=(0, 1))
    tips.add_column(style="accent", no_wrap=True)
    tips.add_column()
    for cmd, desc in (("/help", "komutları göster"), ("/plan", "aktif görev planı"),
                      ("/tools", "kullanılabilir araçlar"), ("/skills", "indekslenmiş skill'ler"),
                      ("exit", "çıkış")):
        tips.add_row(cmd, desc)

    right = Group(T("Durum", "accent.bold"), info, Text(""), T("Komutlar", "accent.bold"), tips)

    grid = Table.grid(expand=True, padding=(0, 3))
    grid.add_column(ratio=1, justify="center")
    grid.add_column(ratio=1)
    grid.add_row(left, right)
    console.print(Panel(grid, title=f"[accent]✻ Darwin-Agent[/] [dim]v{DARWIN_VERSION}[/]",
                        title_align="left", border_style="accent", box=box.ROUNDED, padding=(0, 2)))
    note_dim("  ? yardım için :help  ·  Ctrl+C iptal  ·  Ctrl+D çıkış\n")


def render_statusbar(settings: Settings, runtime: DarwinRuntime, decision: dict | None = None) -> None:
    sid = str(getattr(runtime.agent, "session_id", "local-session"))
    msgs = len(getattr(runtime.agent, "contents", ()))

    left = Text()
    left.append(f" {runtime.model} ", style="pill")
    left.append(f"  {short_path(settings.workspace)}", style="dim")
    left.append(f"  ◈ {sid[:12]}", style="accent2")

    right = Text()
    if decision:  # son turun karar özeti (akışta değil, burada gösterilir)
        risk = str(decision.get("risk_level", "low"))
        right.append(str(decision.get("task_type", "general")), style="dim")
        right.append(" · ", style="dim")
        right.append(risk, style={"low": "ok", "medium": "warn", "high": "err"}.get(risk, "dim"))
        n_tools = len(decision.get("selected_tools", ()) or ())
        if n_tools:
            right.append(f" · {n_tools} araç", style="dim")
        right.append("  ·  ", style="dim")
    right.append(f"{msgs} msg", style="dim")
    right.append("  ·  ", style="dim")
    right.append("sandbox on" if settings.terminal_sandbox else "sandbox off", style="dim")
    right.append("  ·  ", style="dim")
    right.append(str(settings.permission_mode), style="dim")

    grid = Table.grid(expand=True)
    grid.add_column(justify="left")
    grid.add_column(justify="right")
    grid.add_row(left, right)
    console.print(grid)


# ───────────────────────────── Canlı arayüz (event + onay) ──────────
class DarwinUI:
    """AgentEvent'leri ve onay isteklerini agent_cli.py tasarımına çevirir.

    Tek bir geçici (transient) Live yalnızca spinner + o an akan metni gösterir;
    kalıcı çıktılar (araç satırları, paneller) Live'ın üstüne console.print ile basılır.
    """

    def __init__(self) -> None:
        self.runtime: DarwinRuntime | None = None
        self.approval_handler: Any | None = None
        self._live: Live | None = None
        self._spinner = Spinner("dots", style="accent")
        self._pending: dict[str, list[Any]] = {}
        self.last_decision: dict[str, Any] | None = None
        self.interrupted = False
        self._reset()

    def bind(self, runtime: DarwinRuntime) -> None:
        self.runtime = runtime

    def _reset(self) -> None:
        self._buffer = ""
        self._shown = ""
        self._chars = 0
        self._tools = 0
        self._label = "Düşünüyor"
        self._step = ""
        self._tail_streamed = False
        self._started = time.monotonic()
        self._pending.clear()

    # ── Live yönetimi ──
    def _render(self) -> Group:
        bits = [f"{int(time.monotonic() - self._started)}s"]
        if self._step:
            bits.append(self._step)
        if self._chars:
            bits.append(f"↓ ~{fmt_tokens(self._chars // 4)} token")
        bits.append("Ctrl+C iptal")
        self._spinner.update(text=Text.assemble((f"{self._label}… ", "accent"),
                                                (f"({' · '.join(bits)})", "dim")))
        parts: list[Any] = []
        if self._buffer.strip():
            parts.append(assistant_block(self._buffer))
        parts.append(self._spinner)
        return Group(*parts)

    def _start_live(self) -> None:
        self._live = Live(get_renderable=self._render, console=console, refresh_per_second=12,
                          transient=True, vertical_overflow="visible")
        self._live.start()

    def _stop_live(self) -> None:
        if self._live is not None:
            self._live.stop()
            self._live = None

    @contextmanager
    def _paused(self) -> Iterator[None]:
        was_live = self._live is not None
        if was_live:
            self._flush_text()
            self._stop_live()
        try:
            yield
        finally:
            if was_live:
                self._start_live()

    def _flush_text(self) -> None:
        text = self._buffer.strip()
        if text:
            console.print(assistant_block(text))
        self._buffer = ""

    # ── Tur yaşam döngüsü ──
    def begin_turn(self) -> None:
        self._reset()
        self.interrupted = False
        console.print()
        self._start_live()

    def end_turn(self, answer: str | None = None, outcome: str = "done") -> None:
        try:
            self._flush_text()
            # Yanıt akıtılmadıysa (stream yok / son adım araçsa) nihai cevabı bas.
            if outcome == "done" and answer and not self._tail_streamed:
                text = answer.strip()
                if text and text not in self._shown:
                    self._chars = max(self._chars, len(text))
                    console.print(assistant_block(text))
        finally:
            self._stop_live()
        secs = time.monotonic() - self._started
        if outcome == "interrupted":
            console.print(T("  ⎿ Kullanıcı tarafından kesildi\n", "warn"))
        elif outcome == "error":
            console.print()
        else:
            extra = f" · {self._tools} araç" if self._tools else ""
            note_dim(f"  ✓ tamamlandı · {secs:.1f}s · ~{fmt_tokens(self._chars // 4)} token{extra}\n")

    # ── Runtime callback: izin ──
    def approve(self, summary: str) -> bool:
        if self.approval_handler is not None:
            return bool(self.approval_handler(summary))
        with self._paused():
            body = Group(T(summary), Text(""),
                         Text.assemble(("e", "accent"), " evet, izin ver   ", ("h", "accent"), " hayır, reddet"))
            console.print(Panel(body, title="[warn]⚠ İzin gerekli[/]", title_align="left",
                                border_style="yellow", box=box.ROUNDED))
            try:
                answer = Prompt.ask("[prompt]İzin verilsin mi?[/]", choices=["e", "h"], default="h",
                                    case_sensitive=False, console=console)
            except (EOFError, KeyboardInterrupt):
                self.interrupted = True
                return False
        return answer.lower() == "e"

    # ── Runtime callback: event ──
    def on_event(self, event: AgentEvent) -> None:
        kind, data = event.kind, (event.data or {})

        if kind == "assistant_delta":
            text = str(data.get("text", ""))
            if text:
                self._buffer += text
                self._shown += text
                self._chars += len(text)
                self._tail_streamed = True
                self._label = "Yanıt yazıyor"

        elif kind == "decision":
            self.last_decision = dict(data)
            if SHOW_DECISION_LINE:
                tools = ", ".join(data.get("selected_tools", ())) or "yok"
                self._flush_text()
                console.print(Text.assemble(
                    ("✻ ", "accent2"),
                    (f"karar · {data.get('task_type', 'general')} · risk={data.get('risk_level', 'low')}"
                     f" · araç: {tools}", "thought")))
            self._label = "Planlıyor"

        elif kind == "step":
            self._step = f"tur {data.get('step', '?')}/{data.get('max_steps', '?')}"

        elif kind == "plan":
            self._flush_text()
            self._tail_streamed = False
            plan = getattr(getattr(self.runtime, "agent", None), "current_plan", None)
            if plan and len(list(plan.display_lines())) >= PLAN_MIN_STEPS:
                console.print(plan_panel(plan))
            self._label = "Plan hazırlandı"

        elif kind == "tool_call":
            self._flush_text()
            self._tail_streamed = False
            self._tools += 1
            name = str(data.get("name", "tool"))
            args = next((data[k] for k in ("args", "arguments", "input", "params") if k in data), None)
            self._pending.setdefault(name, []).append(args)
            line = Text.assemble(("● ", "ok"), (name, "tool"))
            if (arg := summarize_args(args)):
                line.append(f"({arg})", style="dim")
            console.print(line)
            self._label = f"{name} çalışıyor"

        elif kind == "tool_result":
            self._flush_text()
            self._tail_streamed = False
            name = str(data.get("name", "tool"))
            stack = self._pending.get(name)
            args = stack.pop(0) if stack else None
            self._show_tool_result(name, args, data.get("result", {}))
            self._label = "Sonucu değerlendiriyor"

        elif kind == "error":
            self._flush_text()
            detail = data.get("error") or data.get("message")
            msg = f"sağlayıcı hatası · tur {data.get('step', '?')}" + (f" · {clip(str(detail), 90)}" if detail else "")
            console.print(Text.assemble(("  ⚠ ", "warn"), (msg, "dim")))
            self._label = "Yeniden deniyor"

        elif kind == "model_fallback":
            self._flush_text()
            note_dim(f"  ↺ route modeli başarısız; varsayılan modele dönülüyor: {data.get('model', '?')}")

        elif kind == "completed":
            self._label = "Yanıt tamamlandı"

    def _show_tool_result(self, name: str, args: Any, result: Any) -> None:
        if not isinstance(result, dict):
            result = {"result": result}
        if result.get("error"):
            print_result_lines([f"✘ {clip(str(result['error']), 110)}"], style="err")
            return
        text = result_text(result)
        lname = name.lower()
        if text and looks_like_diff(text):
            console.print(diff_panel(pick_arg(args, "path", "file_path", "file"), text))
        elif any(h in lname for h in _SHELL_HINTS):
            code = next((result[k] for k in ("exit_code", "returncode", "code") if k in result), None)
            console.print(shell_panel(pick_arg(args, "command", "cmd"), text, code))
        else:
            print_result_lines(result_lines(name, text))


# ───────────────────────────── Model seçimi ─────────────────────────
def choose_model(models: list[ModelInfo]) -> str:
    if not models:
        raise RuntimeError("Sağlayıcı metin üreten bir LLM döndürmedi.")
    console.print(T("\nModel seçin (↑/↓, Enter):", "accent.bold"))
    values = [(m.model_id, m.display_name or m.model_id) for m in models]
    try:
        selected = choice("", options=values, default=values[0][0], symbol=">")
    except (EOFError, KeyboardInterrupt):
        selected = None
    if selected:
        return selected

    table = data_table("#", "Model")
    for i, m in enumerate(models, 1):
        table.add_row(T(i), T(m.display_name or m.model_id))
    console.print(table)
    while True:
        try:
            raw = input("Model numarası (varsayılan 1): ").strip() or "1"
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError("Model seçilmedi.") from None
        try:
            return models[int(raw) - 1].model_id
        except (ValueError, IndexError):
            note_err("Geçersiz seçim.")


def choose_saved_or_new(settings: Settings, client: Provider) -> str:
    if settings.model:
        note_ok(f"Kayıtlı model kullanılıyor: {settings.model}")
        return settings.model
    selected = choose_model(client.list_models())
    save_model_to_dotenv(settings.config_path or (settings.workspace / ".env"), selected, settings.provider)
    note_ok(f"Model .env dosyasına kaydedildi: {selected}")
    return selected


def switch_model(settings: Settings, runtime: DarwinRuntime) -> str:
    selected = choose_model(runtime.client.list_models())
    save_model_to_dotenv(settings.config_path or (settings.workspace / ".env"), selected, settings.provider)
    runtime.set_model(selected)
    note_ok(f"Model değiştirildi: {selected}")
    return selected


# ───────────────────────────── Section yetkilendirme ────────────────
def configure_section_authorization(settings: Settings, tools: Any, agent: Agent) -> bool:
    """Yapılandırılmış sırrı section-kapsamlı bir bilete çevirir."""
    if not settings.auth_secret:
        return True
    try:
        authorizer = SectionAuthorizer(settings.auth_secret)
    except AuthorizationError as exc:
        note_err(f"Yetkilendirme ayarı geçersiz: {exc}")
        return False
    try:
        entered = getpass("Section yetkilendirme parolası: ")
    except (EOFError, KeyboardInterrupt):
        return False
    if not hmac.compare_digest(entered.encode(), settings.auth_secret.encode()):
        note_err("Yetkilendirme reddedildi.")
        return False
    ticket = authorizer.issue(agent.session_id, tools.approval_tool_names() + ("memory_write",))
    tools.authorizer = authorizer
    tools.set_section_ticket(agent.session_id, ticket)
    note_ok("Section yetkilendirmesi etkin.")
    return True


# ───────────────────────────── LLM'siz analiz / doctor ──────────────
def decision_payload(decision: Any, *, with_profile: bool = False) -> dict[str, Any]:
    payload = {
        "task_type": decision.task_type,
        "complexity": decision.complexity,
        "risk_level": decision.risk_level,
        "mode": decision.mode,
        "selected_tools": list(decision.selected_tools),
        "requires_approval": decision.requires_approval,
        "network_access": decision.network_access,
        "sandbox_required": decision.sandbox_required,
        "memory_categories": list(decision.memory_categories),
    }
    if with_profile:
        payload["skill_profile"] = decision.skill_profile
    payload["reasons"] = list(decision.reasons)
    return payload


def analyze_only(prompt: str) -> int:
    """Çıktı script'lerde kullanılabilsin diye düz JSON basılır (rich yok)."""
    print(json.dumps(decision_payload(DecisionEngine().analyze(prompt)), ensure_ascii=False, indent=2))
    return 0


def run_doctor_cli(settings: Settings) -> int:
    diagnostics = run_doctor(settings)
    table = data_table("", "Kontrol", "Detay")
    for item in diagnostics:
        table.add_row(Text("✔" if item.ok else "✘", style="ok" if item.ok else "err"),
                      T(item.name), T(item.detail))
    console.print(panel("Darwin doctor", table))
    return 0 if all(i.ok for i in diagnostics) else 1


# ───────────────────────────── Komutlar ─────────────────────────────
COMMAND_HELP: list[tuple[str, str]] = [
    ("/status", "sağlayıcı, model, workspace, hafıza ve izin durumu"),
    ("/model", "modeli değiştir"),
    ("/clear", "yeni section başlat (bağlam ve izinler sıfırlanır)"),
    ("/reload", "skill ve public-API entegrasyonlarını yenile"),
    ("/sessions", "kayıtlı oturumlar"),
    ("/resume <id>", "oturumu sürdür"),
    ("/decision <istek>", "LLM'siz karar analizi"),
    ("/plan", "aktif görev planı"),
    ("/diff [checkpoint]", "checkpoint farkı"),
    ("/rollback <checkpoint>", "checkpoint'e geri dön"),
    ("/memory <sorgu>", "yerel hafıza araması"),
    ("/memory-mode [mod]", "memory personalization modunu görüntüle/değiştir"),
    ("/memory-list", "aktif saved memory kayıtları"),
    ("/memory-edit <id> <metin>", "saved memory içeriğini düzenle"),
    ("/memory-suppress <id>", "memory’yi bir daha context’e alma"),
    ("/memory-unsuppress <id>", "memory kullanımını yeniden aç"),
    ("/memory-proposals", "bekleyen hafıza adayları"),
    ("/memory-approve <id>", "hafıza adayını onayla"),
    ("/memory-reject <id>", "hafıza adayını reddet"),
    ("/memory-forget <id>", "hafızayı unut"),
    ("/memory-restore <id>", "hafızayı geri getir"),
    ("/memory-history <id>", "hafıza geçmişi"),
    ("/memory-stats", "hafıza istatistikleri"),
    ("/memory-summary", "hafıza özetini göster"),
    ("/memory-migrate", "JSONL hafıza migrasyonu"),
    ("/memory-export <dosya>", "hafıza dışa aktarımı"),
    ("/memory-import <dosya>", "hafıza içe aktarımı"),
    ("/profile", "öğrenilen tercihler"),
    ("/confirm <id>", "tercihi doğrula"),
    ("/forget <id>", "tercihi unut"),
    ("/evaluations", "görev değerlendirme özeti"),
    ("/experiments", "strateji deneyleri"),
    ("/tools", "kayıtlı araçlar"),
    ("/skills", "indekslenmiş skill'ler"),
    ("/feedback iyi|kötü [not]", "geri bildirim kaydet"),
    ("exit", "çıkış"),
]

ALIASES = {
    ":durum": ":status", ":model-değiştir": ":model", ":temizle": ":clear", ":new": ":clear",
    ":yenile": ":reload", ":yardım": ":help", ":oturumlar": ":sessions", ":profil": ":profile",
    ":learned": ":profile", ":öğrenilenler": ":profile", ":unut": ":forget", ":ölçüm": ":evaluations",
    ":metrics": ":evaluations", ":deneyler": ":experiments", ":stratejiler": ":experiments",
    ":araçlar": ":tools", ":görev": ":plan", ":skill'ler": ":skills", ":skilller": ":skills",
}

class SlashCommandCompleter(Completer):
    """Show every command after '/' and narrow the menu as text is typed."""

    def __init__(self, commands: list[tuple[str, str]]) -> None:
        self.commands = tuple((command.split(" ", 1)[0], description) for command, description in commands if command.startswith("/"))

    def get_completions(self, document: Any, complete_event: Any):
        prefix = document.text_before_cursor
        if not prefix.startswith("/") or " " in prefix:
            return
        lowered = prefix.casefold()
        for command, description in self.commands:
            if command.casefold().startswith(lowered):
                yield Completion(command, start_position=-len(prefix), display=command, display_meta=description)


COMMAND_COMPLETER = SlashCommandCompleter(COMMAND_HELP)


class DarwinPromptSession(PromptSession):
    """Prompt session whose completion popup prefers the space above input."""

    def _create_layout(self):
        layout = super()._create_layout()

        hidden_completion_filter = Condition(lambda: False)

        def tune(container: Any) -> None:
            if isinstance(container, FloatContainer):
                for floating in container.floats:
                    if type(floating.content).__name__ in {"CompletionsMenu", "MultiColumnCompletionsMenu"}:
                        # The stock menu is a cursor-relative float. Hide it;
                        # we render one as a normal row above the input box.
                        from prompt_toolkit.layout.containers import ConditionalContainer
                        floating.content = ConditionalContainer(floating.content, hidden_completion_filter)
                    elif floating.ycursor:
                        floating.allow_cover_cursor = True
                    tune(floating.content)
            get_children = getattr(container, "get_children", None)
            if callable(get_children):
                for child in get_children():
                    tune(child)

        tune(layout.container)
        # A conditional row is physically above the input box. It has zero
        # height when no completion is active, so deleting `/` restores the
        # exact original chat layout instead of leaving a spacer behind.
        layout.container = HSplit(
            [
                CompletionsMenu(max_height=8, extra_filter=has_focus(self.default_buffer)),
                layout.container,
            ]
        )
        return layout


class Shell:
    """Komut yönlendirici + tur çalıştırıcı."""

    def __init__(self, settings: Settings, runtime: DarwinRuntime, ui: DarwinUI) -> None:
        self.settings, self.runtime, self.ui = settings, runtime, ui
        self._turn_lock = threading.Lock()
        self.handlers = {
            ":help": self.cmd_help, ":status": self.cmd_status, ":model": self.cmd_model,
            ":clear": self.cmd_clear, ":reload": self.cmd_reload, ":sessions": self.cmd_sessions,
            ":resume": self.cmd_resume, ":decision": self.cmd_decision, ":plan": self.cmd_plan,
            ":diff": self.cmd_diff, ":rollback": self.cmd_rollback, ":memory": self.cmd_memory,
            ":memory-mode": self.cmd_memory_mode,
            ":memory-list": self.cmd_memory_list, ":memory-edit": self.cmd_memory_edit,
            ":memory-suppress": self.cmd_memory_suppress, ":memory-unsuppress": self.cmd_memory_unsuppress,
            ":memory-proposals": self.cmd_memory_proposals, ":memory-approve": self.cmd_memory_approve,
            ":memory-reject": self.cmd_memory_reject, ":memory-forget": self.cmd_memory_forget,
            ":memory-restore": self.cmd_memory_restore, ":memory-history": self.cmd_memory_history,
            ":memory-stats": self.cmd_memory_stats, ":memory-migrate": self.cmd_memory_migrate,
            ":memory-summary": self.cmd_memory_summary,
            ":memory-export": self.cmd_memory_export, ":memory-import": self.cmd_memory_import,
            ":profile": self.cmd_profile, ":confirm": self.cmd_confirm, ":forget": self.cmd_forget,
            ":evaluations": self.cmd_evaluations, ":experiments": self.cmd_experiments,
            ":tools": self.cmd_tools, ":skills": self.cmd_skills, ":feedback": self.cmd_feedback,
        }

    # ── yönlendirme ──
    def handle(self, raw: str) -> str | None:
        """None → komut değil (ajana gider) · "exit" → çık · "ok" → işlendi."""
        low = raw.lower()
        if low in {"exit", "quit", ":q"}:
            return "exit"

        head, _, arg = raw.partition(" ")
        cmd = head.lower()
        if cmd.startswith("/"):  # /help ve eski :help biçimi birlikte çalışır
            slash = ":" + cmd[1:]
            if ALIASES.get(slash, slash) in self.handlers:
                cmd = slash
            elif raw.startswith("/"):
                # Partial slash input belongs to the autocomplete menu, not
                # to the model as a natural-language task.
                return "ok"
        cmd = ALIASES.get(cmd, cmd)

        if not cmd.startswith(":"):
            return None
        handler = self.handlers.get(cmd)
        if handler is None:
            note_err(f"Bilinmeyen komut: {cmd}  (:help)")
            return "ok"
        try:
            handler(arg.strip(), raw)
        except (OSError, KeyError, ValueError, RuntimeError, GeminiError) as exc:
            note_err(f"Komut başarısız: {exc}")
        return "ok"

    # ── ajan turu ──
    def run_turn(self, prompt: str) -> None:
        if not self._turn_lock.acquire(blocking=False):
            note_warn("Darwin başka bir görev çalıştırıyor; mevcut tur tamamlanınca tekrar deneyin.")
            return
        self.ui.begin_turn()
        try:
            answer = self.runtime.run_task(prompt)
            if self.ui.interrupted:
                raise KeyboardInterrupt
        except KeyboardInterrupt:
            self.ui.end_turn(outcome="interrupted")
            raise
        except GeminiError as exc:
            self.ui.end_turn(outcome="error")
            note_err(f"Gemini hatası: {exc}")
        except Exception as exc:  # noqa: BLE001
            self.ui.end_turn(outcome="error")
            note_err(f"Darwin hatası: {exc}")
        else:
            self.ui.end_turn(answer)
        finally:
            self._turn_lock.release()


    # ── komutlar ──
    def cmd_help(self, arg: str, raw: str) -> None:
        t = data_table("Komut", "Açıklama")
        for k, v in COMMAND_HELP:
            t.add_row(T(k), T(v))
        console.print(panel("Komutlar", t))
        note_dim("  /komut biçimi de kabul edilir (örn. /help).")

    def cmd_status(self, arg: str, raw: str) -> None:
        s, rt = self.settings, self.runtime
        sources = rt.skill_registry.source_counts()
        source_line = ", ".join(f"{k}={v}" for k, v in sources.items()) or "yok"
        routes = rt.agent.model_router.routes
        route_line = ", ".join(f"{k}={v}" for k, v in sorted(routes.items())) or "tek model"
        plan = rt.agent.current_plan
        rows = [
            ("provider", s.provider), ("model", rt.model), ("model routes", route_line),
            ("workspace", s.workspace), ("memory", rt.memory.root),
            ("skills", f"{len(rt.skill_registry.skills)} indexed ({source_line})"),
            ("public-apis catalog", f"{len(rt.api_catalog.entries)} entries"),
            ("memory records", ", ".join(f"{k}={v}" for k, v in rt.memory.counts().items())),
            ("terminal sandbox", "on" if s.terminal_sandbox else "off"),
            ("permission mode", s.permission_mode),
            ("browser-use", "on" if s.browser_use else "off"),
            ("task plan", plan.status if plan else "none"),
        ]
        console.print(panel("Darwin status", kv_table(rows)))

    def cmd_model(self, arg: str, raw: str) -> None:
        try:
            switch_model(self.settings, self.runtime)
        except (GeminiError, RuntimeError, ValueError) as exc:
            note_err(f"Model listesi alınamadı: {exc}")

    def cmd_clear(self, arg: str, raw: str) -> None:
        self.runtime.reset_section()
        authorized = configure_section_authorization(self.settings, self.runtime.tools, self.runtime.agent)
        console.clear()
        render_welcome(self.settings, self.runtime)
        note_ok("Yeni section başlatıldı; geçici bağlam ve izinler temizlendi.")
        if not authorized:
            note_warn("Yeni section yetkilendirme bileti olmadan başlatıldı.")

    def cmd_reload(self, arg: str, raw: str) -> None:
        skills, apis = self.runtime.reload_integrations()
        note_ok(f"Entegrasyonlar yenilendi: {skills} skill, {apis} public API")

    def cmd_sessions(self, arg: str, raw: str) -> None:
        sessions = self.runtime.sessions.list()
        if not sessions:
            return note_dim("Kayıtlı session yok.")
        t = data_table("Session", "Model", "Güncelleme")
        for s in sessions:
            t.add_row(T(s["session_id"]), T(s["model"]), T(s["updated_at"], "dim"))
        console.print(panel("Oturumlar", t))

    def cmd_resume(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :resume <session>")
        self.runtime.agent.resume_session(arg)
        if configure_section_authorization(self.settings, self.runtime.tools, self.runtime.agent):
            note_ok("Session sürdürüldü.")
        else:
            note_warn("Session sürdürüldü; yeni section bileti olmadan başlatıldı.")

    def cmd_decision(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :decision <istek>")
        payload = decision_payload(self.runtime.analyze_task(arg), with_profile=True)
        syn = Syntax(json.dumps(payload, ensure_ascii=False, indent=2), "json",
                     theme="ansi_dark", background_color="default")
        console.print(panel("Karar analizi", syn))

    def cmd_plan(self, arg: str, raw: str) -> None:
        plan = self.runtime.agent.current_plan
        console.print(plan_panel(plan, detailed=True)) if plan else note_dim("Aktif görev planı yok.")

    def cmd_diff(self, arg: str, raw: str) -> None:
        checkpoint_id = arg or self.runtime.tools._last_checkpoint
        if not checkpoint_id:
            return note_dim("Henüz checkpoint yok.")
        res = self.runtime.tools.execute("checkpoint_diff", {"checkpoint_id": checkpoint_id},
                                         session_id=self.runtime.agent.session_id)
        text = str(res.get("result", res.get("error", "Diff alınamadı.")))
        console.print(diff_panel(str(checkpoint_id)[:8], text) if looks_like_diff(text) else T(text))

    def cmd_rollback(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :rollback <checkpoint>")
        res = self.runtime.tools.execute("rollback_checkpoint", {"checkpoint_id": arg},
                                         session_id=self.runtime.agent.session_id)
        console.print(T(res.get("result", res.get("error", "Rollback başarısız."))))

    def cmd_memory(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory <sorgu>")
        context = self.runtime.memory.context_for(arg)
        console.print(panel("Hafıza", T(context)) if context else T("Yerel hafızada eşleşen kayıt bulunamadı.", "dim"))

    def cmd_memory_mode(self, arg: str, raw: str) -> None:
        if not arg:
            note_dim(f"Memory modu: {self.runtime.memory_settings()['memory_mode']}")
            return
        try:
            mode = self.runtime.set_memory_mode(arg)
            note_ok(f"Memory modu: {mode['memory_mode']}")
        except ValueError as exc:
            note_dim(f"{exc}. Geçerli modlar: full, reference-only, temporary, disabled")

    def cmd_memory_list(self, arg: str, raw: str) -> None:
        values = self.runtime.list_memories(status="active")
        if not values:
            return note_dim("Aktif saved memory bulunamadı.")
        table = data_table("ID", "Başlık", "İçerik", "Kapsam", "Güncellendi")
        for item in values:
            table.add_row(
                T(str(item["id"])[:8]), T(str(item["title"])[:32]),
                T(str(item["content"])[:60]), T(str(item["scope_type"])),
                T(str(item["updated_at"])[:19], "dim"),
            )
        console.print(panel("Saved memories", table))

    def cmd_memory_edit(self, arg: str, raw: str) -> None:
        parts = arg.split(maxsplit=1)
        if len(parts) != 2:
            return note_dim("Kullanım: :memory-edit <memory-id> <yeni içerik>")
        item = self.runtime.update_memory(parts[0], content=parts[1])
        note_ok(f"Saved memory güncellendi: {str(item['id'])[:8]}")

    def cmd_memory_suppress(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-suppress <memory-id>")
        self.runtime.suppress_memory(arg)
        note_ok("Memory artık context retrieval’ına alınmayacak; kaynak ve geçmiş korundu.")

    def cmd_memory_unsuppress(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-unsuppress <memory-id>")
        self.runtime.unsuppress_memory(arg)
        note_ok("Memory context retrieval’ına yeniden açıldı.")

    def cmd_memory_proposals(self, arg: str, raw: str) -> None:
        values = self.runtime.list_memory_proposals()
        if not values:
            return note_dim("Bekleyen hafıza adayı yok.")
        t = data_table("ID", "Başlık", "Kapsam", "Güven", "Kaynak")
        for item in values:
            t.add_row(T(str(item["id"])[:8]), T(str(item["title"])), T(str(item["scope_type"])),
                      T(f"{float(item['confidence']):.2f}"), T(str(item["reason"])[:45], "dim"))
        console.print(panel("Hafıza adayları", t))

    def cmd_memory_approve(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-approve <proposal-id>")
        item = self.runtime.approve_memory_proposal(arg)
        note_ok(f"Hafıza aktif edildi: {str(item['id'])[:8]}")

    def cmd_memory_reject(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-reject <proposal-id>")
        self.runtime.reject_memory_proposal(arg)
        note_ok("Hafıza adayı reddedildi.")

    def cmd_memory_forget(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-forget <memory-id>")
        self.runtime.forget_memory(arg)
        note_ok("Hafıza unutuldu; audit kaydı korundu.")

    def cmd_memory_restore(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-restore <memory-id>")
        self.runtime.restore_memory(arg)
        note_ok("Hafıza geri getirildi.")

    def cmd_memory_history(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-history <memory-id>")
        console.print(Syntax(json.dumps(self.runtime.memory_history(arg), ensure_ascii=False, indent=2), "json"))

    def cmd_memory_stats(self, arg: str, raw: str) -> None:
        console.print(Syntax(json.dumps(self.runtime.memory_stats(), ensure_ascii=False, indent=2), "json"))

    def cmd_memory_summary(self, arg: str, raw: str) -> None:
        console.print(Syntax(json.dumps(self.runtime.memory_summary(), ensure_ascii=False, indent=2), "json"))

    def cmd_memory_migrate(self, arg: str, raw: str) -> None:
        result = self.runtime.migrate_memory()
        note_ok(f"Memory migrasyonu: {result}")

    def cmd_memory_export(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-export <dosya>")
        target = self.runtime.export_memory(arg)
        note_ok(f"Memory export oluşturuldu: {target}")

    def cmd_memory_import(self, arg: str, raw: str) -> None:
        if not arg:
            return note_dim("Kullanım: :memory-import <dosya>")
        result = self.runtime.import_memory(arg)
        note_ok(f"Memory import: {result}")

    def cmd_profile(self, arg: str, raw: str) -> None:
        values = self.runtime.profile.list()
        if not values:
            return note_dim("Darwin henüz kalıcı bir kullanıcı/proje tercihi öğrenmedi.")
        t = data_table("ID", "Anahtar", "Değer", "Kapsam", "Güven")
        for v in values:
            t.add_row(T(str(v["id"])[:8]), T(v["key"]), T(v["value"]), T(v["scope"], "dim"),
                      T(f"{v['confidence']:.2f}", "dim"))
        console.print(panel("Darwin profili", t))

    def _profile_update(self, raw: str, action: str) -> None:
        parts = raw.split(maxsplit=1)
        if len(parts) != 2:
            return note_dim(f"Kullanım: :{action} <tercih-id>")
        if action == "confirm":
            self.runtime.profile.confirm(parts[1].strip())
            note_ok("Tercih doğrulandı ve aktif hale getirildi.")
        else:
            self.runtime.profile.forget(parts[1].strip())
            note_ok("Tercih unutuldu.")

    def cmd_confirm(self, arg: str, raw: str) -> None:
        self._profile_update(raw, "confirm")

    def cmd_forget(self, arg: str, raw: str) -> None:
        self._profile_update(raw, "forget")

    def cmd_evaluations(self, arg: str, raw: str) -> None:
        s = self.runtime.evaluations.summary()
        filled = int(20 * s["success_rate"])
        bar = Text.assemble(("█" * filled, "ok"), ("░" * (20 - filled), "muted"), f"  {s['success_rate']:.0%}")
        body = Group(kv_table([("toplam", s["total"]), ("başarılı", s["successes"]), ("başarısız", s["failures"])]),
                     Text(""), bar)
        console.print(panel("Görev değerlendirmeleri", body))

    def cmd_experiments(self, arg: str, raw: str) -> None:
        values = self.runtime.experiments.list()
        if not values:
            return note_dim("Henüz strateji deneyi yok.")
        t = data_table("ID", "Ad", "Durum", "Kanıt", "Skor")
        for v in values:
            t.add_row(T(str(v["id"])[:8]), T(v["name"]), T(v["status"]), T(v["evidence"], "dim"),
                      T(f"{v['score']:.2f}", "dim"))
        console.print(panel("Strateji deneyleri", t))

    def cmd_tools(self, arg: str, raw: str) -> None:
        decls = self.runtime.tools.declarations()
        if not decls:
            return note_dim("Kayıtlı araç yok.")
        t = data_table("Araç", "Açıklama")
        for d in decls:
            t.add_row(T(d["name"], "tool"), T(d["description"]))
        console.print(panel("Araçlar", t))

    def cmd_skills(self, arg: str, raw: str) -> None:
        skills = self.runtime.skill_registry.skills
        if not skills:
            return note_dim("İndekslenmiş skill yok.")
        t = data_table("Skill", "Kaynak", "Açıklama")
        for s in skills:
            t.add_row(T(s.name), T(s.source, "dim"), T(clip(s.description, 90)))
        console.print(panel("Skill'ler", t))

    def cmd_feedback(self, arg: str, raw: str) -> None:
        parts = raw.split(maxsplit=2)
        if len(parts) < 2 or parts[1].lower() not in {"iyi", "kötü", "good", "bad", "+", "-"}:
            return note_dim("Kullanım: :feedback iyi|kötü [not]")
        positive = parts[1].lower() in {"iyi", "good", "+"}
        note = parts[2] if len(parts) > 2 else (
            "Kullanıcı görevi başarılı buldu." if positive else "Kullanıcı görevi başarısız buldu.")
        self.runtime.memory.save_feedback(self.runtime.agent.session_id, note, positive=positive,
                                          decision=self.runtime.agent.last_decision)
        note_ok("Geri bildirim yerel strateji hafızasına kaydedildi.")


class InterruptExitGuard:
    """Require a second Ctrl+C within a short window before exiting."""

    WINDOW_SECONDS = 3.0

    def __init__(self) -> None:
        self._deadline = 0.0

    def press(self) -> bool:
        now = time.monotonic()
        if now <= self._deadline:
            self._deadline = 0.0
            return True
        self._deadline = now + self.WINDOW_SECONDS
        note_warn("İstek iptal edildi. Çıkmak için 3 saniye içinde tekrar Ctrl+C yapın.")
        return False

    def expire(self) -> None:
        if self._deadline and time.monotonic() > self._deadline:
            self._deadline = 0.0

    @property
    def waiting(self) -> bool:
        self.expire()
        return self._deadline > 0


# ───────────────────── Eski UI yardımcıları için uyumluluk ─────────
def show_event(event: AgentEvent) -> None:
    """Compatibility adapter; production flow uses ``DarwinUI.on_event``."""
    if event.kind in {"assistant_delta", "completed"}:
        return
    data = event.data or {}
    if event.kind == "decision":
        tools = ",".join(data.get("selected_tools", ())) or "none"
        note_dim(f"✻ karar: {data.get('task_type', 'general')} · risk={data.get('risk_level', 'low')} · araç={tools}")
    elif event.kind == "step":
        note_dim(f"· agent turu {data.get('step', '?')}/{data.get('max_steps', '?')}")
    elif event.kind == "plan":
        note_dim("· görev planı oluşturuldu")
    elif event.kind == "tool_call":
        console.print(Text.assemble(("● ", "ok"), (str(data.get("name", "tool")), "tool")))
    elif event.kind == "tool_result":
        note_dim(f"⎿ {data.get('name', 'tool')} tamamlandı")
    elif event.kind == "error":
        note_warn(f"sağlayıcı hatası · tur {data.get('step', '?')}")
    elif event.kind == "model_fallback":
        note_dim(f"↺ varsayılan modele dönülüyor: {data.get('model', '?')}")


def show_decision(runtime: DarwinRuntime, prompt: str) -> None:
    console.print(Syntax(json.dumps(decision_payload(runtime.analyze_task(prompt), with_profile=True),
                                  ensure_ascii=False, indent=2), "json", theme="ansi_dark"))


def show_memory(runtime: DarwinRuntime, query: str) -> None:
    context = runtime.memory.context_for(query)
    console.print(T(context or "Yerel hafızada eşleşen kayıt bulunamadı.", "dim"))


def show_tools(runtime: DarwinRuntime) -> None:
    declarations = runtime.tools.declarations()
    table = data_table("Araç", "Açıklama")
    for item in declarations:
        table.add_row(T(item["name"], "tool"), T(item.get("description", "")))
    console.print(panel("Araçlar", table) if declarations else T("Kayıtlı araç yok.", "dim"))


def show_skills(runtime: DarwinRuntime) -> None:
    skills = runtime.skill_registry.skills
    table = data_table("Skill", "Kaynak", "Açıklama")
    for skill in skills:
        table.add_row(T(skill.name), T(skill.source, "dim"), T(skill.description))
    console.print(panel("Skill'ler", table) if skills else T("İndekslenmiş skill yok.", "dim"))


def show_startup_dashboard(settings: Settings, runtime: DarwinRuntime) -> None:
    """Compatibility name for the new template-backed welcome screen."""
    render_welcome(settings, runtime)


# ───────────────────────────── Giriş noktası ────────────────────────
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="darwin", description="Darwin coding agent")
    p.add_argument("--workspace", type=Path, help="Aktif proje klasörü (varsayılan: mevcut klasör)")
    p.add_argument("--no-sandbox", action="store_true", help="Terminal sandboxını bu çalıştırmada kapat")
    p.add_argument("--read-only", action="store_true", help="Dosya yazma, terminal ve browser işlemlerini reddet")
    p.add_argument("--analyze", metavar="PROMPT", help="LLM çağırmadan karar mekanizmasını analiz et")
    p.add_argument("--doctor", action="store_true", help="API çağrısı yapmadan yerel kurulumu denetle")
    p.add_argument("--web", action="store_true", help="Session için localhost Web UI başlat")
    p.add_argument("--web-port", type=int, default=8765, help="Web UI portu (varsayılan: 8765)")
    p.add_argument("prompt", nargs="?", help="Tek seferlik görev")
    return p


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.analyze:
            return analyze_only(args.analyze)
        settings = Settings.from_environment(args.workspace or Path.cwd(), require_api_key=not args.doctor)
        if args.doctor:
            return run_doctor_cli(settings)
        if args.no_sandbox:
            settings = replace(settings, terminal_sandbox=False)
        if args.read_only:
            settings = replace(settings, permission_mode="read-only")
        client = create_provider(settings)
        model = choose_saved_or_new(settings, client)
    except (RuntimeError, GeminiError, ValueError) as exc:
        note_err(f"Hata: {exc}")
        return 1

    ui = DarwinUI()
    bus = EventBus("pending")
    bus.add_sink(ui.on_event)
    runtime = DarwinRuntime(settings, client, model, ui.approve, bus.emit)
    bus.set_session(
        runtime.agent.session_id,
        settings.workspace / ".darwin" / "sessions" / f"{runtime.agent.session_id}.events.jsonl",
    )
    ui.bind(runtime)
    if not configure_section_authorization(settings, runtime.tools, runtime.agent):
        runtime.close()
        return 1

    render_welcome(settings, runtime)
    shell = Shell(settings, runtime, ui)
    web_server = None
    if args.web:
        try:
            from web.server import WebServer

            web_server = WebServer(runtime, bus, shell.run_turn, port=args.web_port)
            url = web_server.start()
            ui.approval_handler = web_server.approvals.request
            note_ok(f"Web UI hazır: {url}")
        except (ModuleNotFoundError, RuntimeError) as exc:
            if isinstance(exc, ModuleNotFoundError):
                note_err("Web modülü kurulu değil. Proje kökünde ./install.sh çalıştırın veya pip install -e '.[web]' kullanın.")
                runtime.close()
                return 1
            note_err(str(exc))
            runtime.close()
            return 1
    session = DarwinPromptSession(
        style=PT_STYLE,
        completer=COMMAND_COMPLETER,
        complete_while_typing=True,
        reserve_space_for_menu=0,
    )
    pending = args.prompt
    one_shot = pending is not None

    while True:
        try:
            if pending is None:
                render_statusbar(settings, runtime, ui.last_decision)
                console.print(Rule(style="muted"))
                raw = session.prompt(
                    [("class:prompt", "❯ ")],
                ).strip()
            else:
                raw, pending = pending.strip(), None
        except EOFError:
            note_dim("\nGörüşürüz 👋")
            break
        except KeyboardInterrupt:
            # Prompt boşta iken tek Ctrl+C uygulamadan çıkar.
            note_dim("Görüşürüz 👋")
            break

        if not raw:
            continue
        outcome = shell.handle(raw)
        if outcome == "exit":
            note_dim("Görüşürüz 👋")
            break
        if outcome is None:
            try:
                shell.run_turn(raw)
            except KeyboardInterrupt:
                # Aktif agent turunda Ctrl+C yalnızca o turu iptal eder;
                # kullanıcı tekrar Ctrl+C yapmak zorunda kalmaz.
                runtime.cancel_task()
                note_warn("Aktif görev iptal edildi.")
        if one_shot:
            break
    if web_server is not None:
        web_server.stop()
    runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
