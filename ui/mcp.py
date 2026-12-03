"""Read-only stdio entry point for MCP-compatible hosts."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from core.mcp import MCPBridge
from core.tools import ToolRegistry
from core.memory import LocalMemoryStore


def main() -> int:
    parser = argparse.ArgumentParser(prog="darwin-mcp")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    if not workspace.is_dir():
        raise SystemExit(f"Workspace klasörü bulunamadı: {workspace}")
    # MCP stdio has no interactive approval UI. Side-effect tools therefore
    # remain denied; a future host can provide a signed section ticket.
    tools = ToolRegistry(workspace, lambda _summary: False, terminal_sandbox=True, permission_mode="read-only")
    memory = LocalMemoryStore(workspace / ".darwin" / "memory")
    MCPBridge(tools, memory=memory).serve_stdio(sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
