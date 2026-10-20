#!/usr/bin/env python3
"""
agent_cli.py — Darwin-Agent için ana Rich CLI tasarım şablonu

* Görsel bileşenler bu dosyadaki tasarım dilini korur.
* Çalıştırıldığında gerçek Darwin backend'i olan cli.ui.main() çağrılır.
* Gereksinim:  pip install rich
* Çalıştır:    python agent_cli.py          (hızlı mod: AGENT_UI_FAST=1 python agent_cli.py)
"""
from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field

from rich import box
from rich.columns import Columns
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

# ───────────────────────────── Ayarlar ──────────────────────────────
AGENT_NAME = "Aria"
VERSION = "0.6.2"
MODEL = "aria-pro-1"
USER = os.environ.get("USER", "dev")
CWD = os.getcwd().replace(os.path.expanduser("~"), "~")
BRANCH = "main"
SPEED = 0.15 if os.environ.get("AGENT_UI_FAST") else 1.0  # sleep çarpanı

ACCENT = (217, 119, 87)     # turuncu-şeftali (Claude Code hissi)
ACCENT_2 = (138, 99, 210)   # mor (Hermes hissi)
ACCENT_HEX = "#%02x%02x%02x" % ACCENT
ACCENT_2_HEX = "#%02x%02x%02x" % ACCENT_2

theme = Theme(
    {
        "accent": ACCENT_HEX,
        "accent2": ACCENT_2_HEX,
        "dim": "grey50",
        "ok": "green",
        "warn": "yellow",
        "err": "red",
        "tool": "bold white",
        "prompt": f"bold {ACCENT_HEX}",
    }
)
console = Console(theme=theme, highlight=False)


def nap(sec: float) -> None:
    time.sleep(sec * SPEED)


# ───────────────────────────── Yardımcılar ──────────────────────────
def gradient(text: str, c1=ACCENT, c2=ACCENT_2, bold=True) -> Text:
    """Satırı soldan sağa renk geçişiyle boyar."""
    out = Text()
    n = max(len(text) - 1, 1)
    for i, ch in enumerate(text):
        r, g, b = (int(c1[k] + (c2[k] - c1[k]) * i / n) for k in range(3))
        out.append(ch, style=f"{'bold ' if bold else ''}rgb({r},{g},{b})")
    return out


BANNER = [
    " ▄▀█ █▀█ █ ▄▀█",
    " █▀█ █▀▄ █ █▀█",
]


def banner() -> Group:
    return Group(*[gradient(line) for line in BANNER])


# ───────────────────────────── Karşılama ────────────────────────────
def render_welcome() -> None:
    left = Group(
        Text(f"\nHoş geldin, {USER}!\n", style="bold"),
        banner(),
        Text(""),
        Text(f"{MODEL} · Pro Plan", style="dim"),
        Text(CWD, style="dim"),
    )

    tips = Table.grid(padding=(0, 1))
    tips.add_column(style="accent", no_wrap=True)
    tips.add_column()
    tips.add_row("/help", "komutları göster")
    tips.add_row("/todo", "görev listesini aç")
    tips.add_row("/tools", "kayıtlı araçlar")
    tips.add_row("/demo", "tam demo akışı")
    tips.add_row("/exit", "çıkış")

    recent = Group(
        Text("İpuçları", style="bold accent"),
        tips,
        Text(""),
        Text("Son oturumlar", style="bold accent"),
        Text("· auth modülünü refactor et", style="dim"),
        Text("· testleri çalıştır ve düzelt", style="dim"),
    )

    grid = Table.grid(expand=True, padding=(0, 3))
    grid.add_column(ratio=1, justify="center")
    grid.add_column(ratio=1)
    grid.add_row(left, recent)

    console.print(
        Panel(
            grid,
            title=f"[accent]✻ {AGENT_NAME}[/] [dim]v{VERSION}[/]",
            title_align="left",
            border_style="accent",
            box=box.ROUNDED,
            padding=(0, 2),
        )
    )
    console.print(
        Text("  ? kısayollar için /help  ·  Ctrl+C iptal  ·  Ctrl+D çıkış\n", style="dim")
    )


