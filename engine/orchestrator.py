import asyncio
import json
import logging
import os
import shutil
import time
import uuid

import anthropic

from engine.config_loader import get_config
from engine.base_agent import HandoffResult
from engine.llm_client import has_api_key, is_billing_error
from engine import events as agent_events

from engine.memory import (
    create_agent_card, list_pillars, list_agent_cards, set_card_pinned,
    log_agent_run, create_ticket, update_ticket, add_ticket_event, add_ticket_tokens,
    update_stats, create_job,
    create_schedule, list_schedules, toggle_schedule, delete_schedule,
    get_or_create_session, get_session_summary, update_session, get_last_message_id,
)
from engine.db import prisma
from engine.mcp_client import get_mcp_client
from engine.policy import check_policy
from engine.budget import check_budget, record_usage
from engine.router import classify_profile, get_tools_for_profile, get_history_limit, get_execution_limits, PROFILE_MINIMAL

logger = logging.getLogger(__name__)


# ── Shared handler functions ─────────────────────────────────────────────────

async def _save_agent_output_to_pillar(*, user_id, agent_name, task, result):
    config = get_config()
    pillar = config.pillar_map.get(agent_name)
    if not pillar:
        return
    title_task = (task or "").strip().replace("\n", " ")
    if len(title_task) > 80:
        title_task = title_task[:77] + "..."
    title = f"{agent_name}: {title_task}" if title_task else agent_name
    try:
        await create_agent_card(
            user_id=user_id, pillar=pillar, agent=agent_name, title=title, content=result,
        )
    except Exception:
        return


_PROMPT_CACHE: dict[str, str] = {}


def _load_prompt(profile: str = "full") -> str:
    config = get_config()
    if profile in _PROMPT_CACHE:
        return _PROMPT_CACHE[profile]
    prompt_profiles = config.assistant.get("prompt_profiles", {})
    filename = prompt_profiles.get(profile, config.assistant.get("prompt_file", "orchestrator.txt"))
    prompts_dir = config.prompts_dir
    path = os.path.join(prompts_dir, filename)
    if not os.path.exists(path):
        # Fallback to full prompt
        path = os.path.join(prompts_dir, config.assistant.get("prompt_file", "orchestrator.txt"))
    if not os.path.exists(path):
        text = f"You are {config.assistant.get('name', 'Atlas')}, an AI assistant."
    else:
        with open(path) as f:
            text = f.read()
    # Append persistent memory if available
    memory_file = config.assistant.get("memory_file", "memory.md")
    memory_path = os.path.join(prompts_dir, memory_file)
    if os.path.exists(memory_path):
        with open(memory_path) as f:
            text += "\n\n--- PERSISTENT MEMORY ---\n" + f.read()
    # Substitute template variables
    agent_desc_lines = []
    for name, desc in config.agent_descriptions.items():
        if name not in config.builtin_names:
            agent_desc_lines.append(f"- {name}: {desc}")
    text = text.replace("{assistant_name}", config.assistant.get("name", "Atlas"))
    text = text.replace("{user_name}", config.get_default_user_id())
    text = text.replace("{agent_descriptions}", "\n".join(agent_desc_lines))
    _PROMPT_CACHE[profile] = text
    return text


def _build_prompt(messages: list[dict], session_summary: str | None = None) -> str:
    parts = []
    if session_summary:
        parts.append(f"SESSION CONTEXT (summary of our conversation so far):\n{session_summary}\n")
    for m in messages[:-1]:
        role = m["role"].upper()
        content = m["content"]
        if isinstance(content, str):
            parts.append(f"{role}: {content}")
    current = messages[-1]["content"] if messages else ""
    if parts:
        history = "\n".join(parts)
        return f"Conversation history:\n{history}\n\nCurrent message: {current}"
    return current


_CONFIRMATION_PHRASES = {
    "yes", "y", "yep", "yeah", "ok", "okay", "sure", "confirm",
    "approved", "approve", "go ahead", "do it", "yes confirm",
}

_ACTION_CONTEXT_HINTS = (
    "queued for approval", "needs approval", "jobs panel", "create",
    "add lead", "notion", "crm", "update lead", "save this process",
)


def _resolve_profile_with_context(profile: str, messages: list[dict]) -> str:
    if profile != PROFILE_MINIMAL or not messages:
        return profile
    latest_msg = str(messages[-1].get("content", "")).strip().lower()
    if latest_msg not in _CONFIRMATION_PHRASES:
        return profile
    recent = messages[-6:] if len(messages) > 6 else messages
    recent_text = " ".join(str(m.get("content", "")).lower() for m in recent)
    if any(hint in recent_text for hint in _ACTION_CONTEXT_HINTS):
        return "full"
    return profile


