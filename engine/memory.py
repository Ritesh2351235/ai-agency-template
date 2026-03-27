"""
Database layer — all queries go through Prisma (async, Postgres via Neon).
Every public function signature is unchanged from the SQLite version so
consumers (server.py, orchestrator.py, worker.py, budget.py, policy.py)
need zero changes.
"""

import json
from datetime import datetime, timedelta
from typing import Any

from engine.db import prisma, connect_db, disconnect_db  # noqa: F401


# ── Initialisation ─────────────────────────────────────────────

async def init_db():
    """Connect Prisma and ensure the stats singleton exists."""
    await connect_db()


# ── Messages ───────────────────────────────────────────────────

async def save_message(user_id: str, role: str, content: str):
    await prisma.message.create(
        data={
            "userId": user_id,
            "role": role,
            "content": content,
            "timestamp": datetime.utcnow(),
        }
    )


async def get_history(user_id: str, limit: int = 20) -> list[dict]:
    rows = await prisma.message.find_many(
        where={"userId": user_id},
        order={"id": "desc"},
        take=limit,
    )
    return [
        {"role": r.role, "content": r.content, "timestamp": r.timestamp.isoformat()}
        for r in reversed(rows)
    ]


# ── Stats ──────────────────────────────────────────────────────

MODEL_PRICING = {
    "claude-haiku-4-5":  {"input": 0.80, "output": 4.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-opus-4-6":   {"input": 15.00, "output": 75.00},
}
DEFAULT_PRICING = {"input": 0.80, "output": 4.00}


def estimate_cost(input_tokens: int, output_tokens: int, model: str = "claude-haiku-4-5") -> float:
    pricing = MODEL_PRICING.get(model, DEFAULT_PRICING)
    return (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000


async def update_stats(
    tokens_used: int,
    response_time_ms: int,
    elevenlabs_chars: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
):
    await prisma.stats.update(
        where={"id": 1},
        data={
            "totalMessages": {"increment": 1},
            "totalTokensUsed": {"increment": tokens_used},
            "totalInputTokens": {"increment": input_tokens},
            "totalOutputTokens": {"increment": output_tokens},
            "totalResponseTimeMs": {"increment": response_time_ms},
            "elevenlabsCharsUsed": {"increment": elevenlabs_chars},
        },
    )


async def get_stats() -> dict:
    row = await prisma.stats.find_unique(where={"id": 1})
    if not row:
        return {}
    total_messages = row.totalMessages
    total_tokens = row.totalTokensUsed
    input_tok = row.totalInputTokens or 0
    output_tok = row.totalOutputTokens or 0
    avg_response = row.totalResponseTimeMs // total_messages if total_messages > 0 else 0
    if input_tok or output_tok:
        estimated_cost = round(estimate_cost(input_tok, output_tok), 4)
    else:
        estimated_cost = round(estimate_cost(total_tokens // 2, total_tokens // 2), 4)
    return {
        "total_messages": total_messages,
        "total_tokens_used": total_tokens,
        "total_input_tokens": input_tok,
        "total_output_tokens": output_tok,
        "estimated_cost_usd": estimated_cost,
        "avg_response_time_ms": avg_response,
        "session_started": row.sessionStarted,
        "elevenlabs_chars_used": row.elevenlabsCharsUsed,
    }


# ── Agent Cards ────────────────────────────────────────────────

async def create_agent_card(user_id: str, pillar: str, agent: str, title: str, content: str) -> int:
    card = await prisma.agentcard.create(
        data={
            "userId": user_id,
            "pillar": pillar,
            "agent": agent,
            "title": title,
            "content": content,
            "pinned": False,
        }
    )
    return card.id


async def list_pillars(user_id: str) -> list[dict]:
    # Prisma doesn't support GROUP BY natively — use raw query
    rows = await prisma.query_raw(
        """
        SELECT pillar, COUNT(*)::int as card_count, MAX(created_at) as last_activity
        FROM agent_cards WHERE user_id = $1 GROUP BY pillar
        """,
        user_id,
    )
    return [{"pillar": r["pillar"], "card_count": r["card_count"], "last_activity": r["last_activity"]} for r in rows]


async def list_agent_cards(user_id: str, pillar: str, limit: int = 50) -> list[dict]:
    rows = await prisma.agentcard.find_many(
        where={"userId": user_id, "pillar": pillar},
        order=[{"pinned": "desc"}, {"createdAt": "desc"}],
        take=limit,
    )
    return [
        {
            "id": r.id, "pillar": r.pillar, "agent": r.agent, "title": r.title,
            "content": r.content, "created_at": r.createdAt.isoformat(),
            "updated_at": r.updatedAt.isoformat(), "pinned": r.pinned,
        }
        for r in rows
    ]


async def set_card_pinned(user_id: str, card_id: int, pinned: bool) -> None:
    await prisma.agentcard.update_many(
        where={"id": card_id, "userId": user_id},
        data={"pinned": pinned},
    )


# ── Agent Runs ─────────────────────────────────────────────────

async def log_agent_run(*, user_id: str, request_id: str, round_idx: int, tool_name: str, task: str, status: str, duration_ms: int) -> int:
    run = await prisma.agentrun.create(
        data={
            "userId": user_id,
            "requestId": request_id,
            "roundIdx": round_idx,
            "toolName": tool_name,
            "task": task,
            "status": status,
            "durationMs": duration_ms,
        }
    )
    return run.id


async def list_agent_runs(user_id: str, limit: int = 100) -> list[dict]:
    rows = await prisma.agentrun.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
        take=limit,
    )
    return [
        {
            "id": r.id, "request_id": r.requestId, "round_idx": r.roundIdx,
            "tool_name": r.toolName, "task": r.task, "status": r.status,
            "duration_ms": r.durationMs, "created_at": r.createdAt.isoformat(),
        }
        for r in rows
    ]


# ── Jobs ───────────────────────────────────────────────────────

async def create_job(*, user_id: str, kind: str, payload: dict[str, Any], status: str = "queued", scheduled_for: str | None = None) -> int:
    job = await prisma.job.create(
        data={
            "userId": user_id,
            "status": status,
            "kind": kind,
            "payloadJson": json.dumps(payload),
            "resultText": "",
            "scheduledFor": scheduled_for,
        }
    )
    return job.id


async def add_job_event(job_id: int, event_type: str, message: str) -> None:
    await prisma.jobevent.create(
        data={
            "jobId": job_id,
            "eventType": event_type,
            "message": message,
        }
    )


async def list_jobs(user_id: str, limit: int = 100, status: str | None = None) -> list[dict]:
    where: dict[str, Any] = {"userId": user_id}
    if status:
        where["status"] = status
    rows = await prisma.job.find_many(
        where=where,
        order={"createdAt": "desc"},
        take=limit,
    )
    jobs = []
    for r in rows:
        try:
            payload = json.loads(r.payloadJson)
        except Exception:
            payload = {}
        jobs.append({
            "id": r.id, "user_id": r.userId, "status": r.status, "kind": r.kind,
            "payload": payload, "result_text": r.resultText, "scheduled_for": r.scheduledFor,
            "created_at": r.createdAt.isoformat(), "updated_at": r.updatedAt.isoformat(),
            "locked_at": r.lockedAt, "locked_by": r.lockedBy,
            "attempts": r.attempts, "last_error": r.lastError,
        })
    return jobs


async def list_job_events(job_id: int, limit: int = 50) -> list[dict]:
    rows = await prisma.jobevent.find_many(
        where={"jobId": job_id},
        order={"createdAt": "desc"},
        take=limit,
    )
    return [
        {"id": r.id, "event_type": r.eventType, "message": r.message, "created_at": r.createdAt.isoformat()}
        for r in rows
    ]


async def approve_job(user_id: str, job_id: int, approved: bool) -> None:
    if approved:
        job = await prisma.job.find_first(where={"id": job_id, "userId": user_id})
        if job and job.payloadJson:
            payload = json.loads(job.payloadJson)
            payload["approved"] = True
            await prisma.job.update_many(
                where={"id": job_id, "userId": user_id, "status": "needs_approval"},
                data={"status": "queued", "payloadJson": json.dumps(payload)},
            )
        else:
            await prisma.job.update_many(
                where={"id": job_id, "userId": user_id, "status": "needs_approval"},
                data={"status": "queued"},
            )
    else:
        await prisma.job.update_many(
            where={"id": job_id, "userId": user_id, "status": "needs_approval"},
            data={"status": "failed", "lastError": "Rejected by human"},
        )


async def lock_next_job(user_id: str, worker_id: str) -> dict | None:
    now = datetime.utcnow().isoformat()
    # Use a raw query for the atomic lock-and-update pattern
    rows = await prisma.query_raw(
        """
        UPDATE jobs SET status = 'running', locked_at = $1, locked_by = $2,
               attempts = attempts + 1, updated_at = NOW()
        WHERE id = (
            SELECT id FROM jobs
            WHERE user_id = $3 AND status = 'queued'
              AND (scheduled_for IS NULL OR scheduled_for <= $1)
              AND (locked_at IS NULL OR locked_at = '')
            ORDER BY created_at ASC LIMIT 1
            FOR UPDATE SKIP LOCKED
        )
        RETURNING id, user_id, status, kind, payload_json, scheduled_for, attempts
        """,
        now, worker_id, user_id,
    )
    if not rows:
        return None
    r = rows[0]
    try:
        payload = json.loads(r["payload_json"])
    except Exception:
        payload = {}
    return {
        "id": r["id"], "user_id": user_id, "status": "running",
        "kind": r["kind"], "payload": payload,
        "scheduled_for": r["scheduled_for"], "attempts": r["attempts"],
    }


async def complete_job(user_id: str, job_id: int, result_text: str) -> None:
    await prisma.job.update_many(
        where={"id": job_id, "userId": user_id},
        data={
            "status": "done", "resultText": result_text,
            "lockedAt": None, "lockedBy": None, "lastError": "",
        },
    )


async def fail_job(user_id: str, job_id: int, error: str) -> None:
    await prisma.job.update_many(
        where={"id": job_id, "userId": user_id},
        data={
            "status": "failed", "lockedAt": None,
            "lockedBy": None, "lastError": error,
        },
    )


async def set_job_needs_approval(user_id: str, job_id: int, message: str) -> None:
    await prisma.job.update_many(
        where={"id": job_id, "userId": user_id},
        data={
            "status": "needs_approval", "lockedAt": None,
            "lockedBy": None, "lastError": message,
        },
    )


# ── Tickets ────────────────────────────────────────────────────

TICKET_STATUSES = ("open", "running", "done", "failed", "blocked", "cancelled")


async def create_ticket(*, user_id: str, title: str, description: str = "", agent: str | None = None, request_id: str | None = None, parent_ticket_id: int | None = None, priority: str = "normal") -> int:
    data: dict[str, Any] = {
        "userId": user_id,
        "title": title,
        "description": description,
        "status": "open",
        "priority": priority,
        "agent": agent,
        "requestId": request_id,
    }
    if parent_ticket_id is not None:
        data["parentTicket"] = {"connect": {"id": parent_ticket_id}}
    ticket = await prisma.ticket.create(data=data)
    return ticket.id


async def update_ticket(ticket_id: int, **fields) -> None:
    if not fields:
        return
    # Map snake_case field names to Prisma camelCase
    field_map = {
        "status": "status", "priority": "priority", "agent": "agent",
        "description": "description", "title": "title",
        "input_tokens": "inputTokens", "output_tokens": "outputTokens",
        "tool_calls": "toolCalls", "closed_at": "closedAt",
        "updated_at": "updatedAt", "request_id": "requestId",
    }
    prisma_data: dict[str, Any] = {}
    for k, v in fields.items():
        mapped = field_map.get(k, k)
        prisma_data[mapped] = v
    if fields.get("status") in ("done", "failed", "cancelled"):
        prisma_data["closedAt"] = datetime.utcnow()
    await prisma.ticket.update(where={"id": ticket_id}, data=prisma_data)


async def get_ticket(ticket_id: int) -> dict | None:
    row = await prisma.ticket.find_unique(where={"id": ticket_id})
    if not row:
        return None
    return {
        "id": row.id, "user_id": row.userId, "title": row.title,
        "description": row.description, "status": row.status, "priority": row.priority,
        "agent": row.agent, "parent_ticket_id": row.parentTicketId,
        "request_id": row.requestId, "input_tokens": row.inputTokens,
        "output_tokens": row.outputTokens, "tool_calls": row.toolCalls,
        "created_at": row.createdAt.isoformat(), "updated_at": row.updatedAt.isoformat(),
        "closed_at": row.closedAt.isoformat() if row.closedAt else None,
    }


async def add_ticket_event(*, ticket_id: int, event_type: str, agent: str | None = None, tool_name: str | None = None, detail: str = "", tokens_used: int = 0) -> None:
    await prisma.ticketevent.create(
        data={
            "ticketId": ticket_id,
            "eventType": event_type,
            "agent": agent,
            "toolName": tool_name,
            "detail": detail,
            "tokensUsed": tokens_used,
        }
    )


async def add_ticket_tokens(ticket_id: int, input_tokens: int, output_tokens: int, tool_calls: int = 0) -> None:
    await prisma.ticket.update(
        where={"id": ticket_id},
        data={
            "inputTokens": {"increment": input_tokens},
            "outputTokens": {"increment": output_tokens},
            "toolCalls": {"increment": tool_calls},
        },
    )


async def list_tickets(user_id: str, limit: int = 100, status: str | None = None) -> list[dict]:
    where: dict[str, Any] = {"userId": user_id}
    if status:
        where["status"] = status
    rows = await prisma.ticket.find_many(
        where=where,
        order={"createdAt": "desc"},
        take=limit,
    )
    return [
        {
            "id": r.id, "user_id": r.userId, "title": r.title, "description": r.description,
            "status": r.status, "priority": r.priority, "agent": r.agent,
            "parent_ticket_id": r.parentTicketId, "request_id": r.requestId,
            "input_tokens": r.inputTokens, "output_tokens": r.outputTokens,
            "tool_calls": r.toolCalls, "created_at": r.createdAt.isoformat(),
            "updated_at": r.updatedAt.isoformat(),
            "closed_at": r.closedAt.isoformat() if r.closedAt else None,
        }
        for r in rows
    ]


async def list_ticket_events(ticket_id: int, limit: int = 50) -> list[dict]:
    rows = await prisma.ticketevent.find_many(
        where={"ticketId": ticket_id},
        order={"createdAt": "desc"},
        take=limit,
    )
    return [
        {
            "id": r.id, "ticket_id": r.ticketId, "event_type": r.eventType,
            "agent": r.agent, "tool_name": r.toolName, "detail": r.detail,
            "tokens_used": r.tokensUsed, "created_at": r.createdAt.isoformat(),
        }
        for r in rows
    ]


# ── Budget ─────────────────────────────────────────────────────

async def log_budget_event(*, agent: str, input_tokens: int, output_tokens: int, cost_usd: float, model: str = "", ticket_id: int | None = None) -> None:
    data: dict[str, Any] = {
        "agent": agent,
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "costUsd": cost_usd,
        "model": model,
    }
    if ticket_id is not None:
        data["ticket"] = {"connect": {"id": ticket_id}}
    await prisma.budgetevent.create(data=data)


async def get_agent_spend_today(agent: str) -> dict:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    rows = await prisma.query_raw(
        """
        SELECT COALESCE(SUM(input_tokens), 0)::int as input_tokens,
               COALESCE(SUM(output_tokens), 0)::int as output_tokens,
               COALESCE(SUM(cost_usd), 0.0)::float as cost_usd,
               COUNT(*)::int as call_count
        FROM budget_events WHERE agent = $1 AND created_at >= $2::timestamp
        """,
        agent, today,
    )
    return rows[0] if rows else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "call_count": 0}


async def get_daily_spend() -> dict:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    rows = await prisma.query_raw(
        """
        SELECT COALESCE(SUM(input_tokens), 0)::int as input_tokens,
               COALESCE(SUM(output_tokens), 0)::int as output_tokens,
               COALESCE(SUM(cost_usd), 0.0)::float as cost_usd,
               COUNT(*)::int as call_count
        FROM budget_events WHERE created_at >= $1::timestamp
        """,
        today,
    )
    return rows[0] if rows else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "call_count": 0}


async def get_spend_by_agent(days: int = 1) -> list[dict]:
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()
    rows = await prisma.query_raw(
        """
        SELECT agent,
               SUM(input_tokens)::int as input_tokens,
               SUM(output_tokens)::int as output_tokens,
               SUM(cost_usd)::float as cost_usd,
               COUNT(*)::int as call_count
        FROM budget_events WHERE created_at >= $1::timestamp
        GROUP BY agent ORDER BY cost_usd DESC
        """,
        since,
    )
    return [dict(r) for r in rows]


# ── Policy Log ─────────────────────────────────────────────────

async def log_policy_decision(*, tool_name: str, action_class: str, decision: str, reason: str = "", ticket_id: int | None = None) -> None:
    data: dict[str, Any] = {
        "toolName": tool_name,
        "actionClass": action_class,
        "decision": decision,
        "reason": reason,
    }
    if ticket_id is not None:
        data["ticket"] = {"connect": {"id": ticket_id}}
    await prisma.policydecision.create(data=data)


async def list_policy_decisions(limit: int = 200) -> list[dict]:
    rows = await prisma.policydecision.find_many(
        order={"createdAt": "desc"},
        take=limit,
    )
    return [
        {
            "id": r.id, "ticket_id": r.ticketId, "tool_name": r.toolName,
            "action_class": r.actionClass, "decision": r.decision,
            "reason": r.reason, "created_at": r.createdAt.isoformat(),
        }
        for r in rows
    ]


# ── Sessions ───────────────────────────────────────────────────

SESSION_TIMEOUT_MINUTES = 30


async def get_or_create_session(user_id: str) -> dict:
    import uuid as _uuid
    now = datetime.utcnow()

    row = await prisma.session.find_first(
        where={"userId": user_id, "status": "active"},
        order={"updatedAt": "desc"},
    )
    if row:
        gap_minutes = (now - row.updatedAt).total_seconds() / 60
        if gap_minutes <= SESSION_TIMEOUT_MINUTES:
            return {"session_id": row.sessionId, "summary": row.summary or "", "message_count": row.messageCount}
        await prisma.session.update(
            where={"id": row.id},
            data={"status": "expired"},
        )

    session_id = str(_uuid.uuid4())
    last_msg = await prisma.message.find_first(
        where={"userId": user_id},
        order={"id": "desc"},
    )
    first_msg_id = last_msg.id if last_msg else 0

    await prisma.session.create(
        data={
            "userId": user_id,
            "sessionId": session_id,
            "status": "active",
            "summary": "",
            "messageCount": 0,
            "firstMessageId": first_msg_id,
            "lastMessageId": first_msg_id,
        }
    )
    return {"session_id": session_id, "summary": "", "message_count": 0}


async def get_session_summary(session_id: str) -> str | None:
    row = await prisma.session.find_unique(where={"sessionId": session_id})
    if row and row.summary:
        return row.summary
    return None


async def update_session(session_id: str, summary: str, message_count: int, last_message_id: int | None = None) -> None:
    data: dict[str, Any] = {"summary": summary, "messageCount": message_count}
    if last_message_id is not None:
        data["lastMessageId"] = last_message_id
    await prisma.session.update(
        where={"sessionId": session_id},
        data=data,
    )


async def expire_session(session_id: str) -> None:
    await prisma.session.update(
        where={"sessionId": session_id},
        data={"status": "expired"},
    )


async def get_last_message_id(user_id: str) -> int | None:
    row = await prisma.message.find_first(
        where={"userId": user_id},
        order={"id": "desc"},
    )
    return row.id if row else None


# ── Schedules ──────────────────────────────────────────────────

async def create_schedule(*, user_id: str, name: str, cron_expr: str, kind: str = "agent_call", payload: dict) -> int:
    next_run = _next_cron_time(cron_expr)
    schedule = await prisma.schedule.create(
        data={
            "userId": user_id,
            "name": name,
            "cronExpr": cron_expr,
            "kind": kind,
            "payloadJson": json.dumps(payload),
            "enabled": True,
            "nextRunAt": next_run,
        }
    )
    return schedule.id


async def list_schedules(user_id: str) -> list[dict]:
    rows = await prisma.schedule.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
    )
    results = []
    for r in rows:
        try:
            payload = json.loads(r.payloadJson)
        except Exception:
            payload = {}
        results.append({
            "id": r.id, "name": r.name, "cron_expr": r.cronExpr, "kind": r.kind,
            "payload": payload, "enabled": r.enabled, "last_run_at": r.lastRunAt,
            "next_run_at": r.nextRunAt, "created_at": r.createdAt.isoformat(),
        })
    return results