# ───────────────────────────── Durum çubuğu ─────────────────────────
def render_statusbar(tokens: int = 0, ctx_pct: int = 0) -> None:
    left = Text()
    left.append(f" {MODEL} ", style=f"black on {ACCENT_HEX}")
    left.append(f"  {CWD}", style="dim")
    left.append(f"  ⎇ {BRANCH}", style="accent2")

    bar_len = 10
    filled = int(bar_len * ctx_pct / 100)
    right = Text()
    right.append("ctx ", style="dim")
    right.append("█" * filled, style="ok" if ctx_pct < 70 else "warn")
    right.append("░" * (bar_len - filled), style="grey30")
    right.append(f" {ctx_pct}%", style="dim")
    right.append(f"  ·  {tokens:,} tok", style="dim")

    grid = Table.grid(expand=True)
    grid.add_column(justify="left")
    grid.add_column(justify="right")
    grid.add_row(left, right)
    console.print(grid)


# ───────────────────────────── Prompt ───────────────────────────────
def read_input() -> str:
    console.print(Rule(style="grey30"))
    return console.input("[prompt]❯[/] ").strip()


# ───────────────────────────── Bileşenler ───────────────────────────
def working(label: str, seconds: float, tokens_start: int = 0) -> int:
    """Claude Code tarzı: ✻ Düşünüyor… (3s · ↓ 1.2k tokens · esc iptal)"""
    verbs = ["Düşünüyor", "Analiz ediyor", "Planlıyor", "Kodu okuyor", "Çözümlüyor"]
    start = time.time()
    tokens = tokens_start
    spinner = Spinner("dots", style="accent")
    with Live(spinner, console=console, refresh_per_second=12, transient=True) as live:
        while time.time() - start < seconds * SPEED:
            tokens += random.randint(8, 40)
            elapsed = int(time.time() - start)
            verb = verbs[int((time.time() - start) * 1.5) % len(verbs)]
            spinner.text = Text.assemble(
                (f"{label or verb}… ", "accent"),
                (f"({elapsed}s · ↓ {tokens:,} token · Ctrl+C iptal)", "dim"),
            )
            live.update(spinner)
            time.sleep(0.08)
    return tokens


def render_thought(text: str) -> None:
    console.print(Text("✻ ", style="accent2") + Text(text, style="italic dim"))


def render_tool_call(name: str, arg: str) -> None:
    line = Text()
    line.append("● ", style="ok")
    line.append(name, style="tool")
    line.append(f"({arg})", style="dim")
    console.print(line)


def render_tool_result(lines: list[str], style: str = "dim") -> None:
    for i, ln in enumerate(lines):
        prefix = "  ⎿  " if i == 0 else "     "
        console.print(Text(prefix + ln, style=style))


def render_diff(path: str, diff: str) -> None:
    syn = Syntax(diff, "diff", theme="ansi_dark", line_numbers=False, word_wrap=True)
    console.print(
        Panel(
            syn,
            title=f"[tool]Edit[/] [dim]{path}[/]",
            title_align="left",
            border_style="grey42",
            box=box.ROUNDED,
        )
    )


def render_bash(cmd: str, output: str, code: int = 0) -> None:
    status = "[ok]✔ exit 0[/]" if code == 0 else f"[err]✘ exit {code}[/]"
    body = Group(
        Text.assemble(("$ ", "accent"), (cmd, "bold")),
        Text(output, style="grey70"),
    )
    console.print(
        Panel(
            body,
            title="[tool]Bash[/]",
            subtitle=status,
            title_align="left",
            subtitle_align="right",
            border_style="grey42",
            box=box.ROUNDED,
        )
    )


@dataclass
class Todo:
    text: str
    state: str = "pending"  # pending | active | done