# ── Built-in tool handlers ─────────────────────────────────────────────────

async def _handle_boards(inputs: dict) -> str:
    config = get_config()
    action = inputs.get("action", "")
    user_id = inputs.get("user_id", config.get_default_user_id()) or config.get_default_user_id()
    if action == "list_pillars":
        pillars = await list_pillars(user_id)
        if not pillars:
            return "No pillars/cards yet."
        return "\n".join(f"- {p['pillar']}: {p['card_count']} cards (last: {p['last_activity']})" for p in pillars)
    if action == "list_cards":
        pillar = (inputs.get("pillar") or "").strip()
        limit = int(inputs.get("limit") or 20)
        cards = await list_agent_cards(user_id, pillar, limit=limit)
        if not cards:
            return f"No cards in pillar: {pillar}"
        lines = []
        for c in cards:
            pin = " [pinned]" if c["pinned"] else ""
            lines.append(f"- #{c['id']}{pin} {c['title']} ({c['agent']}, {c['created_at']})")
        return "\n".join(lines)
    if action == "pin_card":
        card_id = int(inputs.get("card_id") or 0)
        pinned = bool(inputs.get("pinned"))
        await set_card_pinned(user_id, card_id, pinned)
        return "OK"
    if action == "save_card":
        pillar = (inputs.get("pillar") or "").strip()
        agent = (inputs.get("agent") or "assistant").strip()
        title = (inputs.get("title") or "").strip() or "Untitled"
        content = (inputs.get("content") or "").strip()
        card_id = await create_agent_card(user_id=user_id, pillar=pillar, agent=agent, title=title, content=content)
        return f"Saved as card #{card_id} in {pillar}."
    return f"Unknown boards action: {action}"


async def _handle_mcp(inputs: dict) -> str:
    action = inputs.get("action", "")
    client = get_mcp_client()
    if action == "list_tools":
        return str(await client.list_tools())
    if action == "call_tool":
        raw_args = inputs.get("arguments", {}) or {}
        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args)
            except Exception:
                raw_args = {}
        return str(await client.call_tool(inputs.get("name", ""), raw_args))
    return f"Unknown mcp action: {action}"


async def _handle_memory(inputs: dict) -> str:
    # Import knowledge_graph tools lazily
    from tools import knowledge_graph
    action = inputs.get("action", "")
    if action == "create_entity":
        return await knowledge_graph.create_entity(
            inputs.get("name", ""), inputs.get("entity_type", ""),
            [inputs["observation"]] if inputs.get("observation") else None,
        )
    elif action == "add_observation":
        return await knowledge_graph.add_observation(inputs.get("name", ""), inputs.get("observation", ""))
    elif action == "create_relation":
        return await knowledge_graph.create_relation(
            inputs.get("from_entity", ""), inputs.get("relation", ""), inputs.get("to_entity", ""),
        )
    elif action == "search":
        return await knowledge_graph.search_entities(inputs.get("query", ""))
    elif action == "get":
        return await knowledge_graph.get_entity(inputs.get("name", ""))
    elif action == "list":
        return await knowledge_graph.list_entities(inputs.get("query", ""))
    return f"Unknown memory action: {action}"


async def _handle_obsidian(inputs: dict) -> str:
    from tools import obsidian_tool
    action = inputs.get("action", "")
    if action == "read_note":
        return await obsidian_tool.read_note(inputs.get("path", ""), int(inputs.get("max_chars") or 20000))
    if action == "write_note":
        return await obsidian_tool.write_note(inputs.get("path", ""), inputs.get("content", ""))
    if action == "append_note":
        return await obsidian_tool.append_note(
            inputs.get("path", ""), inputs.get("content", ""), bool(inputs.get("add_timestamp", False)),
        )
    if action == "search_notes":
        return await obsidian_tool.search_notes(inputs.get("query", ""), int(inputs.get("max_results") or 10))
    return f"Unknown obsidian action: {action}"


