"""Minimal MCP-style JSON-RPC bridge for Darwin's registered tools.

The bridge is transport-neutral: callers can use stdio, a host process, or an
HTTP adapter without giving the protocol layer direct filesystem authority.
ToolRegistry remains the sole approval and policy gate.
"""

from __future__ import annotations

from typing import Any

from .tools import ToolRegistry


class MCPBridge:
    def __init__(self, tools: ToolRegistry, session_id: str | None = None) -> None:
        self.tools = tools
        self.session_id = session_id

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        request_id = request.get("id")
        method = str(request.get("method", ""))
        try:
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "serverInfo": {"name": "darwin", "version": "0.5.15"}, "capabilities": {"tools": {}}}
            elif method in {"notifications/initialized", "shutdown"}:
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools.declarations()}
            elif method == "tools/call":
                params = request.get("params", {})
                name = str(params.get("name", ""))
                arguments = params.get("arguments", {})
                output = self.tools.execute(name, arguments, session_id=self.session_id)
                result = {"content": [{"type": "text", "text": str(output)}], "isError": isinstance(output, dict) and "error" in output}
            else:
                raise ValueError(f"Desteklenmeyen MCP metodu: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": str(exc)}}
