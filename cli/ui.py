"""Rich presentation and keyboard-driven interaction for Darwin."""

from __future__ import annotations

import sys
import hmac
import argparse
import json
from dataclasses import replace
from getpass import getpass
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.shortcuts import choice

try:
    from rich import box
    from rich.console import Console
    from rich.console import Group
    from rich.live import Live
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.rule import Rule
    from rich.spinner import Spinner
    from rich.table import Table
    from rich.text import Text
    from rich.theme import Theme
except ImportError:  # pragma: no cover - dependency is declared in pyproject
    Console = None

from core.agent import Agent
from core.authorization import AuthorizationError, SectionAuthorizer
from core.config import Settings, save_model_to_dotenv
from core.events import AgentEvent
from core.gemini import GeminiError, ModelInfo
from core.provider import Provider
from core.provider_factory import create_provider
from core.decision import DecisionEngine
from core.runtime import DarwinRuntime
from core.doctor import run_doctor


DARWIN_VERSION = "0.6.2"
ACCENT = "#33d6c9"
ACCENT_2 = "#8a63d2"

theme = Theme({
    "accent": f"bold {ACCENT}",
    "accent2": ACCENT_2,
    "dim": "grey50",
    "ok": "green",
    "warn": "yellow",
    "err": "red",
    "tool": "bold white",
    "prompt": f"bold {ACCENT}",
}) if Console else None
console = Console(theme=theme, highlight=False) if Console else None
_active_live = None
_live_text = ""
_live_status = "Darwin düşünüyor..."
_live_final = False

def _live_render():
    """Render the agent_cli.py response surface with real Darwin events."""
    header = Text.assemble(("● ", "accent2"), ("Darwin-Agent", "bold accent"))
    if _live_final:
        body = Group(header, Markdown(_live_text or "_(Boş yanıt)_"))
        title = f"[accent]Darwin-Agent[/] [dim]v{DARWIN_VERSION}[/]"
    else:
        body = Group(
            header,
            Spinner("dots", style="accent"),
            Text(_live_text or _live_status, style="white" if _live_text else "dim"),
        )
        title = f"[accent]Darwin-Agent[/] [dim]v{DARWIN_VERSION} · working[/]"
    return Panel(
        body,
        title=title,
        subtitle=f"[dim]{_live_status}[/dim]",
        border_style="bright_cyan",
        padding=(1, 2),
    )


def _update_live(*, status: str | None = None, text: str | None = None) -> None:
    global _live_status, _live_text
    if status is not None:
        _live_status = status
    if text:
        _live_text += text
    if _active_live is not None:
        _active_live.update(_live_render(), refresh=True)


def render(message: str) -> None:
    if console:
        console.print(message)
    else:
        print(message)


def render_statusbar(settings: Settings, runtime: DarwinRuntime) -> None:
    """Render the compact model/context line from the CLI template."""
    left = Text()
    left.append(f" {runtime.model} ", style="black on #33d6c9")
    left.append(f"  {settings.workspace}", style="dim")
    session_id = str(getattr(runtime.agent, "session_id", "local-session"))
    left.append(f"  session {session_id[:12]}", style="accent2")

    message_count = len(getattr(runtime.agent, "contents", ()))
    right = Text()
    right.append("ctx ", style="dim")
    right.append("█" if message_count else "░", style="ok" if message_count else "grey30")
    right.append(f" {message_count} msg", style="dim")
    right.append("  ·  ", style="dim")
    right.append("sandbox on" if settings.terminal_sandbox else "sandbox off", style="dim")

    grid = Table.grid(expand=True)
    grid.add_column(justify="left")
    grid.add_column(justify="right")
    grid.add_row(left, right)
    console.print(grid)