async def _handle_schedule(inputs: dict) -> str:
    config = get_config()
    action = inputs.get("action", "")
    user_id = config.get_default_user_id()
    if action == "create":
        name = inputs.get("name", "").strip() or "Unnamed schedule"
        cron_expr = inputs.get("cron_expr", "").strip()
        agent = inputs.get("agent", "").strip()
        task = inputs.get("task", "").strip()
        if not cron_expr:
            return "Error: cron_expr is required (e.g. 'every 2h', 'daily 09:00')"
        if not agent:
            return "Error: agent name is required (e.g. 'research_agent')"
        if not task:
            return "Error: task description is required"
        schedule_id = await create_schedule(
            user_id=user_id, name=name, cron_expr=cron_expr,
            kind="agent_call", payload={"tool_name": agent, "task": task},
        )
        return f"Created schedule #{schedule_id}: '{name}' — {agent} runs {cron_expr}"
    elif action == "list":
        schedules = await list_schedules(user_id)
        if not schedules:
            return "No schedules configured."
        lines = []
        for s in schedules:
            status = "enabled" if s["enabled"] else "disabled"
            lines.append(
                f"- #{s['id']} {s['name']} ({s['cron_expr']}, {status}) — "
                f"agent: {s['payload'].get('tool_name', '?')}, last: {s.get('last_run_at', 'never')}"
            )
        return "\n".join(lines)
    elif action == "toggle":
        schedule_id = int(inputs.get("schedule_id") or 0)
        enabled = bool(inputs.get("enabled", True))
        await toggle_schedule(user_id, schedule_id, enabled)
        return f"Schedule #{schedule_id} {'enabled' if enabled else 'disabled'}."
    elif action == "delete":
        schedule_id = int(inputs.get("schedule_id") or 0)
        await delete_schedule(user_id, schedule_id)
        return f"Schedule #{schedule_id} deleted."
    return f"Unknown schedule action: {action}"


_BUILTIN_HANDLERS = {
    "mcp": _handle_mcp,
    "obsidian": _handle_obsidian,
    "boards": _handle_boards,
    "remember": _handle_memory,
    "schedule": _handle_schedule,
}


def _filter_tools(tool_names: list[str]) -> list[dict]:
    config = get_config()
    if not tool_names:
        return []
    return [t for t in config.api_tools if t["name"] in tool_names]


# ── Dispatch helpers (parallel execution + handoff support) ──────────────────

async def _dispatch_builtin(block, user_id: str, request_id: str, round_idx: int) -> dict:
    handler = _BUILTIN_HANDLERS[block.name]
    agent_events.emit_tool_call(request_id, round_idx, block.name, str(block.input)[:200])
    try:
        t0 = time.time()
        result = await handler(block.input)
        dur = int((time.time() - t0) * 1000)
        await log_agent_run(
            user_id=user_id, request_id=request_id, round_idx=round_idx,
            tool_name=block.name, task=str(block.input), status="ok", duration_ms=dur,
        )
        agent_events.emit_tool_result(request_id, round_idx, block.name, "ok", dur, str(result)[:300])
    except Exception as e:
        result = f"{block.name} error: {e}"
        await log_agent_run(
            user_id=user_id, request_id=request_id, round_idx=round_idx,
            tool_name=block.name, task=str(block.input), status="error", duration_ms=0,
        )
        agent_events.emit_tool_result(request_id, round_idx, block.name, "error", 0, str(e)[:300])
    return {"type": "tool_result", "tool_use_id": block.id, "content": str(result)}


