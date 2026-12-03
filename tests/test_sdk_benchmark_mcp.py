import tempfile
import unittest
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from core.benchmark import BenchmarkCase, BenchmarkRunner
from core.mcp import MCPBridge
from core.sdk import DarwinSDK, RunResult
from core.tools import ToolRegistry
from core.memory import LocalMemoryStore


class SDKInfrastructureTests(unittest.TestCase):
    def test_sdk_context_manager_closes_runtime(self):
        runtime = Mock()
        with DarwinSDK(runtime) as sdk:
            self.assertIs(sdk.runtime, runtime)
        runtime.close.assert_called_once_with()

    def test_sdk_exposes_cancellation_and_session_controls(self):
        runtime = Mock()
        sdk = DarwinSDK(runtime)
        sdk.cancel()
        sdk.reset_session()
        sdk.resume_session("session-1")
        runtime.cancel_task.assert_called_once_with()
        runtime.reset_section.assert_called_once_with()
        runtime.agent.resume_session.assert_called_once_with("session-1")

    def test_sdk_run_result_exposes_verified_plan_outcome(self):
        decision = SimpleNamespace(task_type="general", mode="answer", risk_level="low", selected_tools=())
        plan = SimpleNamespace(status="completed", steps=[SimpleNamespace()])
        runtime = Mock()
        runtime.run_task.return_value = "tamam"
        runtime.agent.last_decision = decision
        runtime.agent.current_plan = plan
        runtime.agent.session_id = "session-1"
        runtime.agent._active_model = "model"
        runtime.agent._turn_tool_calls = 2

        result = DarwinSDK(runtime).run("selam")

        self.assertTrue(result.success)
        self.assertEqual(result.plan_status, "completed")
        self.assertEqual(result.steps, 1)
        self.assertEqual(result.tool_calls, 2)

    def test_run_result_keeps_legacy_constructor_compatible(self):
        result = RunResult("ok", "session", "model", {})
        self.assertEqual(result.plan_status, "unknown")
        self.assertFalse(result.success)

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

    def test_mcp_read_only_memory_search_is_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            memory = LocalMemoryStore(root / ".darwin" / "memory")
            memory.save_project_fact("MCP memory search fact")
            bridge = MCPBridge(ToolRegistry(root, lambda _: False, terminal_sandbox=False), memory=memory)
            response = bridge.handle({
                "jsonrpc": "2.0", "id": 3, "method": "memory/search",
                "params": {"query": "MCP memory"},
            })
            self.assertIn("MCP memory", response["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