def render_welcome(settings: Settings, runtime: DarwinRuntime) -> None:
    """Render agent_cli.py's welcome layout using Darwin's live backend data."""
    tools = runtime.tools.declarations()
    tool_names = ", ".join(str(item["name"]) for item in tools) or "yok"
    if len(tool_names) > 90:
        tool_names = tool_names[:87].rsplit(",", 1)[0] + ", ..."
    skill_sources = runtime.skill_registry.source_counts()
    skills = ", ".join(f"{name}: {count}" for name, count in skill_sources.items()) or "yok"
    tips = Table.grid(padding=(0, 1))
    tips.add_column(style="accent", no_wrap=True)
    tips.add_column(style="white")
    for command, description in (
        (":help", "komutları göster"),
        (":plan", "aktif görev planı"),
        (":tools", "kullanılabilir araçlar"),
        (":skills", "indekslenmiş skill'ler"),
        ("exit", "çıkış"),
    ):
        tips.add_row(command, description)

    info = Table.grid(padding=(0, 1))
    info.add_column(style="dim", no_wrap=True)
    info.add_column(style="white")
    info.add_row("Model", runtime.model)
    info.add_row("Available Tools", f"{len(tools)} · {tool_names}")
    info.add_row("Available Skills", f"{len(runtime.skill_registry.skills)} · {skills}")
    info.add_row("Provider", settings.provider)
    info.add_row("Memory", f"{sum(runtime.memory.counts().values())} kayıt · local")

    left = Group(
        Text(f"Darwin-Agent v{DARWIN_VERSION}", style="bold accent"),
        Text(f"{runtime.model} · {settings.provider}", style="dim"),
        Text(""),
        info,
    )
    right = Group(
        Text("Komutlar", style="bold accent"),
        tips,
        Text(""),
        Text(f"workspace: {settings.workspace}", style="dim"),
    )
    grid = Table.grid(expand=True, padding=(0, 3))
    grid.add_column(ratio=1)
    grid.add_column(ratio=1)
    grid.add_row(left, right)
    console.print(Panel(
        grid,
        title=f"[accent]✻ Darwin-Agent[/] [dim]v{DARWIN_VERSION}[/]",
        title_align="left",
        border_style="accent",
        box=box.ROUNDED,
        padding=(1, 2),
    ))
    console.print(Text("  ? yardım için :help  ·  Ctrl+C iptal  ·  Ctrl+D çıkış", style="dim"))


def show_banner(workspace: Path) -> None:
    if console:
        console.print(
            f"[bold bright_cyan]Darwin-Agent[/bold bright_cyan] [dim]v{DARWIN_VERSION} · evolve · learn · build[/dim]\n"
            f"[dim]workspace:[/dim] [cyan]{workspace}[/cyan]"
        )
    else:
        print(f"Darwin-Agent v{DARWIN_VERSION}")
        print(f"Aktif çalışma alanı: {workspace}")


def show_startup_dashboard(settings: Settings, runtime: DarwinRuntime) -> None:
    """Compatibility wrapper for the template-backed welcome screen."""
    if console:
        render_welcome(settings, runtime)
    else:
        print(f"Darwin-Agent v{DARWIN_VERSION} · hazır")
        print(f"Model: {runtime.model} | Workspace: {settings.workspace}")


def approve(summary: str) -> bool:
    if console:
        console.print(Panel(summary, title="[yellow]İzin gerekiyor[/yellow]", border_style="yellow"))
    else:
        print(f"\n[Darwin izin] {summary}")
    answer = input("İzin verilsin mi? [y/N] ").strip().lower()
    return answer in {"y", "yes", "e", "evet"}


def show_event(event: AgentEvent) -> None:
    """Render only compact progress markers; tool output stays in the model loop."""
    if event.kind == "assistant_delta":
        if console:
            _update_live(text=str(event.data.get("text", "")))
            return
        text = str(event.data.get("text", ""))
        if text:
            sys.stdout.write(text)
            sys.stdout.flush()
    elif event.kind == "decision":
        tools = ",".join(event.data.get("selected_tools", ())) or "none"
        if _active_live is not None:
            _update_live(status=f"Karar verildi · {event.data.get('task_type', 'general')} · araç: {tools}")
            return
        render(
            f"[dim]⚙ karar: {event.data.get('task_type', 'general')} · "
            f"risk={event.data.get('risk_level', 'low')} · araç={tools}[/dim]"
        )
    elif event.kind == "step":
        if _active_live is not None:
            _update_live(status=f"Agent turu {event.data.get('step', '?')}/{event.data.get('max_steps', '?')}")
            return
        render(f"[dim]· agent turu {event.data.get('step', '?')}/{event.data.get('max_steps', '?')}[/dim]")
    elif event.kind == "plan":
        if _active_live is not None:
            _update_live(status="Görev planı oluşturuldu")
            return
        render("[dim]· görev planı oluşturuldu[/dim]")
    elif event.kind == "tool_call":
        if _active_live is not None:
            _update_live(status=f"Araç çalışıyor · {event.data.get('name', 'tool')}")
            return
        render(f"[dim]→ {event.data.get('name', 'tool')}[/dim]")
    elif event.kind == "tool_result":
        result = event.data.get("result", {})
        marker = "✓" if "error" not in result else "!"
        if _active_live is not None:
            _update_live(status=f"{marker} Araç tamamlandı · {event.data.get('name', 'tool')}")
            return
        render(f"[dim]{marker} {event.data.get('name', 'tool')}[/dim]")
    elif event.kind == "error":
        if _active_live is not None:
            _update_live(status=f"Sağlayıcı hatası · tur {event.data.get('step', '?')}")
            return
        render(f"[dim][red]sağlayıcı hatası tur {event.data.get('step', '?')}[/red][/dim]")
    elif event.kind == "model_fallback":
        if _active_live is not None:
            _update_live(status=f"Model değiştiriliyor · {event.data.get('model', '?')}")
            return
        render(f"[dim]route modeli başarısız; varsayılan modele dönülüyor: {event.data.get('model', '?')}[/dim]")
    elif event.kind == "completed":
        if console:
            _update_live(status="Yanıt tamamlandı")
            return
        sys.stdout.write("\n")
        sys.stdout.flush()