async def _dispatch_agent(
    block, user_id: str, request_id: str, round_idx: int,
    prior_results: dict, max_handoffs: int = 3,
) -> dict:
    config = get_config()
    agent = config.agents.get(block.name)
    if not agent:
        return {"type": "tool_result", "tool_use_id": block.id, "content": f"Unknown agent: {block.name}"}

    task = block.input.get("task", "")
    if block.name == "web_agent":
        url = block.input.get("url", "")
        task = f"URL: {url}\nTask: {task}"
    elif block.name == "outreach_agent":
        targets = block.input.get("targets", "")
        if targets:
            task = f"{task}\nTargets: {targets}"

    context = {}
    if prior_results:
        context["prior_agent_results"] = "\n\n".join(
            f"[{name}]: {text[:2000]}" for name, text in prior_results.items()
        )

    current_agent_name = block.name
    all_results = []

    for handoff_idx in range(max_handoffs + 1):
        agent_events.emit_agent_start(request_id, round_idx, current_agent_name, task[:200])
        try:
            t0 = time.time()
            agent._request_id = request_id
            result = await agent.run(task, context=context if context else None)
            duration_ms = int((time.time() - t0) * 1000)

            await _save_agent_output_to_pillar(
                user_id=user_id, agent_name=current_agent_name, task=task,
                result=result if isinstance(result, str) else str(result),
            )
            await log_agent_run(
                user_id=user_id, request_id=request_id, round_idx=round_idx,
                tool_name=current_agent_name, task=task, status="ok", duration_ms=duration_ms,
            )

            if isinstance(result, HandoffResult):
                agent_events.emit_agent_done(request_id, round_idx, current_agent_name, "handoff", duration_ms)
                target = config.agents.get(result.target_agent)
                if not target:
                    all_results.append(f"[{current_agent_name}] tried to hand off to unknown agent: {result.target_agent}")
                    break
                agent_events.emit_handoff(request_id, round_idx, current_agent_name, result.target_agent, result.task[:200])
                all_results.append(f"[{current_agent_name}] -> handed off to {result.target_agent}")
                agent = target
                task = result.task
                current_agent_name = result.target_agent
                context = result.context or {}
                if prior_results:
                    context["prior_agent_results"] = "\n\n".join(
                        f"[{name}]: {text[:2000]}" for name, text in prior_results.items()
                    )
                continue
            else:
                agent_events.emit_agent_done(request_id, round_idx, current_agent_name, "ok", duration_ms, str(result)[:300])
                all_results.append(str(result))
                break

        except Exception as e:
            agent_events.emit_agent_done(request_id, round_idx, current_agent_name, "error", 0, str(e)[:300])
            all_results.append(f"Agent error ({current_agent_name}): {e}")
            await log_agent_run(
                user_id=user_id, request_id=request_id, round_idx=round_idx,
                tool_name=current_agent_name, task=task, status="error", duration_ms=0,
            )
            break

    return {"type": "tool_result", "tool_use_id": block.id, "content": "\n\n".join(all_results)}


# ── API path (budget/policy/tickets + parallel dispatch) ──────────────────────

async def _api_loop(
    prompt: str, system_prompt: str, user_id: str, request_id: str,
    tools: list[dict] | None = None, ticket_id: int | None = None,
    execution_limits: dict | None = None,
) -> str:
    config = get_config()
    client = anthropic.AsyncAnthropic()
    messages = [{"role": "user", "content": prompt}]
    last_text = "I've completed the task."
    active_tools = tools if tools is not None else config.api_tools
    model = config.assistant.get("orchestrator_model", "claude-haiku-4-5")
    assistant_name = config.assistant.get("name", "orchestrator")

    limits = execution_limits or {"max_rounds": 8, "max_tool_calls": 15}
    max_rounds = limits["max_rounds"]
    max_tool_calls = limits["max_tool_calls"]
    total_tool_calls = 0
    total_input = 0
    total_output = 0
    prior_results: dict[str, str] = {}

    for round_idx in range(max_rounds):
        budget_ok, budget_reason = await check_budget(assistant_name)
        if not budget_ok:
            logger.warning(f"[orchestrator] Budget exceeded: {budget_reason}")
            if ticket_id:
                await add_ticket_event(
                    ticket_id=ticket_id, event_type="budget_exceeded",
                    agent=assistant_name, detail=budget_reason,
                )
            last_text = f"I've hit my daily budget limit. {budget_reason}"
            break

        agent_events.emit_round_start(request_id, round_idx)

        kwargs = dict(model=model, max_tokens=2048, system=system_prompt, messages=messages)
        if active_tools:
            kwargs["tools"] = active_tools
        response = await client.messages.create(**kwargs)

        inp = response.usage.input_tokens if hasattr(response, "usage") else 0
        out = response.usage.output_tokens if hasattr(response, "usage") else 0
        total_input += inp
        total_output += out
        await record_usage(agent=assistant_name, input_tokens=inp, output_tokens=out, model=model, ticket_id=ticket_id)

        for block in response.content:
            if block.type == "text":
                last_text = block.text

        if response.stop_reason != "tool_use":
            break

        tool_blocks = [b for b in response.content if b.type == "tool_use"]
        if not tool_blocks:
            break

        builtin_blocks = [b for b in tool_blocks if b.name in _BUILTIN_HANDLERS]
        agent_blocks = [b for b in tool_blocks if b.name not in _BUILTIN_HANDLERS]

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []

        # Phase 1: Builtins — policy check then parallel dispatch
        allowed_builtins = []
        for block in builtin_blocks:
            total_tool_calls += 1
            if total_tool_calls > max_tool_calls:
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Tool call limit reached ({max_tool_calls}). Summarize and respond."})
                continue
            decision, reason = await check_policy(block.name, dict(block.input), ticket_id=ticket_id, budget_ok=budget_ok)
            if decision == "deny":
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"BLOCKED by policy: {reason}"})
                continue
            allowed_builtins.append(block)

        if allowed_builtins:
            results = await asyncio.gather(
                *[_dispatch_builtin(b, user_id, request_id, round_idx) for b in allowed_builtins],
                return_exceptions=True,
            )
            for i, res in enumerate(results):
                if isinstance(res, Exception):
                    tool_results.append({"type": "tool_result", "tool_use_id": allowed_builtins[i].id, "content": f"Builtin error: {res}"})
                else:
                    tool_results.append(res)

        # Phase 2: Agents — policy check then parallel dispatch
        allowed_agents = []
        for block in agent_blocks:
            total_tool_calls += 1
            if total_tool_calls > max_tool_calls:
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Tool call limit reached ({max_tool_calls}). Summarize and respond."})
                continue
            decision, reason = await check_policy(block.name, dict(block.input), ticket_id=ticket_id, budget_ok=budget_ok)
            if decision == "deny":
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"BLOCKED by policy: {reason}"})
                continue
            if decision == "pending_approval":
                tool_input = dict(block.input)
                job_id = await create_job(
                    user_id=user_id, kind="agent_call",
                    payload={"tool_name": block.name, "task": str(tool_input.get("task", "")), "args": tool_input, "requires_approval": True},
                    status="needs_approval",
                )
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"QUEUED FOR APPROVAL (job #{job_id}): {reason}. Tell the user this action is pending their approval in the Jobs panel."})
                continue
            allowed_agents.append(block)

        if allowed_agents:
            results = await asyncio.gather(
                *[_dispatch_agent(b, user_id, request_id, round_idx, prior_results) for b in allowed_agents],
                return_exceptions=True,
            )
            for i, res in enumerate(results):
                if isinstance(res, Exception):
                    tool_results.append({"type": "tool_result", "tool_use_id": allowed_agents[i].id, "content": f"Agent error: {res}"})
                else:
                    tool_results.append(res)
                    agent_name = allowed_agents[i].name
                    result_content = res.get("content", "")
                    if result_content and not result_content.startswith("Agent error"):
                        prior_results[agent_name] = result_content

        messages.append({"role": "user", "content": tool_results})

    if ticket_id:
        await add_ticket_tokens(ticket_id, total_input, total_output, total_tool_calls)
    await update_stats(
        tokens_used=total_input + total_output, response_time_ms=0,
        input_tokens=total_input, output_tokens=total_output,
    )
    return last_text


