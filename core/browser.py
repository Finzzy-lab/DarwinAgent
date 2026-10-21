"""Optional browser-use bridge.

The dependency is intentionally lazy so the normal CLI stays lightweight
and browser automation stays disabled until the user explicitly enables it and
provides a domain allowlist.
"""

from __future__ import annotations

import asyncio
import importlib
from urllib.parse import parse_qs, unquote_plus, urlparse

from .events import AgentEvent, EventSink


class BrowserUseRunner:
    def __init__(self, model: str, api_key: str, allowed_domains: tuple[str, ...] = (), max_steps: int = 20, provider: str = "gemini", base_url: str | None = None, event_sink: EventSink | None = None) -> None:
        self.model = model
        self.api_key = api_key
        self.allowed_domains = tuple(self._normalise_domain(domain) for domain in allowed_domains if domain.strip())
        self.max_steps = max(1, min(int(max_steps), 100))
        self.provider = provider
        self.base_url = base_url
        self.event_sink = event_sink

    def _emit(self, kind: str, data: dict[str, object]) -> None:
        if self.event_sink:
            self.event_sink(AgentEvent(kind, data))

    def _bridge_events(self, session: object) -> None:
        """Forward browser-use lifecycle events without coupling core to bubus."""
        event_bus = getattr(session, "event_bus", None)
        if event_bus is None or not self.event_sink:
            return

        def on_event(event: object) -> None:
            name = type(event).__name__
            payload: dict[str, object] = {}
            dump = getattr(event, "model_dump", None)
            if callable(dump):
                try:
                    payload = dump(mode="json")
                except Exception:  # pragma: no cover - third-party event edge case
                    payload = {}
            if name in {"NavigationStartedEvent", "NavigationCompleteEvent"}:
                url = str(payload.get("url", ""))
                self._emit("browser_navigation", {
                    "phase": "started" if name == "NavigationStartedEvent" else "completed",
                    "url": url,
                    "status": payload.get("status"),
                    "error": payload.get("error_message"),
                })
                host = urlparse(url).netloc.lower()
                if host in {"www.google.com", "www.bing.com", "duckduckgo.com"}:
                    query = parse_qs(urlparse(url).query).get("q", [""])[0]
                    self._emit("browser_search", {"url": url, "engine": host.removeprefix("www."), "query": unquote_plus(query)})
                    self._emit("web_sources", {"sources": [{
                        "title": f"{host.removeprefix('www.').title()} araması: {unquote_plus(query)}",
                        "url": url,
                    }]})
            elif name in {"TabCreatedEvent", "TabClosedEvent", "AgentFocusChangedEvent"}:
                self._emit("browser_tab", {"event": name.removesuffix("Event"), **payload})
            elif name in {
                "NavigateToUrlEvent", "ClickElementEvent", "ClickCoordinateEvent",
                "TypeTextEvent", "ScrollEvent", "SwitchTabEvent", "CloseTabEvent",
                "ScreenshotEvent", "BrowserStateRequestEvent", "GoBackEvent",
                "GoForwardEvent", "RefreshEvent", "WaitEvent", "SendKeysEvent",
            }:
                # Do not forward typed text or raw DOM/screenshot payloads. The
                # UI needs an audit trail of the action, not credentials or a
                # potentially very large browser state object.
                safe: dict[str, object] = {"action": name.removesuffix("Event")}
                for key in ("url", "direction", "amount", "target_id", "button", "full_page", "new_tab"):
                    if key in payload:
                        safe[key] = payload[key]
                if name == "TypeTextEvent":
                    safe["sensitive"] = bool(payload.get("is_sensitive"))
                    safe["text_length"] = len(str(payload.get("text", "")))
                self._emit("browser_action", safe)
            elif name in {"BrowserStartEvent", "BrowserConnectedEvent", "BrowserStoppedEvent", "BrowserErrorEvent"}:
                self._emit("browser_lifecycle", {"event": name.removesuffix("Event"), **payload})

        try:
            event_bus.on("*", on_event)
        except (AttributeError, TypeError):
            # Older browser-use releases may not expose wildcard subscriptions.
            return

    def _emit_history_sources(self, result: object) -> None:
        history = getattr(result, "history", None)
        if not isinstance(history, list):
            return
        sources: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in history:
            state = getattr(item, "state", None)
            url = str(getattr(state, "url", ""))
            title = str(getattr(state, "title", "") or url)
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or url in seen:
                continue
            seen.add(url)
            sources.append({"title": title[:200], "url": url})
        if sources:
            self._emit("web_sources", {"sources": sources[-30:]})

    def run(self, task: str, allowed_domains: list[str] | None = None) -> str:
        task = str(task).strip()
        if not task or len(task) > 4000:
            raise ValueError("Tarayıcı görevi 1-4000 karakter arasında olmalıdır.")
        requested = tuple(self._normalise_domain(item) for item in (allowed_domains or self.allowed_domains))
        requested = tuple(item for item in requested if item)
        if not requested:
            raise PermissionError("Tarayıcı için DARWIN_BROWSER_ALLOWED_DOMAINS ile açık domain izin listesi tanımlayın.")
        if self.allowed_domains and any(domain not in self.allowed_domains for domain in requested):
            raise PermissionError("İstenen domain, Darwin tarayıcı allowlist'inde değil.")
        try:
            browser_use = importlib.import_module("browser_use")
            Agent = getattr(browser_use, "Agent")
            ChatGoogle = getattr(browser_use, "ChatGoogle", None)
            ChatOpenAI = getattr(browser_use, "ChatOpenAI", None)
            BrowserProfile = getattr(browser_use, "BrowserProfile", None)
            BrowserSession = getattr(browser_use, "BrowserSession", None)
            if BrowserProfile is None or BrowserSession is None:
                browser_module = importlib.import_module("browser_use.browser")
                BrowserProfile = getattr(browser_module, "BrowserProfile")
                BrowserSession = getattr(browser_module, "BrowserSession")
        except (ImportError, AttributeError, OSError) as exc:
            raise RuntimeError(
                "browser-use kurulu değil. İsteğe bağlı entegrasyon için browser-use deposunu "
                "pip ile kurun veya DARWIN_BROWSER_USE=0 bırakın."
            ) from exc

        if self.provider == "gemini":
            if ChatGoogle is None:
                raise RuntimeError("browser-use Gemini sağlayıcısı kullanılamıyor.")
            llm = ChatGoogle(model=self.model, api_key=self.api_key)
        elif self.provider == "openai-compatible":
            if ChatOpenAI is None or not self.base_url:
                raise RuntimeError("browser-use OpenAI uyumlu sağlayıcısı için ChatOpenAI ve base URL gereklidir.")
            llm = ChatOpenAI(model=self.model, api_key=self.api_key or None, base_url=self.base_url)
        else:
            raise RuntimeError(f"Browser-use için desteklenmeyen sağlayıcı: {self.provider}")
        kwargs = {"task": task, "llm": llm}
        if BrowserProfile and BrowserSession:
            session = BrowserSession(browser_profile=BrowserProfile(allowed_domains=list(requested)))
            kwargs["browser_session"] = session
            self._bridge_events(session)
        agent = Agent(**kwargs)
        session = kwargs.get("browser_session")

        async def execute() -> object:
            try:
                return await agent.run(max_steps=self.max_steps)
            finally:
                if session is not None:
                    try:
                        await session.kill()
                    except Exception:
                        pass

        self._emit("browser_started", {"task": task, "domains": list(requested)})
        try:
            raw_result = asyncio.run(execute())
            self._emit_history_sources(raw_result)
            result = str(raw_result)[-20_000:]
            self._emit("browser_finished", {"task": task, "result_preview": result[-1000:]})
            return result
        except Exception as exc:
            self._emit("browser_finished", {"task": task, "error": str(exc)})
            raise

    @staticmethod
    def _normalise_domain(value: str) -> str:
        value = str(value).strip().lower()
        if "://" in value:
            value = urlparse(value).hostname or ""
        return value.strip("./")
