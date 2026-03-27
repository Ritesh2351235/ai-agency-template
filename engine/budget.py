"""
Budget guardrails — config-driven per-agent and global spend controls.

Enforces hard caps on token/cost usage to prevent runaway loops.
Budget checks run before each LLM call, not after.

Caps are loaded from budget.yaml via config_loader.
Hardcoded defaults serve as fallback when YAML is absent.
"""

import logging
from engine.memory import get_agent_spend_today, get_daily_spend, log_budget_event, estimate_cost
from engine.config_loader import get_config

logger = logging.getLogger(__name__)

# ── Hardcoded fallback defaults (used when budget.yaml is missing) ────────

_DEFAULT_AGENT_CAPS = {
    "orchestrator":     2.00,
    "research_agent":   0.50,
    "email_agent":      0.30,
    "calendar_agent":   0.20,
    "crm_agent":        0.30,
    "content_agent":    0.40,
    "outreach_agent":   0.40,
    "web_agent":        0.20,
    "task_agent":       0.15,
    "filesystem_agent": 0.10,
    "git_agent":        0.10,
}

_DEFAULT_GLOBAL_CAP = 5.00
_DEFAULT_AGENT_CAP = 0.25


def _get_agent_cap(agent: str) -> float:
    """Get daily cap for an agent from config, falling back to defaults."""
    try:
        return get_config().get_agent_cap(agent)
    except Exception:
        return _DEFAULT_AGENT_CAPS.get(agent, _DEFAULT_AGENT_CAP)


def _get_global_cap() -> float:
    """Get global daily cap from config, falling back to default."""
    try:
        return get_config().get_global_cap()
    except Exception:
        return _DEFAULT_GLOBAL_CAP


async def check_budget(agent: str) -> tuple[bool, str]:
    """
    Check if an agent is within its daily budget.

    Returns (ok, reason). If ok=False, the agent should not make more LLM calls.
    """
    # Check agent-level cap
    agent_cap = _get_agent_cap(agent)
    agent_spend = await get_agent_spend_today(agent)
    agent_cost = agent_spend["cost_usd"]

    if agent_cost >= agent_cap:
        reason = f"{agent} daily budget exceeded: ${agent_cost:.3f} / ${agent_cap:.2f}"
        logger.warning(f"[budget] {reason}")
        return False, reason

    # Check global cap
    global_cap = _get_global_cap()
    global_spend = await get_daily_spend()
    global_cost = global_spend["cost_usd"]

    if global_cost >= global_cap:
        reason = f"Global daily budget exceeded: ${global_cost:.3f} / ${global_cap:.2f}"
        logger.warning(f"[budget] {reason}")
        return False, reason

    return True, ""


async def record_usage(
    *,
    agent: str,
    input_tokens: int,
    output_tokens: int,
    model: str = "claude-haiku-4-5",
    ticket_id: int | None = None,
) -> float:
    """
    Record token usage for an agent. Returns cost in USD.
    """
    cost = estimate_cost(input_tokens, output_tokens, model)
    await log_budget_event(
        agent=agent,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        model=model,
        ticket_id=ticket_id,
    )
    return cost


def budget_summary_line(agent: str, spend: dict, cap: float | None = None) -> str:
    """Format a one-line budget summary for logging."""
    cap = cap or _get_agent_cap(agent)
    pct = (spend["cost_usd"] / cap * 100) if cap > 0 else 0
    return f"{agent}: ${spend['cost_usd']:.3f}/${cap:.2f} ({pct:.0f}%) | {spend['call_count']} calls"