# ── CLI fallback path ─────────────────────────────────────────────────────────

async def _cli_loop(prompt: str, system_prompt: str, user_id: str, request_id: str) -> str:
    try:
        from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, AssistantMessage, TextBlock, tool as sdk_tool, create_sdk_mcp_server
    except ImportError:
        logger.warning("[orchestrator] claude_agent_sdk not installed — CLI fallback unavailable")
        return "CLI fallback is not available. Please set ANTHROPIC_API_KEY."

    config = get_config()
    tools = []

    for agent_name, agent in config.agents.items():
        schema = config.agent_props.get(agent_name, {"task": "string"})
        desc = config.agent_descriptions.get(agent_name, agent_name)
        param_types = {k: str if v == "string" else int if v == "integer" else float if v == "number" else bool if v == "boolean" else str for k, v in schema.items()}

        async def _run_agent(args, _n=agent_name, _a=agent, _uid=user_id, _rid=request_id):
            task = args.get("task", "")
            try:
                result = await _a.run(task)
                await _save_agent_output_to_pillar(user_id=_uid, agent_name=_n, task=task, result=result)
                await log_agent_run(user_id=_uid, request_id=_rid, round_idx=0, tool_name=_n, task=task, status="ok", duration_ms=0)
            except Exception as e:
                result = f"Agent error ({_n}): {e}"
            return {"content": [{"type": "text", "text": result}]}

        tools.append(sdk_tool(agent_name, desc, param_types)(_run_agent))

    @sdk_tool("boards", "Access pillar boards.", {"action": str, "pillar": str, "limit": int, "card_id": int, "pinned": bool, "title": str, "content": str, "agent": str})
    async def boards_fn(args):
        return {"content": [{"type": "text", "text": str(await _handle_boards({**args, "user_id": user_id}))}]}

    @sdk_tool("remember", "Store important information in long-term memory.", {"action": str, "name": str, "entity_type": str, "observation": str, "from_entity": str, "relation": str, "to_entity": str, "query": str})
    async def memory_fn(args):
        return {"content": [{"type": "text", "text": str(await _handle_memory(args))}]}

    @sdk_tool("mcp", "Call tools on local MCP server.", {"action": str, "name": str, "arguments": str})
    async def mcp_fn(args):
        return {"content": [{"type": "text", "text": str(await _handle_mcp(args))}]}

    @sdk_tool("schedule", "Manage scheduled/recurring tasks.", {"action": str, "name": str, "cron_expr": str, "agent": str, "task": str, "schedule_id": int, "enabled": bool})
    async def schedule_fn(args):
        return {"content": [{"type": "text", "text": str(await _handle_schedule(args))}]}

    tools.extend([boards_fn, memory_fn, mcp_fn, schedule_fn])

    server = create_sdk_mcp_server("agency_tools", tools=tools)
    options = ClaudeAgentOptions(
        system_prompt=system_prompt, mcp_servers={"agency": server},
        max_turns=8, cli_path=shutil.which("claude"), env={"ANTHROPIC_API_KEY": ""},
    )
    last_text = "I've completed the task."
    async with ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        async for msg in client.receive_response():
            if isinstance(msg, AssistantMessage):
                for block in msg.content:
                    if isinstance(block, TextBlock):
                        last_text = block.text
    return last_text