def show_status(settings: Settings, runtime: DarwinRuntime) -> None:
    skill_sources = runtime.skill_registry.source_counts()
    source_line = ", ".join(f"{source}={count}" for source, count in skill_sources.items()) or "yok"
    routes = runtime.agent.model_router.routes
    route_line = ", ".join(f"{task}={model}" for task, model in sorted(routes.items())) or "tek model"
    lines = (
        f"provider: {settings.provider}",
        f"model: {runtime.model}",
        f"model routes: {route_line}",
        f"workspace: {settings.workspace}",
        f"memory: {runtime.memory.root}",
        f"skills: {len(runtime.skill_registry.skills)} indexed ({source_line})",
        f"public-apis catalog: {len(runtime.api_catalog.entries)} entries",
        "memory records: " + ", ".join(f"{key}={value}" for key, value in runtime.memory.counts().items()),
        f"terminal sandbox: {'on' if settings.terminal_sandbox else 'off'}",
        f"permission mode: {settings.permission_mode}",
        f"browser-use: {'on' if settings.browser_use else 'off'}",
        f"task plan: {runtime.agent.current_plan.status if runtime.agent.current_plan else 'none'}",
    )
    if console:
        console.print(Panel("\n".join(lines), title="Darwin status", border_style="cyan"))
    else:
        print("\n".join(lines))


def switch_model(settings: Settings, runtime: DarwinRuntime) -> str:
    models = runtime.client.list_models()
    selected = choose_model(models)
    save_model_to_dotenv(settings.config_path or (settings.workspace / ".env"), selected, settings.provider)
    runtime.set_model(selected)
    render(f"[green]Model değiştirildi:[/green] {selected}")
    return selected


def choose_model(models: list[ModelInfo]) -> str:
    if not models:
        raise RuntimeError("Sağlayıcı metin üreten bir LLM döndürmedi.")
    print("\nModel seçin (↑/↓, Enter):")
    values = [(model.model_id, model.display_name or model.model_id) for model in models]
    try:
        selected = choice("", options=values, default=values[0][0], symbol=">")
    except (EOFError, KeyboardInterrupt):
        selected = None
    if selected:
        return selected
    while True:
        raw = input("Model numarası (varsayılan 1): ").strip() or "1"
        try:
            return models[int(raw) - 1].model_id
        except (ValueError, IndexError):
            render("Geçersiz seçim.")


def choose_saved_or_new(settings: Settings, client: Provider) -> str:
    if settings.model:
        render(f"[green]Kayıtlı model kullanılıyor:[/green] {settings.model}")
        return settings.model
    models = client.list_models()
    selected = choose_model(models)
    save_model_to_dotenv(settings.config_path or (settings.workspace / ".env"), selected, settings.provider)
    render(f"[green]Model .env dosyasına kaydedildi:[/green] {selected}")
    return selected


