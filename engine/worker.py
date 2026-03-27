"""
Job queue consumer — config-driven agent registry.

Polls the jobs table for queued work and dispatches to the appropriate agent.
Agent registry is loaded dynamically from config instead of hardcoded imports.
"""

import asyncio
import os
import time
import uuid

from engine.memory import (
    init_db,
    lock_next_job,
    add_job_event,
    complete_job,
    fail_job,
    set_job_needs_approval,
    create_job,
    log_agent_run,
    create_agent_card,
)
from engine.config_loader import get_config


async def _save_card(user_id: str, agent: str, task: str, result: str) -> None:
    config = get_config()
    pillar = config.pillar_map.get(agent)
    if not pillar:
        return
    title_task = (task or "").strip().replace("\n", " ")
    if len(title_task) > 80:
        title_task = title_task[:77] + "..."
    title = f"{agent}: {title_task}" if title_task else agent
    await create_agent_card(user_id=user_id, pillar=pillar, agent=agent, title=title, content=result)

    # Optional: save to obsidian if configured
    if os.getenv("OBSIDIAN_AUTOSAVE", "0") == "1":
        try:
            from tools.obsidian_tool import default_note_path, write_note
            note_path = default_note_path(pillar=pillar, title=title)
            note = (
                f"# {title}\n\n"
                f"- pillar: {pillar}\n"
                f"- agent: {agent}\n\n"
                f"## Task\n\n{task}\n\n"
                f"## Output\n\n{result}\n"
            )
            await write_note(note_path, note)
        except Exception:
            pass  # obsidian is optional


async def _run_job(worker_id: str, job: dict) -> None:
    job_id = int(job["id"])
    user_id = job["user_id"]
    kind = job["kind"]
    payload = job.get("payload", {}) or {}
    request_id = f"job:{job_id}"

    await add_job_event(job_id, "started", f"Worker {worker_id} started job ({kind}).")

    try:
        if kind == "agent_call":
            tool_name = payload.get("tool_name", "")
            raw_args = payload.get("args", {}) or {}
            task = payload.get("task", "")
            if not task and isinstance(raw_args, dict):
                task = str(raw_args.get("task", ""))
            requires_approval = bool(payload.get("requires_approval", False))
            approved = bool(payload.get("approved", False))
            if requires_approval and not approved:
                await set_job_needs_approval(user_id, job_id, "Needs human approval.")
                await add_job_event(job_id, "needs_approval", "Job paused awaiting approval.")
                return

            config = get_config()
            agent = config.agents.get(tool_name)
            if not agent:
                raise RuntimeError(f"Unknown agent: {tool_name}")

            t0 = time.time()
            result = await agent.run(task)
            dur_ms = int((time.time() - t0) * 1000)

            await log_agent_run(
                user_id=user_id,
                request_id=request_id,
                round_idx=0,
                tool_name=tool_name,
                task=task,
                status="ok",
                duration_ms=dur_ms,
            )
            await _save_card(user_id, tool_name, task, result)

            # Optional follow-ups (enqueue more jobs)
            followups = payload.get("followups", []) or []
            for f in followups:
                if not isinstance(f, dict):
                    continue
                f_kind = f.get("kind")
                f_payload = f.get("payload", {})
                f_status = f.get("status", "queued")
                await create_job(user_id=user_id, kind=f_kind, payload=f_payload, status=f_status)

            await complete_job(user_id, job_id, result_text=result)
            await add_job_event(job_id, "done", f"Completed in {dur_ms}ms.")
            return

        if kind == "save_card":
            pillar = payload.get("pillar", "")
            agent = payload.get("agent", "orchestrator")
            title = payload.get("title", "Untitled")
            content = payload.get("content", "")
            await create_agent_card(user_id=user_id, pillar=pillar, agent=agent, title=title, content=content)
            await complete_job(user_id, job_id, result_text="Saved card.")
            await add_job_event(job_id, "done", "Saved card.")
            return

        raise RuntimeError(f"Unsupported job kind: {kind}")

    except Exception as e:
        await log_agent_run(
            user_id=user_id,
            request_id=request_id,
            round_idx=0,
            tool_name=f"job:{kind}",
            task=str(payload),
            status="error",
            duration_ms=0,
        )
        await fail_job(user_id, job_id, error=str(e))
        await add_job_event(job_id, "failed", str(e))


async def worker_loop(user_id: str | None = None, poll_ms: int = 750) -> None:
    config = get_config()
    if user_id is None:
        user_id = config.get_default_user_id()
    await init_db()
    worker_id = os.getenv("AGENCY_WORKER_ID") or str(uuid.uuid4())[:8]
    print(f"[worker] started worker_id={worker_id} user_id={user_id}")

    while True:
        job = await lock_next_job(user_id, worker_id)
        if not job:
            await asyncio.sleep(poll_ms / 1000)
            continue
        await _run_job(worker_id, job)


if __name__ == "__main__":
    uid = os.getenv("AGENCY_USER_ID")
    asyncio.run(worker_loop(user_id=uid))