def render_todos(todos: list[Todo]) -> None:
    icons = {"pending": ("☐", "dim"), "active": ("◐", "accent"), "done": ("☒", "ok")}
    t = Table.grid(padding=(0, 1))
    t.add_column(no_wrap=True)
    t.add_column()
    for td in todos:
        icon, style = icons[td.state]
        txt_style = "dim strike" if td.state == "done" else ("bold" if td.state == "active" else "")
        t.add_row(Text(icon, style=style), Text(td.text, style=txt_style))
    done = sum(1 for x in todos if x.state == "done")
    console.print(
        Panel(
            t,
            title=f"[tool]Görevler[/] [dim]{done}/{len(todos)}[/]",
            title_align="left",
            border_style="accent2",
            box=box.ROUNDED,
        )
    )


def ask_permission(action: str, detail: str) -> bool:
    body = Group(
        Text.assemble((action, "bold"), "  ", (detail, "dim")),
        Text(""),
        Text.assemble(("1", "accent"), " Evet, bir kez izin ver"),
        Text.assemble(("2", "accent"), " Evet, bu oturum boyunca izin ver"),
        Text.assemble(("3", "accent"), " Hayır, reddet"),
    )
    console.print(
        Panel(
            body,
            title="[warn]⚠ İzin gerekli[/]",
            title_align="left",
            border_style="yellow",
            box=box.ROUNDED,
        )
    )
    choice = Prompt.ask("[prompt]Seçim[/]", choices=["1", "2", "3"], default="1", console=console)
    return choice != "3"


