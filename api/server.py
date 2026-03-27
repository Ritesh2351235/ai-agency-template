import asyncio
import json
import logging
import os
import time

import uvicorn
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pathlib import Path
from pydantic import BaseModel
from dotenv import load_dotenv

# Load .env from project root
load_dotenv(Path(__file__).parent.parent / ".env")

from engine.config_loader import get_config
from engine.memory import (
    init_db,
    save_message,
    get_history,
    update_stats,
    get_stats,
    list_pillars,
    list_agent_cards,
    set_card_pinned,
    list_agent_runs,
    create_job,
    list_jobs,
    list_job_events,
    approve_job,
    get_spend_by_agent,
    get_daily_spend,
    list_tickets,
    list_ticket_events,
    list_policy_decisions,
    create_schedule,
    list_schedules,
    toggle_schedule,
    delete_schedule,
    disconnect_db,
)
from engine.orchestrator import get_response, get_response_stream
import engine.events as agent_events

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
# Silence noisy internal loggers (Prisma query engine, httpx)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(application: FastAPI):
    # Startup
    config = get_config()
    config_dir = Path(__file__).parent.parent / "config"
    prompts_dir = Path(__file__).parent.parent / "prompts"
    if not config._loaded:
        config.load(config_dir, prompts_dir)
    await init_db()
    yield
    # Shutdown
    await disconnect_db()


def _create_app() -> FastAPI:
    """Create and configure the FastAPI app."""
    config = get_config()
    assistant_name = config.assistant.get("name", "AI Agency")
    return FastAPI(title=f"{assistant_name} — API", lifespan=lifespan)


app = _create_app()

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
_cors_env = os.getenv("AGENCY_CORS_ORIGINS", "")
ALLOW_ORIGINS = [o.strip() for o in _cors_env.split(",") if o.strip()] or _DEFAULT_CORS_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Request models ----------

class ChatRequest(BaseModel):
    message: str
    user_id: str | None = None
    wants_voice: bool = False
    input_mode: str = "text"


def _get_user_id(user_id: str | None) -> str:
    if user_id:
        return user_id
    return get_config().get_default_user_id()


def _require_web_client(x_agency_client: str | None) -> None:
    if x_agency_client != "web":
        raise HTTPException(status_code=403, detail="Only available in the web dashboard.")


# ---------- Chat endpoints ----------

@app.post("/chat")
async def chat(req: ChatRequest):
    start = time.time()
    user_id = _get_user_id(req.user_id)

    await save_message(user_id, "user", req.message)
    history = await get_history(user_id, limit=20)

    reply_text, tokens_used = await get_response(history, user_id=user_id)

    await save_message(user_id, "assistant", reply_text)

    elapsed_ms = int((time.time() - start) * 1000)

    return {
        "reply": reply_text,
        "tokens_used": tokens_used,
        "response_time_ms": elapsed_ms,
    }


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """SSE endpoint — streams thinking/agent/text events."""
    start = time.time()
    user_id = _get_user_id(req.user_id)
    await save_message(user_id, "user", req.message)
    history = await get_history(user_id, limit=20)

    async def event_generator():
        full_reply = ""
        tokens_used = 0
        async for event in get_response_stream(history, user_id=user_id):
            evt_type = event.get("type", "text")
            if evt_type == "text":
                full_reply = event.get("content", full_reply)
            yield f"data: {json.dumps(event)}\n\n"

        if full_reply:
            await save_message(user_id, "assistant", full_reply)

        elapsed_ms = int((time.time() - start) * 1000)
        done_event = {
            "type": "done",
            "reply": full_reply,
            "tokens_used": tokens_used,
            "response_time_ms": elapsed_ms,
        }
        yield f"data: {json.dumps(done_event)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ---------- History & Stats ----------

@app.get("/history/{user_id}")
async def history(user_id: str):
    return await get_history(user_id)


@app.get("/stats")
async def stats():
    return await get_stats()


# ---------- Pillars / Agent Cards ----------

@app.get("/pillars/{user_id}")
async def pillars(user_id: str, x_agency_client: str | None = Header(default=None)):
    _require_web_client(x_agency_client)
    return await list_pillars(user_id)


@app.get("/pillar-cards/{user_id}/{pillar}")
async def pillar_cards(
    user_id: str,
    pillar: str,
    x_agency_client: str | None = Header(default=None),
    limit: int = 50,
):
    _require_web_client(x_agency_client)
    return await list_agent_cards(user_id, pillar, limit=limit)


class PinCardRequest(BaseModel):
    pinned: bool