def configure_section_authorization(settings: Settings, tools: ToolRegistry, agent: Agent) -> bool:
    """Optionally turn the configured secret into a scoped section ticket."""
    if not settings.auth_secret:
        return True
    try:
        authorizer = SectionAuthorizer(settings.auth_secret)
    except AuthorizationError as exc:
        render(f"[red]Yetkilendirme ayarı geçersiz:[/red] {exc}")
        return False
    try:
        entered = getpass("Section yetkilendirme parolası: ")
    except (EOFError, KeyboardInterrupt):
        return False
    if not hmac.compare_digest(entered, settings.auth_secret):
        render("[red]Yetkilendirme reddedildi.[/red]")
        return False
    ticket = authorizer.issue(agent.session_id, tools.approval_tool_names())
    tools.authorizer = authorizer
    tools.set_section_ticket(agent.session_id, ticket)
    render("[green]Section yetkilendirmesi etkin.[/green]")
    return True


def analyze_only(prompt: str) -> int:
    """Inspect the deterministic decision layer without contacting an LLM."""
    decision = DecisionEngine().analyze(prompt)
    print(json.dumps({
        "task_type": decision.task_type,
        "complexity": decision.complexity,
        "risk_level": decision.risk_level,
        "mode": decision.mode,
        "selected_tools": list(decision.selected_tools),
        "requires_approval": decision.requires_approval,
        "network_access": decision.network_access,
        "sandbox_required": decision.sandbox_required,
        "memory_categories": list(decision.memory_categories),
        "reasons": list(decision.reasons),
    }, ensure_ascii=False, indent=2))
    return 0


def show_decision(runtime: DarwinRuntime, prompt: str) -> None:
    """Render an in-session decision without contacting the provider."""
    decision = runtime.analyze_task(prompt)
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
        "skill_profile": decision.skill_profile,
        "reasons": list(decision.reasons),
    }
    render(json.dumps(payload, ensure_ascii=False, indent=2))


def show_memory(runtime: DarwinRuntime, query: str) -> None:
    """Inspect deterministic local memory retrieval without an LLM call."""
    context = runtime.memory.context_for(query)
    render(context or "Yerel hafızada eşleşen kayıt bulunamadı.")


def show_profile(runtime: DarwinRuntime) -> None:
    values = runtime.profile.list()
    if not values:
        render("Darwin henüz kalıcı bir kullanıcı/proje tercihi öğrenmedi.")
        return
    lines = [
        f"- {item['id'][:8]} · {item['key']}={item['value']} · {item['scope']} · confidence={item['confidence']:.2f}"
        for item in values
    ]
    render("Darwin profili:\n" + "\n".join(lines))


def show_evaluations(runtime: DarwinRuntime) -> None:
    summary = runtime.evaluations.summary()
    render(
        f"Görev değerlendirmeleri: toplam={summary['total']}, başarılı={summary['successes']}, "
        f"başarısız={summary['failures']}, başarı_oranı={summary['success_rate']:.0%}"
    )


def show_experiments(runtime: DarwinRuntime) -> None:
    values = runtime.experiments.list()
    if not values:
        render("Henüz strateji deneyi yok.")
        return
    render("Darwin strateji deneyleri:\n" + "\n".join(
        f"- {item['id'][:8]} · {item['name']} · {item['status']} · evidence={item['evidence']} · score={item['score']:.2f}"
        for item in values
    ))


def update_profile(runtime: DarwinRuntime, raw: str, action: str) -> None:
    parts = raw.split(maxsplit=1)
    if len(parts) != 2:
        render(f"Kullanım: :{action} <tercih-id>")
        return
    try:
        if action == "confirm":
            runtime.profile.confirm(parts[1].strip())
            render("Tercih doğrulandı ve aktif hale getirildi.")
        else:
            runtime.profile.forget(parts[1].strip())
            render("Tercih unutuldu.")
    except (KeyError, OSError, ValueError) as exc:
        render(f"Profil güncellenemedi: {exc}")


def show_tools(runtime: DarwinRuntime) -> None:
    """Show registered tool names and descriptions without contacting an LLM."""
    declarations = runtime.tools.declarations()
    if not declarations:
        render("Kayıtlı araç yok.")
        return
    lines = [f"- {item['name']}: {item['description']}" for item in declarations]
    render("Kullanılabilir araçlar:\n" + "\n".join(lines))


def show_skills(runtime: DarwinRuntime) -> None:
    """Show indexed external skill metadata without loading skill bodies."""
    skills = runtime.skill_registry.skills
    if not skills:
        render("İndekslenmiş skill yok.")
        return
    lines = [f"- {skill.name} ({skill.source}): {skill.description}" for skill in skills]
    render("İndekslenmiş skill'ler:\n" + "\n".join(lines))


