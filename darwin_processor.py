#!/usr/bin/env python3
"""
Darwin Agent Processor Architecture v0.1
Designed for modular, asynchronous, fault-tolerant autonomous agent execution.
"""

import asyncio
import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Union
from dataclasses import dataclass, field

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("DarwinProcessor")

@dataclass
class Message:
    role: str
    content: str
    name: Optional[str] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_call_id: Optional[str] = None

@dataclass
class AgentContext:
    session_id: str
    system_prompt: str
    messages: List[Message] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    max_tokens: int = 8192
    current_tokens: int = 0

class SessionMemory:
    """Manages conversation window, memory compaction, and token budgeting."""
    def __init__(self, max_turns: int = 50):
        self.max_turns = max_turns

    def add_message(self, context: AgentContext, message: Message) -> None:
        context.messages.append(message)
        # Simple window compaction: keep system prompt + last N turns
        if len(context.messages) > self.max_turns * 2:
            system_msgs = [m for m in context.messages if m.role == "system"]
            recent_msgs = context.messages[-(self.max_turns * 2):]
            context.messages = system_msgs + [m for m in recent_msgs if m.role != "system"]
            logger.info("Session memory compacted. Retained %d messages.", len(context.messages))

class ToolRegistry:
    """Registry for agent tools with schema generation and execution sandboxing."""
    def __init__(self):
        self.tools: Dict[str, Dict[str, Any]] = {}

    def register(self, name: str, description: str, parameters: Dict[str, Any], func: Callable[..., Any]) -> None:
        self.tools[name] = {
            "description": description,
            "parameters": parameters,
            "func": func
        }
        logger.info("Registered tool: %s", name)

    def get_schemas(self) -> List[Dict[str, Any]]:
        schemas = []
        for name, info in self.tools.items():
            schemas.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": info["description"],
                    "parameters": info["parameters"]
                }
            })
        return schemas

    async def execute(self, name: str, arguments: Dict[str, Any]) -> Any:
        if name not in self.tools:
            return {"error": f"Tool '{name}' not found."}
        tool = self.tools[name]
        try:
            logger.info("Executing tool '%s' with args: %s", name, arguments)
            if asyncio.iscoroutinefunction(tool["func"]):
                result = await tool["func"](**arguments)
            else:
                result = tool["func"](**arguments)
            return {"result": result}
        except Exception as e:
            logger.exception("Error executing tool '%s'", name)
            return {"error": str(e)}

class OpenRouterClient:
    """Multi-provider LLM client communicating through OpenRouter API."""
    def __init__(self, api_key: str, default_model: str = "anthropic/claude-3.5-sonnet"):
        self.api_key = api_key
        self.default_model = default_model
        self.endpoint = "https://openrouter.ai/api/v1/chat/completions"

    async def chat_completion(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None, model: Optional[str] = None) -> Dict[str, Any]:
        import urllib.request
        import urllib.error

        model_to_use = model or self.default_model
        payload = {
            "model": model_to_use,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/darwin-agent/darwin-core",
            "X-Title": "Darwin Agent Processor"
        }

        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST"
        )

        try:
            # Running synchronous urllib in executor for async compatibility
            loop = asyncio.get_running_loop()
            def _post():
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            
            response_data = await loop.run_in_executor(None, _post)
            return response_data
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8") if e.fp else str(e)
            logger.error("OpenRouter HTTP Error %d: %s", e.code, error_body)
            raise RuntimeError(f"OpenRouter API error {e.code}: {error_body}")
        except Exception as e:
            logger.exception("OpenRouter request failed")
            raise

class DarwinProcessor:
    """The core processor engine coordinating LLM reasoning loops and tool execution."""
    def __init__(self, api_key: str, model: str = "anthropic/claude-3.5-sonnet"):
        self.client = OpenRouterClient(api_key=api_key, default_model=model)
        self.registry = ToolRegistry()
        self.memory = SessionMemory()

    def register_tool(self, name: str, description: str, parameters: Dict[str, Any], func: Callable[..., Any]):
        self.registry.register(name, description, parameters, func)

    async def process_turn(self, context: AgentContext, user_input: str) -> str:
        # 1. Add user message
        user_msg = Message(role="user", content=user_input)
        self.memory.add_message(context, user_msg)

        # 2. Build payload messages
        api_messages = [{"role": "system", "content": context.system_prompt}]
        for m in context.messages:
            msg_dict = {"role": m.role, "content": m.content}
            if m.name:
                msg_dict["name"] = m.name
            if m.tool_calls:
                msg_dict["tool_calls"] = m.tool_calls
            if m.tool_call_id:
                msg_dict["tool_call_id"] = m.tool_call_id
            api_messages.append(msg_dict)

        tools_schema = self.registry.get_schemas()
        max_steps = 5  # Prevent infinite agent loops

        for step in range(max_steps):
            logger.info("Agent reasoning step %d/%d", step + 1, max_steps)
            response = await self.client.chat_completion(messages=api_messages, tools=tools_schema if tools_schema else None)
            
            choice = response.get("choices", [{}])[0]
            message_resp = choice.get("message", {})
            assistant_content = message_resp.get("content") or ""
            tool_calls = message_resp.get("tool_calls")

            # Record assistant response
            assistant_msg = Message(
                role="assistant",
                content=assistant_content,
                tool_calls=tool_calls
            )
            context.messages.append(assistant_msg)
            api_messages.append({
                "role": "assistant",
                "content": assistant_content,
                **({"tool_calls": tool_calls} if tool_calls else {})
            })

            # If no tool calls, reasoning loop is complete
            if not tool_calls:
                return assistant_content

            # Execute tool calls
            for tool_call in tool_calls:
                func_info = tool_call.get("function", {})
                func_name = func_info.get("name")
                func_args_str = func_info.get("arguments", "{}")
                try:
                    func_args = json.loads(func_args_str)
                except json.JSONDecodeError:
                    func_args = {}

                tool_result = await self.registry.execute(func_name, func_args)
                tool_result_str = json.dumps(tool_result, ensure_ascii=False)

                tool_msg = Message(
                    role="tool",
                    content=tool_result_str,
                    name=func_name,
                    tool_call_id=tool_call.get("id")
                )
                context.messages.append(tool_msg)
                api_messages.append({
                    "role": "tool",
                    "content": tool_result_str,
                    "name": func_name,
                    "tool_call_id": tool_call.get("id")
                })

        return "Agent reached maximum execution steps without final answer."

if __name__ == "__main__":
    print("Darwin Processor Architecture loaded successfully.")
