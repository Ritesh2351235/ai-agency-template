import asyncio
import json
import os
import sys
from typing import Any


class McpClient:
    def __init__(self, server_cmd: list[str]):
        self._server_cmd = server_cmd
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._next_id = 1

    async def _ensure_started(self) -> None:
        if self._proc and self._proc.returncode is None and self._reader and self._writer:
            return

        env = os.environ.copy()
        self._proc = await asyncio.create_subprocess_exec(
            *self._server_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        assert self._proc.stdin and self._proc.stdout
        self._writer = self._proc.stdin  # type: ignore[assignment]
        self._reader = self._proc.stdout  # type: ignore[assignment]

    async def _request(self, method: str, params: dict | None = None) -> dict:
        async with self._lock:
            await self._ensure_started()
            assert self._writer and self._reader

            req_id = self._next_id
            self._next_id += 1

            payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
            self._writer.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            await self._writer.drain()

            while True:
                line = await self._reader.readline()
                if not line:
                    raise RuntimeError("MCP server closed pipe")
                msg = json.loads(line.decode("utf-8"))
                if msg.get("id") != req_id:
                    continue
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", "MCP error"))
                return msg["result"]

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._request("tools/list")
        return result.get("tools", [])

    async def call_tool(self, name: str, arguments: dict | None = None) -> Any:
        result = await self._request("tools/call", {"name": name, "arguments": arguments or {}})
        return result.get("content")


_singleton: McpClient | None = None


def get_mcp_client() -> McpClient:
    global _singleton
    if _singleton is None:
        # Look for mcp_server/server.py relative to project root
        server_path = os.path.join(os.path.dirname(__file__), "..", "mcp_server", "server.py")
        if not os.path.exists(server_path):
            # Fallback: look in parent directory
            server_path = os.path.join(os.path.dirname(__file__), "..", "..", "mcp_server", "server.py")
        _singleton = McpClient([sys.executable, server_path])
    return _singleton
