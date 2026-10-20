import tempfile
import unittest
from io import StringIO
from pathlib import Path

from core.benchmark import BenchmarkCase, BenchmarkRunner
from core.mcp import MCPBridge
from core.tools import ToolRegistry


class SDKInfrastructureTests(unittest.TestCase):
    def test_benchmark_runner_reports_missing_expectations(self):
        runner = BenchmarkRunner([BenchmarkCase("one", "say hi", ("hi", "done"))])
        result = runner.run(lambda _: "hi")
        self.assertFalse(result[0].passed)
        self.assertEqual(result[0].missing, ("done",))
        self.assertEqual(BenchmarkRunner.summary(result)["pass_rate"], 0.0)

    def test_mcp_bridge_exposes_and_executes_read_only_tool(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "hello.txt").write_text("hello", encoding="utf-8")
            bridge = MCPBridge(ToolRegistry(root, lambda _: True, terminal_sandbox=False), "s")
            listed = bridge.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertTrue(any(item["name"] == "read_file" for item in listed["result"]["tools"]))
            response = bridge.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "read_file", "arguments": {"path": "hello.txt"}}})
            self.assertIn("hello", response["result"]["content"][0]["text"])

    def test_mcp_stdio_is_newline_delimited_json_rpc(self):
        with tempfile.TemporaryDirectory() as directory:
            bridge = MCPBridge(ToolRegistry(Path(directory), lambda _: True, terminal_sandbox=False), "s")
            output = StringIO()
            bridge.serve_stdio(StringIO('{"jsonrpc":"2.0","id":1,"method":"initialize"}\n'), output)
            self.assertIn('"protocolVersion": "2024-11-05"', output.getvalue())


if __name__ == "__main__":
    unittest.main()
