"""
In-memory event bus for streaming agent activity to the frontend in real-time.
Events are broadcast to all connected SSE clients.
"""
import asyncio
import time
from collections import deque
from dataclasses import dataclass, field, asdict
from typing import AsyncGenerator

# Keep last 200 events in memory for late-joining clients
_MAX_HISTORY = 200


@dataclass
class AgentEvent:
    """A single event in the agent execution trace."""
    timestamp: float
    request_id: str
    event_type: str  # "round_start", "tool_call", "tool_result", "agent_start", "agent_done", "handoff", "subagent_start", "subagent_done", "error", "thinking"
    agent_name: str = ""
    tool_name: str = ""
    detail: str = ""
    round_idx: int = 0
    duration_ms: int = 0
    status: str = ""  # "ok", "error", "pending"
    parent_agent: str = ""  # for subagents/handoffs


_history: deque[dict] = deque(maxlen=_MAX_HISTORY)
_subscribers: list[asyncio.Queue] = []


def emit(event: AgentEvent) -> None:
    """Emit an event to all subscribers and add to history."""
    data = asdict(event)
    _history.append(data)
    dead = []
    for q in _subscribers:
        try:
            q.put_nowait(data)
        except asyncio.QueueFull:
            dead.append(q)
    for q in dead:
        _subscribers.remove(q)


async def subscribe() -> AsyncGenerator[dict, None]:
    """Subscribe to the event stream. Yields events as dicts."""
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    _subscribers.append(q)
    # Send recent history first
    for ev in _history:
        yield ev
    try:
        while True:
            event = await q.get()
            yield event
    finally:
        if q in _subscribers:
            _subscribers.remove(q)


def get_recent(limit: int = 50) -> list[dict]:
    """Get recent events from history."""
    items = list(_history)
    return items[-limit:]


def emit_thinking(request_id: str) -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="thinking",
        detail="Processing...",
        status="pending",
    ))


def emit_round_start(request_id: str, round_idx: int) -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="round_start",
        round_idx=round_idx,
        detail=f"Orchestration round {round_idx + 1}",
        status="pending",
    ))


def emit_tool_call(request_id: str, round_idx: int, tool_name: str, detail: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="tool_call",
        tool_name=tool_name,
        round_idx=round_idx,
        detail=detail[:200],
        status="pending",
    ))


def emit_tool_result(request_id: str, round_idx: int, tool_name: str, status: str, duration_ms: int, detail: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="tool_result",
        tool_name=tool_name,
        round_idx=round_idx,
        status=status,
        duration_ms=duration_ms,
        detail=detail[:300],
    ))


def emit_agent_start(request_id: str, round_idx: int, agent_name: str, task: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="agent_start",
        agent_name=agent_name,
        round_idx=round_idx,
        detail=task[:200],
        status="pending",
    ))


def emit_agent_done(request_id: str, round_idx: int, agent_name: str, status: str, duration_ms: int, detail: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="agent_done",
        agent_name=agent_name,
        round_idx=round_idx,
        status=status,
        duration_ms=duration_ms,
        detail=detail[:300],
    ))


def emit_handoff(request_id: str, round_idx: int, from_agent: str, to_agent: str, task: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="handoff",
        agent_name=to_agent,
        parent_agent=from_agent,
        round_idx=round_idx,
        detail=task[:200],
        status="pending",
    ))


def emit_subagent_start(request_id: str, parent_agent: str, detail: str = "") -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="subagent_start",
        parent_agent=parent_agent,
        detail=detail[:200],
        status="pending",
    ))


def emit_subagent_done(request_id: str, parent_agent: str, status: str, duration_ms: int) -> None:
    emit(AgentEvent(
        timestamp=time.time(),
        request_id=request_id,
        event_type="subagent_done",
        parent_agent=parent_agent,
        status=status,
        duration_ms=duration_ms,
    ))