@app.patch("/pillar-cards/{user_id}/{card_id}/pin")
async def pin_card(
    user_id: str,
    card_id: int,
    req: PinCardRequest,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    await set_card_pinned(user_id, card_id, req.pinned)
    return {"ok": True}


# ---------- Agent Runs ----------

@app.get("/agent-runs/{user_id}")
async def agent_runs(
    user_id: str,
    x_agency_client: str | None = Header(default=None),
    limit: int = 100,
):
    _require_web_client(x_agency_client)
    return await list_agent_runs(user_id, limit=limit)


# ---------- Jobs ----------

@app.get("/jobs/{user_id}")
async def jobs(
    user_id: str,
    x_agency_client: str | None = Header(default=None),
    limit: int = 100,
    status: str | None = None,
):
    _require_web_client(x_agency_client)
    return await list_jobs(user_id, limit=limit, status=status)


@app.get("/jobs/{user_id}/{job_id}/events")
async def job_events(
    user_id: str,
    job_id: int,
    x_agency_client: str | None = Header(default=None),
    limit: int = 50,
):
    _require_web_client(x_agency_client)
    return await list_job_events(job_id, limit=limit)


class CreateJobRequest(BaseModel):
    kind: str
    payload: dict
    status: str = "queued"


@app.post("/jobs/{user_id}")
async def create_job_route(
    user_id: str,
    req: CreateJobRequest,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    job_id = await create_job(user_id=user_id, kind=req.kind, payload=req.payload, status=req.status)
    return {"id": job_id}


class ApproveJobRequest(BaseModel):
    approved: bool


@app.patch("/jobs/{user_id}/{job_id}/approve")
async def approve_job_route(
    user_id: str,
    job_id: int,
    req: ApproveJobRequest,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    await approve_job(user_id, job_id, req.approved)
    return {"ok": True}


# ---------- Tickets ----------

@app.get("/tickets/{user_id}")
async def tickets(
    user_id: str,
    x_agency_client: str | None = Header(default=None),
    limit: int = 100,
    status: str | None = None,
):
    _require_web_client(x_agency_client)
    return await list_tickets(user_id, limit=limit, status=status)


@app.get("/tickets/{user_id}/{ticket_id}/events")
async def ticket_events(
    user_id: str,
    ticket_id: int,
    x_agency_client: str | None = Header(default=None),
    limit: int = 50,
):
    _require_web_client(x_agency_client)
    return await list_ticket_events(ticket_id, limit=limit)


# ---------- Policy Log ----------

@app.get("/policy-log")
async def policy_log(
    x_agency_client: str | None = Header(default=None),
    limit: int = 200,
):
    _require_web_client(x_agency_client)
    return await list_policy_decisions(limit=limit)


# ---------- Cost / Budget ----------

@app.get("/cost/today")
async def cost_today(x_agency_client: str | None = Header(default=None)):
    """Daily cost breakdown by agent."""
    _require_web_client(x_agency_client)
    daily = await get_daily_spend()
    by_agent = await get_spend_by_agent(days=1)
    config = get_config()
    return {
        "daily_total": daily,
        "global_cap_usd": config.get_global_cap(),
        "by_agent": [
            {**a, "cap_usd": config.get_agent_cap(a["agent"])}
            for a in by_agent
        ],
    }


@app.get("/cost/history")
async def cost_history(
    days: int = 7,
    x_agency_client: str | None = Header(default=None),
):
    """Cost breakdown by agent over the last N days."""
    _require_web_client(x_agency_client)
    by_agent = await get_spend_by_agent(days=days)
    return {"days": days, "by_agent": by_agent}


# ---------- Schedules ----------

class ScheduleRequest(BaseModel):
    name: str
    cron_expr: str
    kind: str = "agent_call"
    payload: dict = {}


@app.post("/schedules/{user_id}")
async def create_schedule_route(
    user_id: str,
    req: ScheduleRequest,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    sid = await create_schedule(
        user_id=user_id, name=req.name, cron_expr=req.cron_expr,
        kind=req.kind, payload=req.payload,
    )
    return {"id": sid}


@app.get("/schedules/{user_id}")
async def schedules_list(
    user_id: str,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    return await list_schedules(user_id)


@app.patch("/schedules/{user_id}/{schedule_id}/toggle")
async def toggle_schedule_route(
    user_id: str,
    schedule_id: int,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    await toggle_schedule(user_id, schedule_id, True)
    return {"ok": True}


@app.delete("/schedules/{user_id}/{schedule_id}")
async def delete_schedule_route(
    user_id: str,
    schedule_id: int,
    x_agency_client: str | None = Header(default=None),
):
    _require_web_client(x_agency_client)
    await delete_schedule(user_id, schedule_id)
    return {"ok": True}


# ---------- Agent Events (SSE) ----------

@app.get("/agent-events/stream")
async def agent_events_stream():
    async def generate():
        async for event in agent_events.subscribe():
            yield f"data: {json.dumps(event)}\n\n"
    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/agent-events/recent")
async def agent_events_recent(limit: int = 50):
    return agent_events.get_recent(limit)


# ---------- Health ----------

@app.get("/health")
async def health():
    return {"status": "ok"}


# ---------- Run ----------

async def _run():
    config = get_config()
    config_dir = Path(__file__).parent.parent / "config"
    prompts_dir = Path(__file__).parent.parent / "prompts"
    if not config._loaded:
        config.load(config_dir, prompts_dir)
    await init_db()

    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("AGENCY_BIND_HOST", "0.0.0.0")
    uv_config = uvicorn.Config(app, host=host, port=port, log_level="info")
    server = uvicorn.Server(uv_config)

    tasks = [server.serve()]

    # Start worker loop alongside the server
    from engine.worker import worker_loop
    tasks.append(worker_loop())

    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(_run())
