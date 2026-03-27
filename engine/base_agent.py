import os
import re
import shutil
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import anthropic

# claude_agent_sdk is optional — only needed for CLI fallback path
try:
    from claude_agent_sdk import (
        ClaudeSDKClient,
        ClaudeAgentOptions,
        AssistantMessage,
        TextBlock,
        tool as sdk_tool,
        create_sdk_mcp_server,
    )
    _HAS_AGENT_SDK = True
except ImportError:
    _HAS_AGENT_SDK = False


@dataclass
class HandoffResult:
    """Signal from an agent to hand off work to another agent."""
    target_agent: str
    task: str
    context: dict | None = None


@dataclass
class SubagentRequest:
    """Request to spawn a lightweight subagent for a focused subtask."""
    task: str
    tools: list  # subset of parent's tools
    system_prompt: str | None = None


from engine.llm_client import has_api_key, is_billing_error

logger = logging.getLogger(__name__)

_JSON_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": str,
    "object": str,
}

# ── Smart model routing ─────────────────────────────────────────────────────
# Use Haiku for simple tasks (list, check, read, status) — 10x cheaper.
# Use Sonnet only for complex tasks (research, draft, analyze, create).
# Model names configurable via env vars; defaults to Claude latest.

_MODEL_EXPENSIVE = os.getenv("AGENCY_MODEL_COMPLEX", "claude-sonnet-4-6")
_MODEL_CHEAP = os.getenv("AGENCY_MODEL_SIMPLE", "claude-haiku-4-5")

_SIMPLE_PATTERNS = re.compile(
    r"\b(list|show|check|get|read|status|what('?s| is| are)|how many|count|fetch|view|look up|find|search)\b",
    re.IGNORECASE,
)
_COMPLEX_PATTERNS = re.compile(
    r"\b(research|analyze|draft|write|create|compose|plan|strategy|compare|summarize a|deep dive|outreach|generate)\b",
    re.IGNORECASE,
)

_MAX_TOOL_RESULT_CHARS = 4000  # Prune tool results to save context tokens


def _pick_model(task: str) -> str:
    """Pick Haiku or Sonnet based on task complexity."""
    if _COMPLEX_PATTERNS.search(task):
        return _MODEL_EXPENSIVE
    if _SIMPLE_PATTERNS.search(task):
        return _MODEL_CHEAP
    # Default to cheap for unrecognized patterns
    return _MODEL_CHEAP


def _make_tool_fn(execute_tool, tool_name: str):
    """Create an async wrapper that delegates to the agent's execute_tool method."""
    async def fn(args):
        result = await execute_tool(tool_name, args)
        return {"content": [{"type": "text", "text": str(result)}]}
    return fn


class BaseAgent(ABC):
    def __init__(self, name: str, description: str, tools: list, system_prompt: str):
        self.name = name
        self.description = description
        self.tools = tools          # Anthropic-format tool schemas
        self.system_prompt = system_prompt

    def _build_mcp_server(self):
        """Build an in-process MCP server from this agent's Anthropic-format tool definitions."""
        if not _HAS_AGENT_SDK:
            raise ImportError("claude_agent_sdk not installed")
        sdk_tools = []
        for t in self.tools:
            t_name = t["name"]
            t_desc = t["description"]
            props = t["input_schema"].get("properties", {})
            param_types = {
                k: _JSON_TYPE_MAP.get(v.get("type", "string"), str)
                for k, v in props.items()
            }
            fn = _make_tool_fn(self.execute_tool, t_name)
            tool_fn = sdk_tool(t_name, t_desc, param_types)(fn)
            sdk_tools.append(tool_fn)
        return create_sdk_mcp_server(f"{self.name}_tools", tools=sdk_tools)

    async def _run_via_api(self, task: str) -> str:
        """Run via Anthropic API with tool_use loop. self.tools are already Anthropic-format."""
        client = anthropic.AsyncAnthropic()
        messages = [{"role": "user", "content": task}]
        model = _pick_model(task)
        logger.info(f"[{self.name}] using {model} for: {task[:80]}")
        last_text = "Task completed."

        for _ in range(5):  # max_turns
            response = await client.messages.create(
                model=model,
                max_tokens=2048,
                system=self.system_prompt,
                tools=self.tools,
                messages=messages,
            )
            for block in response.content:
                if block.type == "text":
                    last_text = block.text

            if response.stop_reason != "tool_use":
                break

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    try:
                        result = await self.execute_tool(block.name, dict(block.input))
                    except Exception as e:
                        result = f"Tool error: {e}"
                    # Context pruning: truncate large tool results to save tokens
                    result_str = str(result)
                    if len(result_str) > _MAX_TOOL_RESULT_CHARS:
                        result_str = result_str[:_MAX_TOOL_RESULT_CHARS] + "\n...(truncated)"
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_str,
                    })
            messages.append({"role": "user", "content": tool_results})

        return last_text

    async def _run_via_cli(self, task: str) -> str:
        """Fallback: run via Claude CLI (uses Claude.ai plan, no API credits needed)."""
        if not _HAS_AGENT_SDK:
            return "CLI fallback unavailable — claude_agent_sdk is not installed."
        server = self._build_mcp_server()
        options = ClaudeAgentOptions(
            system_prompt=self.system_prompt,
            mcp_servers={self.name: server},
            max_turns=10,
            cli_path=shutil.which("claude"),
            env={"ANTHROPIC_API_KEY": ""},
        )
        last_text = "Task completed."
        async with ClaudeSDKClient(options=options) as client:
            await client.query(task)
            async for msg in client.receive_response():
                if isinstance(msg, AssistantMessage):
                    for block in msg.content:
                        if isinstance(block, TextBlock):
                            last_text = block.text
        return last_text

    async def run(self, task: str, context: dict = {}) -> str:
        """Try Anthropic API first; fall back to Claude CLI if no credits."""
        if has_api_key():
            try:
                return await self._run_via_api(task)
            except Exception as e:
                if is_billing_error(e):
                    logger.warning(f"[{self.name}] API billing error — falling back to CLI: {e}")
                else:
                    raise
        return await self._run_via_cli(task)

    @abstractmethod
    async def execute_tool(self, tool_name: str, tool_input: dict):
        pass