# ── Session compaction ─────────────────────────────────────────────────────────

async def _update_session_summary(user_id: str, session_id: str, messages: list[dict], reply_text: str):
    current_summary = await get_session_summary(session_id)
    user_msg = messages[-1]["content"][:500] if messages else ""
    assistant_msg = reply_text[:500]
    exchange = f"USER: {user_msg}\nASSISTANT: {assistant_msg}"

    summary_prompt = (
        "Update this conversation summary with the new exchange.\n"
        "Keep under 200 words. Focus on: current task, decisions made, "
        "key details (names/dates/specifics), what's next.\n"
        "Preserve critical context from the existing summary. "
        "Drop resolved or irrelevant items.\n\n"
        f"{'Current summary: ' + current_summary if current_summary else '(New session)'}\n\n"
        f"New exchange:\n{exchange}\n\nUpdated summary:"
    )
    client = anthropic.AsyncAnthropic()
    response = await client.messages.create(model="claude-haiku-4-5", max_tokens=300, messages=[{"role": "user", "content": summary_prompt}])
    summary_text = response.content[0].text

    last_id = await get_last_message_id(user_id)
    old_count = 0
    session_row = await prisma.session.find_unique(where={"sessionId": session_id})
    if session_row:
        old_count = session_row.messageCount or 0
    await update_session(session_id, summary_text, old_count + 2, last_id)
    logger.info(f"[compaction] session={session_id[:8]} summary updated ({len(summary_text)} chars)")


async def _safe_update_session(user_id: str, session_id: str, messages: list[dict], reply_text: str):
    try:
        await _update_session_summary(user_id, session_id, messages, reply_text)
    except Exception as e:
        logger.warning(f"[compaction] session summary update failed: {e}")


# ── Public entry points ────────────────────────────────────────────────────────

async def get_response(messages: list[dict], user_id: str | None = None) -> tuple[str, int]:
    config = get_config()
    user_id = user_id or config.get_default_user_id()
    request_id = str(uuid.uuid4())

    latest_msg = messages[-1]["content"] if messages else ""
    profile = classify_profile(latest_msg)
    profile = _resolve_profile_with_context(profile, messages)
    tool_names = get_tools_for_profile(profile)
    history_limit = get_history_limit(profile)
    execution_limits = get_execution_limits(profile)
    system_prompt = _load_prompt(profile)

    session = await get_or_create_session(user_id)
    session_id = session["session_id"]
    session_summary = session["summary"] or None

    trimmed = messages[-history_limit:] if len(messages) > history_limit else messages
    prompt = _build_prompt(trimmed, session_summary=session_summary)
    tools = _filter_tools(tool_names)

    assistant_name = config.assistant.get("name", "orchestrator")
    ticket_title = (latest_msg[:80] + "...") if len(latest_msg) > 80 else latest_msg
    ticket_id = await create_ticket(
        user_id=user_id, title=ticket_title, description=latest_msg,
        agent=assistant_name, request_id=request_id, priority="normal",
    )
    await update_ticket(ticket_id, status="running")

    logger.info(
        f"[router] ticket=#{ticket_id} profile={profile} tools={len(tools)}/{len(config.api_tools)} "
        f"history={len(trimmed)}/{len(messages)} session={session_id[:8]} limits={execution_limits}"
    )

    agent_events.emit_thinking(request_id)

    try:
        if has_api_key():
            try:
                text = await _api_loop(
                    prompt, system_prompt, user_id, request_id,
                    tools=tools, ticket_id=ticket_id, execution_limits=execution_limits,
                )
                await update_ticket(ticket_id, status="done")
                asyncio.create_task(_safe_update_session(user_id, session_id, trimmed, text))
                return text, 0
            except Exception as e:
                if is_billing_error(e):
                    logger.warning(f"[orchestrator] API billing error — falling back to CLI: {e}")
                else:
                    await update_ticket(ticket_id, status="failed")
                    raise

        try:
            text = await asyncio.wait_for(
                _cli_loop(prompt, system_prompt, user_id, request_id), timeout=90.0,
            )
        except asyncio.TimeoutError:
            logger.warning("[orchestrator] CLI fallback timed out after 90s")
            await update_ticket(ticket_id, status="failed")
            return "I'm running slow right now — please try again in a moment.", 0

        await update_ticket(ticket_id, status="done")
        asyncio.create_task(_safe_update_session(user_id, session_id, trimmed, text))
        return text, 0

    except Exception:
        await update_ticket(ticket_id, status="failed")
        raise