def stream_markdown(md: str, cps: int = 220) -> None:
    """Markdown'ı karakter karakter akıtır (streaming hissi)."""
    shown = 0
    step = max(2, cps // 25)
    with Live(console=console, refresh_per_second=25, vertical_overflow="visible") as live:
        while shown < len(md):
            shown = min(len(md), shown + step)
            live.update(
                Group(
                    Text.assemble(("● ", "accent"), (f"{AGENT_NAME}", "bold")),
                    Markdown(md[:shown]),
                )
            )
            nap(0.04)


def render_turn_footer(seconds: float, tokens: int) -> None:
    console.print(
        Text(f"  ✓ tamamlandı · {seconds:.1f}s · {tokens:,} token\n", style="dim")
    )


# ───────────────────────────── MOCK ajan turu ───────────────────────
@dataclass
class Session:
    tokens: int = 0
    ctx_pct: int = 3
    auto_allow: bool = False
    history: list[str] = field(default_factory=list)


MOCK_DIFF = """\
@@ -12,7 +12,10 @@ def login(user, password):
-    token = create_token(user)
-    return token
+    if not verify_password(user, password):
+        raise AuthError("Geçersiz kimlik bilgileri")
+    token = create_token(user, ttl=3600)
+    audit_log("login", user.id)
+    return token
"""

MOCK_ANSWER = """\
Değişikliği uyguladım ve testler geçti. Özet:

- `auth/login.py` içinde **parola doğrulaması** eklendi
- Token artık `ttl=3600` ile üretiliyor
- Her girişte `audit_log` kaydı düşülüyor

```python
def login(user, password):
    if not verify_password(user, password):
        raise AuthError("Geçersiz kimlik bilgileri")
    return create_token(user, ttl=3600)
```

| Test | Sonuç |
|------|-------|
| test_login_ok | ✅ |
| test_login_bad_password | ✅ |
| test_token_ttl | ✅ |

İstersen sıradaki adımda **rate limiting** ekleyebilirim.
"""


def simulate_turn(sess: Session, user_text: str) -> None:
    """MOCK: Gerçek ajan döngünüzü buraya bağlayın."""
    t0 = time.time()
    console.print()
    tokens = working("", 2.0)
    render_thought(f"“{escape(user_text[:60])}” isteğini analiz ediyorum; önce ilgili dosyaları okuyacağım.")
    console.print()

    todos = [
        Todo("Kod tabanını tara", "active"),
        Todo("login() fonksiyonunu güncelle"),
        Todo("Testleri çalıştır"),
    ]
    render_todos(todos)
    console.print()

    # Read
    render_tool_call("Read", "auth/login.py")
    with console.status("[dim]okunuyor…[/]", spinner="dots"):
        nap(0.8)
    render_tool_result(["84 satır okundu"])
    console.print()

    # Grep
    render_tool_call("Grep", 'pattern: "create_token"')
    with console.status("[dim]aranıyor…[/]", spinner="dots"):
        nap(0.8)
    render_tool_result(["3 dosyada 5 eşleşme", "auth/login.py:14", "auth/tokens.py:6", "tests/test_auth.py:22"])
    todos[0].state, todos[1].state = "done", "active"
    console.print()

    # Edit (izinli)
    render_tool_call("Edit", "auth/login.py")
    if not sess.auto_allow:
        ok = ask_permission("Dosya düzenlenecek", "auth/login.py")
        if not ok:
            render_tool_result(["Kullanıcı tarafından reddedildi"], style="err")
            render_turn_footer(time.time() - t0, tokens)
            return
    render_diff("auth/login.py", MOCK_DIFF)
    render_tool_result(["+5 −2 satır uygulandı"], style="ok")
    todos[1].state, todos[2].state = "done", "active"
    console.print()

    # Bash
    render_tool_call("Bash", "pytest tests/test_auth.py -q")
    with console.status("[dim]çalışıyor…[/]", spinner="dots"):
        nap(1.4)
    render_bash("pytest tests/test_auth.py -q", "...                                 [100%]\n3 passed in 0.42s")
    todos[2].state = "done"
    render_todos(todos)
    console.print()

    # Nihai yanıt
    stream_markdown(MOCK_ANSWER)
    tokens += random.randint(400, 900)
    sess.tokens += tokens
    sess.ctx_pct = min(95, sess.ctx_pct + random.randint(3, 8))
    render_turn_footer(time.time() - t0, tokens)


# ───────────────────────────── Slash komutları ──────────────────────
COMMANDS = {
    "/help": "komut listesini göster",
    "/clear": "ekranı temizle",
    "/model": "model bilgisini göster",
    "/tools": "kayıtlı araçları listele",
    "/todo": "örnek görev listesi",
    "/demo": "tam demo akışını çalıştır",
    "/exit": "çıkış",
}


def cmd_help() -> None:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column("Komut", style="accent", no_wrap=True)
    t.add_column("Açıklama")
    for k, v in COMMANDS.items():
        t.add_row(k, v)
    console.print(Panel(t, title="[tool]Komutlar[/]", title_align="left", border_style="grey42", box=box.ROUNDED))


def cmd_tools() -> None:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column("Araç", style="tool")
    t.add_column("Açıklama")
    t.add_column("İzin", justify="center")
    for name, desc, perm in [
        ("Read", "Dosya oku", "[ok]auto[/]"),
        ("Grep", "Kod içinde ara", "[ok]auto[/]"),
        ("Edit", "Dosya düzenle", "[warn]sor[/]"),
        ("Bash", "Komut çalıştır", "[warn]sor[/]"),
        ("WebFetch", "URL getir", "[warn]sor[/]"),
    ]:
        t.add_row(name, desc, perm)
    console.print(Panel(t, title="[tool]Araçlar[/]", title_align="left", border_style="grey42", box=box.ROUNDED))


def cmd_model() -> None:
    console.print(
        Columns(
            [
                Panel(f"[bold]{MODEL}[/]\n[dim]bağlam: 200k · çıktı: 32k[/]", title="Model", border_style="accent"),
                Panel("[ok]●[/] bağlı\n[dim]gecikme ≈ 120ms[/]", title="Durum", border_style="grey42"),
            ],
            expand=False,
        )
    )


def cmd_todo() -> None:
    render_todos(
        [
            Todo("API şemasını tasarla", "done"),
            Todo("Auth middleware yaz", "active"),
            Todo("Entegrasyon testleri"),
            Todo("Dokümantasyon"),
        ]
    )


# ───────────────────────────── Ana döngü ────────────────────────────
def main() -> int:
    """Run the template UI with Darwin's real backend."""
    from cli.ui import main as darwin_main

    return darwin_main()


if __name__ == "__main__":
    raise SystemExit(main())