async def toggle_schedule(user_id: str, schedule_id: int, enabled: bool) -> None:
    await prisma.schedule.update_many(
        where={"id": schedule_id, "userId": user_id},
        data={"enabled": enabled},
    )


async def delete_schedule(user_id: str, schedule_id: int) -> None:
    await prisma.schedule.delete_many(
        where={"id": schedule_id, "userId": user_id},
    )


async def get_due_schedules(user_id: str) -> list[dict]:
    now = datetime.utcnow().isoformat()
    rows = await prisma.schedule.find_many(
        where={
            "userId": user_id,
            "enabled": True,
            "nextRunAt": {"not": None, "lte": now},
        },
    )
    results = []
    for r in rows:
        try:
            payload = json.loads(r.payloadJson)
        except Exception:
            payload = {}
        results.append({"id": r.id, "name": r.name, "cron_expr": r.cronExpr, "kind": r.kind, "payload": payload})
    return results


async def mark_schedule_run(user_id: str, schedule_id: int, cron_expr: str) -> None:
    now = datetime.utcnow().isoformat()
    next_run = _next_cron_time(cron_expr)
    await prisma.schedule.update_many(
        where={"id": schedule_id, "userId": user_id},
        data={"lastRunAt": now, "nextRunAt": next_run},
    )


def _next_cron_time(cron_expr: str) -> str | None:
    now = datetime.utcnow()
    expr = cron_expr.strip().lower()
    if expr.startswith("every "):
        val = expr[6:].strip()
        if val.endswith("m"):
            return (now + timedelta(minutes=int(val[:-1]))).isoformat()
        elif val.endswith("h"):
            return (now + timedelta(hours=int(val[:-1]))).isoformat()
        elif val.endswith("d"):
            return (now + timedelta(days=int(val[:-1]))).isoformat()
    elif expr == "hourly":
        return (now + timedelta(hours=1)).isoformat()
    elif expr.startswith("daily"):
        parts = expr.split()
        if len(parts) >= 2:
            time_parts = parts[1].split(":")
            hour = int(time_parts[0])
            minute = int(time_parts[1]) if len(time_parts) > 1 else 0
            next_dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if next_dt <= now:
                next_dt += timedelta(days=1)
            return next_dt.isoformat()
        return (now + timedelta(days=1)).isoformat()
    return (now + timedelta(hours=1)).isoformat()