def show_plan(runtime: DarwinRuntime) -> None:
    plan = runtime.agent.current_plan
    if not plan:
        render("Aktif görev planı yok.")
        return
    render(
        f"Plan {plan.status} ({plan.id[:8]}):\n"
        + "\n".join(plan.display_lines())
    )


def show_checkpoint_diff(runtime: DarwinRuntime, checkpoint_id: str | None = None) -> None:
    checkpoint_id = checkpoint_id or runtime.tools._last_checkpoint
    if not checkpoint_id:
        render("Henüz checkpoint yok.")
        return
    result = runtime.tools.execute("checkpoint_diff", {"checkpoint_id": checkpoint_id}, session_id=runtime.agent.session_id)
    render(result.get("result", result.get("error", "Diff alınamadı.")))


def show_sessions(runtime: DarwinRuntime) -> None:
    sessions = runtime.sessions.list()
    if not sessions:
        render("Kayıtlı session yok.")
        return
    render("\n".join(f"- {item['session_id']} · {item['model']} · {item['updated_at']}" for item in sessions))


def rollback_checkpoint(runtime: DarwinRuntime, checkpoint_id: str) -> None:
    result = runtime.tools.execute("rollback_checkpoint", {"checkpoint_id": checkpoint_id}, session_id=runtime.agent.session_id)
    render(result.get("result", result.get("error", "Rollback başarısız.")))


def save_feedback(runtime: DarwinRuntime, raw: str) -> None:
    parts = raw.split(maxsplit=2)
    if len(parts) < 2 or parts[1].lower() not in {"iyi", "kötü", "good", "bad", "+", "-"}:
        render("Kullanım: :feedback iyi|kötü [not]")
        return
    positive = parts[1].lower() in {"iyi", "good", "+"}
    note = parts[2] if len(parts) > 2 else ("Kullanıcı görevi başarılı buldu." if positive else "Kullanıcı görevi başarısız buldu.")
    runtime.memory.save_feedback(
        runtime.agent.session_id,
        note,
        positive=positive,
        decision=runtime.agent.last_decision,
    )
    render("[green]Geri bildirim yerel strateji hafızasına kaydedildi.[/green]")