# ── Streaming ────────────────────────────────────────────────────────────────

async def _api_loop_stream(
    prompt: str, system_prompt: str, user_id: str, request_id: str,
    tools: list[dict] | None = None, ticket_id: int | None = None,
    execution_limits: dict | None = None,
):
    config = get_config()
    client = anthropic.AsyncAnthropic()
    messages = [{"role": "user", "content": prompt}]
    last_text = "I've completed the task."
    active_tools = tools if tools is not None else config.api_tools
    model = config.assistant.get("orchestrator_model", "claude-haiku-4-5")
    assistant_name = config.assistant.get("name", "orchestrator")

    limits = execution_limits or {"max_rounds": 8, "max_tool_calls": 15}
    max_rounds = limits["max_rounds"]
    max_tool_calls = limits["max_tool_calls"]
    total_tool_calls = 0
    total_input = 0
    total_output = 0
    prior_results: dict[str, str] = {}

    for turn in range(max_rounds):
        budget_ok, budget_reason = await check_budget(assistant_name)
        if not budget_ok:
            yield {"type": "text", "content": f"Budget limit reached. {budget_reason}"}
            break

        kwargs = dict(model=model, max_tokens=2048, system=system_prompt, messages=messages)
        if active_tools:
            kwargs["tools"] = active_tools
        response = await client.messages.create(**kwargs)

        inp = response.usage.input_tokens if hasattr(response, "usage") else 0
        out = response.usage.output_tokens if hasattr(response, "usage") else 0
        total_input += inp
        total_output += out
        await record_usage(agent=assistant_name, input_tokens=inp, output_tokens=out, model=model, ticket_id=ticket_id)

        for block in response.content:
            if block.type == "text":
                last_text = block.text

        # Only stream text on the FINAL round (no more tool calls)
        if response.stop_reason != "tool_use":
            yield {"type": "text", "content": last_text}
            break

        tool_blocks = [b for b in response.content if b.type == "tool_use"]
        if not tool_blocks:
            break

        builtin_blocks = [b for b in tool_blocks if b.name in _BUILTIN_HANDLERS]
        agent_blocks = [b for b in tool_blocks if b.name not in _BUILTIN_HANDLERS]
        messages.append({"role": "assistant", "content": response.content})
        tool_results = []

        # Builtins
        allowed_builtins = []
        for block in builtin_blocks:
            total_tool_calls += 1
            if total_tool_calls > max_tool_calls:
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Tool call limit reached ({max_tool_calls})."})
                continue
            decision, reason = await check_policy(block.name, dict(block.input), ticket_id=ticket_id, budget_ok=budget_ok)
            if decision == "deny":
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"BLOCKED by policy: {reason}"})
                continue
            allowed_builtins.append(block)

        if allowed_builtins:
            bres = await asyncio.gather(*[_dispatch_builtin(b, user_id, request_id, turn) for b in allowed_builtins], return_exceptions=True)
            for i, res in enumerate(bres):
                tool_results.append(res if not isinstance(res, Exception) else {"type": "tool_result", "tool_use_id": allowed_builtins[i].id, "content": f"Error: {res}"})

        # Agents
        allowed_agents = []
        for block in agent_blocks:
            total_tool_calls += 1
            if total_tool_calls > max_tool_calls:
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Tool call limit reached ({max_tool_calls})."})
                continue
            decision, reason = await check_policy(block.name, dict(block.input), ticket_id=ticket_id, budget_ok=budget_ok)
            if decision == "deny":
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"BLOCKED by policy: {reason}"})
                continue
            if decision == "pending_approval":
                tool_input = dict(block.input)
                job_id = await create_job(user_id=user_id, kind="agent_call", payload={"tool_name": block.name, "task": str(tool_input.get("task", "")), "args": tool_input, "requires_approval": True}, status="needs_approval")
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"QUEUED FOR APPROVAL (job #{job_id}): {reason}."})
                continue
            allowed_agents.append(block)

        if allowed_agents:
            # Emit agent_start events for all dispatched agents
            for block in allowed_agents:
                yield {"type": "agent_start", "agent": block.name}
            ares = await asyncio.gather(*[_dispatch_agent(b, user_id, request_id, turn, prior_results) for b in allowed_agents], return_exceptions=True)
            for i, res in enumerate(ares):
                yield {"type": "agent_done", "agent": allowed_agents[i].name}
                if isinstance(res, Exception):
                    tool_results.append({"type": "tool_result", "tool_use_id": allowed_agents[i].id, "content": f"Error: {res}"})
                else:
                    tool_results.append(res)
                    rc = res.get("content", "")
                    if rc and not rc.startswith("Agent error"):
                        prior_results[allowed_agents[i].name] = rc

        messages.append({"role": "user", "content": tool_results})

    if ticket_id:
        await add_ticket_tokens(ticket_id, total_input, total_output, total_tool_calls)
    await update_stats(tokens_used=total_input + total_output, response_time_ms=0, input_tokens=total_input, output_tokens=total_output)


