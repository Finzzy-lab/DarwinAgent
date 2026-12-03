"""Minimal MCP-style JSON-RPC bridge for Darwin's registered tools.

The bridge is transport-neutral: callers can use stdio, a host process, or an
HTTP adapter without giving the protocol layer direct filesystem authority.
ToolRegistry remains the sole approval and policy gate.
"""

from __future__ import annotations

import json
from typing import Any, TextIO

from .tools import ToolRegistry


class MCPBridge:
    def __init__(self, tools: ToolRegistry, session_id: str | None = None, runtime: Any | None = None, memory: Any | None = None) -> None:
        self.tools = tools
        self.session_id = session_id
        self.runtime = runtime
        self.memory = memory

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        request_id = request.get("id")
        method = str(request.get("method", ""))
        try:
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "serverInfo": {"name": "darwin", "version": "0.8.4"}, "capabilities": {"tools": {}}}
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
            elif method.startswith("memory/"):
                if self.runtime is None and self.memory is None:
                    raise ValueError("Memory MCP servisi başlatılmamış")
                params = request.get("params", {})
                operation = method.removeprefix("memory/")
                if self.runtime is not None and operation == "list_proposals":
                    output = self.runtime.list_memory_proposals()
                elif self.runtime is not None and operation == "get_proposal":
                    output = self.runtime.get_memory_proposal(str(params["proposal_id"]))
                elif self.runtime is not None and operation == "approve":
                    output = self.runtime.approve_memory_proposal(str(params["proposal_id"]))
                elif self.runtime is not None and operation == "reject":
                    output = self.runtime.reject_memory_proposal(str(params["proposal_id"]))
                elif (self.runtime is not None or self.memory is not None) and operation == "search":
                    if self.runtime is None:
                        output = [item.__dict__ for item in self.memory.search_memory(str(params.get("query", "")), **dict(params.get("options", {})))]
                    else:
                        output = self.runtime.search_memory(str(params.get("query", "")), **dict(params.get("options", {})))
                elif self.runtime is not None and operation == "inspect":
                    output = self.runtime.inspect_memory(str(params["memory_id"]))
                elif self.runtime is not None and operation == "forget":
                    output = self.runtime.forget_memory(str(params["memory_id"]))
                elif self.runtime is not None and operation == "restore":
                    output = self.runtime.restore_memory(str(params["memory_id"]))
                elif self.runtime is not None and operation == "history":
                    output = self.runtime.memory_history(str(params["memory_id"]))
                elif self.runtime is not None and operation == "stats":
                    output = self.runtime.memory_stats()
                elif self.runtime is not None and operation == "migrate":
                    output = self.runtime.migrate_memory()
                elif self.memory is not None and operation == "list_proposals":
                    output = [item.__dict__ for item in self.memory.list_proposals()]
                elif self.memory is not None and operation == "get_proposal":
                    output = self.memory.get_proposal(str(params["proposal_id"])).__dict__
                elif self.memory is not None and operation == "inspect":
                    output = self.memory.inspect(str(params["memory_id"])).__dict__
                elif self.memory is not None and operation == "history":
                    output = self.memory.memory_history(str(params["memory_id"]))
                elif self.memory is not None and operation == "stats":
                    output = self.memory.memory_stats()
                elif operation in {"approve", "reject", "forget", "restore", "migrate"}:
                    raise PermissionError("Salt-okuma MCP memory bağlantısında değişiklik reddedildi")
                else:
                    raise ValueError(f"Desteklenmeyen memory metodu: {method}")
                result = {"content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False, default=str)}]}
            else:
                raise ValueError(f"Desteklenmeyen MCP metodu: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": str(exc)}}

    def serve_stdio(self, reader: TextIO, writer: TextIO) -> None:
        """Serve newline-delimited JSON-RPC over stdio for MCP hosts."""
        for line in reader:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
                response = self.handle(request)
            except (json.JSONDecodeError, TypeError) as exc:
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            writer.write(json.dumps(response, ensure_ascii=False) + "\n")
            writer.flush()