def main() -> int:
    try:
        parser = argparse.ArgumentParser(prog="darwin", description="Darwin coding agent")
        parser.add_argument("--workspace", type=Path, help="Aktif proje klasörü (varsayılan: mevcut klasör)")
        parser.add_argument("--no-sandbox", action="store_true", help="Terminal sandboxını bu çalıştırmada kapat")
        parser.add_argument("--read-only", action="store_true", help="Dosya yazma, terminal ve browser işlemlerini reddet")
        parser.add_argument("--analyze", metavar="PROMPT", help="LLM çağırmadan karar mekanizmasını analiz et")
        parser.add_argument("--doctor", action="store_true", help="API çağrısı yapmadan yerel kurulumu denetle")
        parser.add_argument("prompt", nargs="?", help="Tek seferlik görev")
        args = parser.parse_args()
        if args.analyze:
            return analyze_only(args.analyze)
        settings = Settings.from_environment(args.workspace or Path.cwd())
        if args.doctor:
            diagnostics = run_doctor(settings)
            for item in diagnostics:
                marker = "OK" if item.ok else "FAIL"
                render(f"[{marker}] {item.name}: {item.detail}")
            return 0 if all(item.ok for item in diagnostics) else 1
        if args.no_sandbox:
            settings = replace(settings, terminal_sandbox=False)
        if args.read_only:
            settings = replace(settings, permission_mode="read-only")
        client = create_provider(settings)
        model = choose_saved_or_new(settings, client)
    except (RuntimeError, GeminiError, ValueError) as exc:
        render(f"[red]Hata:[/red] {exc}")
        return 1

    runtime = DarwinRuntime(settings, client, model, approve, show_event)
    if not configure_section_authorization(settings, runtime.tools, runtime.agent):
        return 1
    show_startup_dashboard(settings, runtime)
    session = PromptSession()
    pending_prompt = args.prompt
    one_shot = args.prompt is not None
    while True:
        try:
            if console and pending_prompt is None:
                render_statusbar(settings, runtime)
                console.print(Rule(style="grey30"))
            prompt = pending_prompt if pending_prompt is not None else session.prompt("\n❯ ").strip()
            pending_prompt = None
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not prompt:
            continue
        if prompt.lower() in {"exit", "quit", ":q"}:
            break
        if prompt.lower() in {":status", ":durum"}:
            show_status(settings, runtime)
            continue
        if prompt.lower() in {":model", ":model-değiştir"}:
            try:
                model = switch_model(settings, runtime)
            except (GeminiError, RuntimeError, ValueError) as exc:
                render(f"[red]Model listesi alınamadı:[/red] {exc}")
            continue
        if prompt.lower() in {":clear", ":temizle", ":new"}:
            runtime.reset_section()
            if not configure_section_authorization(settings, runtime.tools, runtime.agent):
                render("[yellow]Yeni section yetkilendirme bileti olmadan başlatıldı.[/yellow]")
            render("[green]Yeni section başlatıldı; geçici bağlam ve izinler temizlendi.[/green]")
            continue
        if prompt.lower() in {":reload", ":yenile"}:
            skills, apis = runtime.reload_integrations()
            render(f"[green]Entegrasyonlar yenilendi:[/green] {skills} skill, {apis} public API")
            continue
        if prompt.lower() in {":help", ":yardım"}:
            render("Komutlar: :status, :model, :clear, :reload, :sessions, :resume <session>, :decision <istek>, :plan, :diff [checkpoint], :rollback <checkpoint>, :memory <sorgu>, :profile, :evaluations, :tools, :skills, :feedback iyi|kötü [not], :help, exit")
            continue
        if prompt.lower() in {":sessions", ":oturumlar"}:
            show_sessions(runtime)
            continue
        if prompt.lower().startswith(":resume "):
            try:
                runtime.agent.resume_session(prompt.split(" ", 1)[1].strip())
                if not configure_section_authorization(settings, runtime.tools, runtime.agent):
                    render("[yellow]Session sürdürüldü; yeni section bileti olmadan başlatıldı.[/yellow]")
                else:
                    render("[green]Session sürdürüldü.[/green]")
            except (OSError, ValueError, RuntimeError) as exc:
                render(f"[red]Session sürdürülemedi:[/red] {exc}")
            continue
        if prompt.lower().startswith(":decision "):
            show_decision(runtime, prompt.split(" ", 1)[1].strip())
            continue
        if prompt.lower().startswith(":memory "):
            show_memory(runtime, prompt.split(" ", 1)[1].strip())
            continue
        if prompt.lower() in {":profile", ":profil", ":learned", ":öğrenilenler"}:
            show_profile(runtime)
            continue
        if prompt.lower().startswith(":confirm "):
            update_profile(runtime, prompt, "confirm")
            continue
        if prompt.lower().startswith(":forget ") or prompt.lower().startswith(":unut "):
            update_profile(runtime, prompt, "forget")
            continue
        if prompt.lower() in {":evaluations", ":ölçüm", ":metrics"}:
            show_evaluations(runtime)
            continue
        if prompt.lower() in {":experiments", ":deneyler", ":stratejiler"}:
            show_experiments(runtime)
            continue
        if prompt.lower() in {":tools", ":araçlar"}:
            show_tools(runtime)
            continue
        if prompt.lower() in {":plan", ":görev"}:
            show_plan(runtime)
            continue
        if prompt.lower() == ":diff" or prompt.lower().startswith(":diff "):
            show_checkpoint_diff(runtime, prompt.split(" ", 1)[1].strip() if " " in prompt else None)
            continue
        if prompt.lower().startswith(":rollback "):
            rollback_checkpoint(runtime, prompt.split(" ", 1)[1].strip())
            continue
        if prompt.lower() in {":skills", ":skill'ler", ":skilller"}:
            show_skills(runtime)
            continue
        if prompt.lower().startswith(":feedback"):
            save_feedback(runtime, prompt)
            continue
        try:
            if console:
                global _active_live, _live_text, _live_status, _live_final
                _live_text = ""
                _live_status = "Darwin düşünüyor..."
                _live_final = False
                with Live(
                    _live_render(),
                    console=console,
                    refresh_per_second=12,
                    transient=False,
                ) as live:
                    _active_live = live
                    try:
                        answer = runtime.run_task(prompt)
                        _live_text = answer
                        _live_status = "Yanıt tamamlandı"
                        _live_final = True
                        live.update(_live_render(), refresh=True)
                    finally:
                        _active_live = None
            else:
                print(runtime.run_task(prompt))
        except GeminiError as exc:
            render(f"[red]Gemini hatası:[/red] {exc}")
        except Exception as exc:
            render(f"[red]Darwin hatası:[/red] {exc}")
        if one_shot:
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