def _safe_serialize(obj) -> dict:
    try:
        if isinstance(obj, dict):
            return {k: str(v)[:200] for k, v in obj.items()}
        return {"value": str(obj)[:200]}
    except Exception:
        return {}


async def get_response_stream(messages: list[dict], user_id: str | None = None):
    config = get_config()
    user_id = user_id or config.get_default_user_id()
    request_id = str(uuid.uuid4())

    latest_msg = messages[-1]["content"] if messages else ""
    profile = classify_profile(latest_msg)
    profile = _resolve_profile_with_context(profile, messages)
    tool_names = get_tools_for_profile(profile)
    history_limit = get_history_limit(profile)
    execution_limits = get_execution_limits(profile)
    system_prompt = _load_prompt(profile)

    session = await get_or_create_session(user_id)
    session_id = session["session_id"]
    session_summary = session["summary"] or None
    trimmed = messages[-history_limit:] if len(messages) > history_limit else messages
    prompt = _build_prompt(trimmed, session_summary=session_summary)
    tools = _filter_tools(tool_names)

    assistant_name = config.assistant.get("name", "orchestrator")
    ticket_title = (latest_msg[:80] + "...") if len(latest_msg) > 80 else latest_msg
    ticket_id = await create_ticket(user_id=user_id, title=ticket_title, description=latest_msg, agent=assistant_name, request_id=request_id)
    await update_ticket(ticket_id, status="running")

    logger.info(f"[router/stream] ticket=#{ticket_id} profile={profile} tools={len(tools)}/{len(config.api_tools)} history={len(trimmed)}/{len(messages)} session={session_id[:8]}")

    yield {"type": "thinking"}
    agent_events.emit_thinking(request_id)

    last_reply = ""
    if has_api_key():
        try:
            async for event in _api_loop_stream(prompt, system_prompt, user_id, request_id, tools=tools, ticket_id=ticket_id, execution_limits=execution_limits):
                if event.get("type") == "text":
                    last_reply = event.get("content", last_reply)
                yield event
            await update_ticket(ticket_id, status="done")
            asyncio.create_task(_safe_update_session(user_id, session_id, trimmed, last_reply))
            return
        except Exception as e:
            if is_billing_error(e):
                logger.warning(f"[orchestrator] API billing error — falling back to CLI: {e}")
            else:
                await update_ticket(ticket_id, status="failed")
                raise

    try:
        text = await asyncio.wait_for(_cli_loop(prompt, system_prompt, user_id, request_id), timeout=90.0)
        await update_ticket(ticket_id, status="done")
        asyncio.create_task(_safe_update_session(user_id, session_id, trimmed, text))
    except asyncio.TimeoutError:
        text = "I'm running slow right now — please try again in a moment."
        await update_ticket(ticket_id, status="failed")
    yield {"type": "text", "content": text}
