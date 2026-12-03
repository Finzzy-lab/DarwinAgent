"""Local WebSocket server for observing and controlling one Darwin session."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
import secrets
import threading
import queue
from pathlib import Path
from typing import Any, Callable

from core.event_bus import EventBus

try:
    # Keep the web dependency optional for the CLI, while making the type
    # visible in module globals so FastAPI recognises the websocket parameter.
    from fastapi import WebSocket as FastAPIWebSocket
except ImportError:  # pragma: no cover - exercised only without the web extra
    FastAPIWebSocket = Any  # type: ignore[misc,assignment]


@dataclass
class ApprovalRequest:
    request_id: str
    summary: str
    event: threading.Event
    approved: bool = False


class ApprovalBroker:
    def __init__(self, bus: EventBus, timeout: float = 300.0) -> None:
        self.bus = bus
        self.timeout = timeout
        self._pending: dict[str, ApprovalRequest] = {}
        self._lock = threading.RLock()
        self._closed = False

    def request(self, summary: str) -> bool:
        request = ApprovalRequest(secrets.token_urlsafe(12), summary, threading.Event())
        with self._lock:
            if self._closed:
                return False
            self._pending[request.request_id] = request
        self.bus.emit_from_dict("approval_requested", {
            "request_id": request.request_id,
            "summary": summary,
        })
        request.event.wait(self.timeout)
        with self._lock:
            self._pending.pop(request.request_id, None)
        return request.approved

    def resolve(self, request_id: str, approved: bool) -> bool:
        with self._lock:
            request = self._pending.get(request_id)
            if request is None:
                return False
            request.approved = bool(approved)
            request.event.set()
        self.bus.emit_from_dict("approval_resolved", {
            "request_id": request_id,
            "approved": bool(approved),
        })
        return True

    def close(self) -> None:
        """Release all waiters so server shutdown cannot leave tool calls blocked."""
        with self._lock:
            self._closed = True
            pending = tuple(self._pending.values())
            for request in pending:
                request.approved = False
                request.event.set()


class WebServer:
    def __init__(
        self,
        runtime: Any,
        bus: EventBus,
        submit_prompt: Callable[[str], None],
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self.runtime = runtime
        self.bus = bus
        self.submit_prompt = submit_prompt
        self.host = host
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self.approvals = ApprovalBroker(bus)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="darwin-web")
        self._active_future: Future[object] | None = None
        self._prompt_lock = threading.Lock()
        self._server: Any = None
        self._thread: threading.Thread | None = None

    def _run_prompt(self, text: str) -> None:
        try:
            self.submit_prompt(text)
        finally:
            with self._prompt_lock:
                self._active_future = None

    def submit_web_prompt(self, text: str) -> bool:
        with self._prompt_lock:
            if self._active_future is not None and not self._active_future.done():
                return False
            self._active_future = self._executor.submit(self._run_prompt, text)
            return True

    def interrupt(self) -> bool:
        with self._prompt_lock:
            future = self._active_future
            if future is None or future.done():
                return False
            if future.cancel():
                return True
            cancel = getattr(self.runtime, "cancel_task", None)
            if callable(cancel):
                cancel()
            return True

    def start(self) -> str:
        try:
            import uvicorn
            from fastapi import Body, FastAPI, WebSocketDisconnect
            from fastapi.responses import FileResponse, JSONResponse
        except ImportError as exc:
            raise RuntimeError("Web modu için 'pip install -e .[web]' çalıştırılmalı.") from exc

        app = FastAPI(title="Darwin-Agent Web UI", version="0.8.2")
        static_dir = Path(__file__).with_name("static")

        def valid_token(value: str | None) -> bool:
            return bool(value) and secrets.compare_digest(str(value), self.token)

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        @app.get("/api/session")
        async def session_info(token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse({
                "session_id": self.runtime.agent.session_id,
                "model": self.runtime.model,
                "provider": self.runtime.settings.provider,
                "workspace": str(self.runtime.settings.workspace),
                "memory_mode": getattr(self.runtime.agent, "memory_mode", "full"),
            })

        @app.get("/api/memory/proposals")
        async def memory_proposals(token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.list_memory_proposals())

        @app.get("/api/memory/settings")
        async def memory_settings(token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.memory_settings())

        @app.put("/api/memory/settings")
        async def memory_settings_update(payload: dict[str, Any] = Body(default={}), token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.set_memory_mode(str(payload.get("memory_mode", ""))))
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)

        @app.get("/api/memory")
        async def memory_list(status: str = "active", q: str = "", token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                values = self.runtime.search_memory(q) if q.strip() else self.runtime.list_memories(status=status)
                return JSONResponse(values)
            except (KeyError, ValueError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)

        @app.get("/api/memory/search")
        async def memory_search(q: str = "", token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.search_memory(q))

        @app.get("/api/memory/stats")
        async def memory_stats(token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.memory_stats())

        @app.get("/api/memory/summary")
        async def memory_summary(token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.memory_summary())

        @app.post("/api/memory/proposals/{proposal_id}/approve")
        async def memory_approve(proposal_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.approve_memory_proposal(proposal_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.post("/api/memory/proposals/{proposal_id}/reject")
        async def memory_reject(proposal_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.reject_memory_proposal(proposal_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.post("/api/memory/{memory_id}/forget")
        async def memory_forget(memory_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.forget_memory(memory_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.post("/api/memory/{memory_id}/restore")
        async def memory_restore(memory_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.restore_memory(memory_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.post("/api/memory/{memory_id}/suppress")
        async def memory_suppress(memory_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.suppress_memory(memory_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.post("/api/memory/{memory_id}/unsuppress")
        async def memory_unsuppress(memory_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.unsuppress_memory(memory_id))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)

        @app.patch("/api/memory/{memory_id}")
        async def memory_edit(memory_id: str, payload: dict[str, Any] = Body(default={}), token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(self.runtime.update_memory(
                    memory_id, title=payload.get("title"), content=payload.get("content"),
                ))
            except PermissionError as exc:
                return JSONResponse({"error": str(exc)}, status_code=403)
            except (KeyError, ValueError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)

        @app.get("/api/memory/{memory_id}/history")
        async def memory_history(memory_id: str, token: str | None = None) -> JSONResponse:
            if not valid_token(token):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return JSONResponse(self.runtime.memory_history(memory_id))

        @app.websocket("/ws")
        async def websocket(websocket: FastAPIWebSocket) -> None:
            await websocket.accept()
            try:
                auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
                if auth.get("type") != "auth" or not valid_token(auth.get("token")):
                    await websocket.close(code=1008)
                    return
                subscription, replay = self.bus.subscribe_with_replay()
                await websocket.send_json({"type": "event_replay", "events": replay})
                try:
                    while True:
                        try:
                            incoming = await asyncio.wait_for(websocket.receive_json(), timeout=0.05)
                        except asyncio.TimeoutError:
                            incoming = None
                        if incoming is not None:
                            message_type = incoming.get("type")
                            if message_type == "prompt":
                                text = str(incoming.get("text", "")).strip()
                                if text:
                                    self.bus.emit_from_dict("user_prompt", {"text": text})
                                    if not self.submit_web_prompt(text):
                                        await websocket.send_json({"type": "error", "message": "Darwin hâlâ önceki görevi çalıştırıyor."})
                                        continue
                                    await websocket.send_json({"type": "session_state", "state": "running"})
                            elif message_type == "approve":
                                self.approvals.resolve(str(incoming.get("request_id", "")), bool(incoming.get("approved")))
                            elif message_type == "interrupt":
                                if self.interrupt():
                                    await websocket.send_json({"type": "session_state", "state": "cancelling"})
                                else:
                                    await websocket.send_json({"type": "error", "message": "Durdurulacak aktif görev yok."})
                            elif message_type == "ping":
                                await websocket.send_json({"type": "pong"})
                        try:
                            while True:
                                await websocket.send_json({"type": "event", "event": subscription.queue.get_nowait()})
                        except queue.Empty:
                            pass
                finally:
                    subscription.close()
            except WebSocketDisconnect:
                return

        config = uvicorn.Config(app, host=self.host, port=self.port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True, name="darwin-web-server")
        self._thread.start()
        return f"http://{self.host}:{self.port}/?token={self.token}"

    def stop(self) -> None:
        self.approvals.close()
        with self._prompt_lock:
            active = self._active_future
            self._active_future = None
        if active is not None and not active.done():
            cancel = getattr(self.runtime, "cancel_task", None)
            if callable(cancel):
                cancel()
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
        self._thread = None
        self._executor.shutdown(wait=False, cancel_futures=True)

    def __enter__(self) -> "WebServer":
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.stop()
