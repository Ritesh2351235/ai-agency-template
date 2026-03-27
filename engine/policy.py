"""
Policy engine — config-driven governance for tool actions.

Every tool call is classified into an action class before execution:
  - AUTO:           Safe, execute immediately (reads, lookups, memory)
  - NEEDS_APPROVAL: Side-effect that needs human confirmation (sends, deletes, writes)
  - BLOCKED:        Forbidden action (destructive ops, budget exceeded)

The policy check runs BEFORE the tool handler, not after.

Action classifications are loaded from policy.yaml via config_loader.
Hardcoded defaults serve as fallback when YAML is absent.
"""

import logging
from engine.memory import log_policy_decision
from engine.config_loader import get_config

logger = logging.getLogger(__name__)

# ── Action classes ────────────────────────────────────────────────────────

AUTO = "AUTO"
NEEDS_APPROVAL = "NEEDS_APPROVAL"
BLOCKED = "BLOCKED"

# ── Hardcoded fallback defaults (used when policy.yaml is missing) ────────

_DEFAULT_AUTO_TOOLS = {
    "research_agent", "web_agent", "git_agent",
    "boards", "remember", "obsidian", "mcp", "schedule",
}

_DEFAULT_APPROVAL_TOOLS = {
    "outreach_agent", "content_agent", "filesystem_agent",
}

_DEFAULT_MIXED_AGENTS = {
    "email_agent", "calendar_agent", "crm_agent", "task_agent",
}

_DEFAULT_WRITE_KEYWORDS = {
    "send", "forward",
    "create", "schedule", "book", "add", "update", "modify", "change",
    "delete", "remove", "cancel", "move", "complete", "close", "set",
    "log", "record", "save", "new",
}

_DEFAULT_DRAFT_KEYWORDS = {"draft", "compose", "write", "reply", "respond"}

_DEFAULT_MCP_AUTO_ACTIONS = {
    "drive.list_files", "drive.search_files",
    "drive.get_file_metadata", "drive.export_doc_as_text",
}

_DEFAULT_MCP_APPROVAL_ACTIONS = {
    "gmail.send_message", "gmail.send_draft",
    "calendar.create_event", "calendar.delete_event", "calendar.update_event",
    "notion.create_page", "notion.update_page", "notion.delete_page",
}

_DEFAULT_MCP_BLOCKED_ACTIONS = {
    "gmail.delete_message", "gmail.delete_draft",
}


def _get_policy_cfg() -> dict:
    """Return policy config or empty dict if not loaded yet."""
    try:
        return get_config().policy
    except Exception:
        return {}


def _auto_tools() -> set:
    cfg = _get_policy_cfg()
    if cfg and "auto" in cfg:
        return set(cfg["auto"])
    return set(_DEFAULT_AUTO_TOOLS)


def _approval_tools() -> set:
    cfg = _get_policy_cfg()
    if cfg and "needs_approval" in cfg:
        return set(cfg["needs_approval"])
    return set(_DEFAULT_APPROVAL_TOOLS)


def _mixed_agents() -> set:
    cfg = _get_policy_cfg()
    if cfg and "mixed" in cfg:
        return set(cfg["mixed"])
    return set(_DEFAULT_MIXED_AGENTS)


def _write_keywords() -> set:
    cfg = _get_policy_cfg()
    if cfg and "write_keywords" in cfg:
        return set(cfg["write_keywords"])
    return set(_DEFAULT_WRITE_KEYWORDS)


def _draft_keywords() -> set:
    cfg = _get_policy_cfg()
    if cfg and "draft_keywords" in cfg:
        return set(cfg["draft_keywords"])
    return set(_DEFAULT_DRAFT_KEYWORDS)


def _mcp_auto_actions() -> set:
    cfg = _get_policy_cfg()
    mcp = cfg.get("mcp", {}) if cfg else {}
    if mcp and "auto" in mcp:
        return set(mcp["auto"])
    return set(_DEFAULT_MCP_AUTO_ACTIONS)


def _mcp_approval_actions() -> set:
    cfg = _get_policy_cfg()
    mcp = cfg.get("mcp", {}) if cfg else {}
    if mcp and "needs_approval" in mcp:
        return set(mcp["needs_approval"])
    return set(_DEFAULT_MCP_APPROVAL_ACTIONS)


def _mcp_blocked_actions() -> set:
    cfg = _get_policy_cfg()
    mcp = cfg.get("mcp", {}) if cfg else {}
    if mcp and "blocked" in mcp:
        return set(mcp["blocked"])
    return set(_DEFAULT_MCP_BLOCKED_ACTIONS)


def _is_write_task(tool_input: dict | None) -> bool:
    """Check if an agent task involves a write/mutation based on keywords.

    Drafting operations (draft, compose, reply) are safe — they create
    drafts, not actual sends. Only actual sends/deletes/mutations need approval.
    """
    if not tool_input:
        return True  # assume write if we can't tell
    task = str(tool_input.get("task", "")).lower()
    # Drafting is safe — it creates drafts, not sends
    if any(kw in task for kw in _draft_keywords()):
        return False
    return any(kw in task for kw in _write_keywords())


def classify_action(tool_name: str, tool_input: dict | None = None) -> str:
    """
    Classify a tool call into AUTO / NEEDS_APPROVAL / BLOCKED.

    For MCP calls, inspects the sub-action name to determine policy.
    For mixed agents (email, calendar, crm, task), inspects the task to
    distinguish reads (AUTO) from writes (NEEDS_APPROVAL).
    """
    if tool_name in _auto_tools():
        # MCP needs deeper inspection
        if tool_name == "mcp" and tool_input:
            action = tool_input.get("action", "")
            if action == "call_tool":
                sub_name = tool_input.get("name", "")
                if sub_name in _mcp_blocked_actions():
                    return BLOCKED
                if sub_name in _mcp_approval_actions():
                    return NEEDS_APPROVAL
                if sub_name in _mcp_auto_actions():
                    return AUTO
            # list_tools and read-only MCP calls are AUTO
        return AUTO

    if tool_name in _mixed_agents():
        return NEEDS_APPROVAL if _is_write_task(tool_input) else AUTO

    if tool_name in _approval_tools():
        return NEEDS_APPROVAL

    # Unknown tool → require approval (safe default)
    return NEEDS_APPROVAL


async def check_policy(
    tool_name: str,
    tool_input: dict | None = None,
    ticket_id: int | None = None,
    budget_ok: bool = True,
) -> tuple[str, str]:
    """
    Run policy check for a tool call.

    Returns (decision, reason) where decision is one of:
      - "allow"   → proceed with execution
      - "deny"    → block and return error to LLM
      - "approve" → queue for human approval

    Budget violations override action class to BLOCKED.
    """
    action_class = classify_action(tool_name, tool_input)

    # Budget override: if budget is exceeded, block everything except reads
    if not budget_ok and action_class != AUTO:
        decision = "deny"
        reason = f"Budget exceeded — {tool_name} blocked"
        await log_policy_decision(
            tool_name=tool_name, action_class=BLOCKED,
            decision=decision, reason=reason, ticket_id=ticket_id,
        )
        logger.warning(f"[policy] BLOCKED {tool_name}: budget exceeded")
        return decision, reason

    if action_class == BLOCKED:
        decision = "deny"
        reason = f"{tool_name} is blocked by policy"
        await log_policy_decision(
            tool_name=tool_name, action_class=action_class,
            decision=decision, reason=reason, ticket_id=ticket_id,
        )
        logger.warning(f"[policy] BLOCKED {tool_name}")
        return decision, reason

    if action_class == NEEDS_APPROVAL:
        decision = "pending_approval"
        reason = f"{tool_name} requires human approval before execution"
        await log_policy_decision(
            tool_name=tool_name, action_class=action_class,
            decision="approve", reason=reason, ticket_id=ticket_id,
        )
        logger.info(f"[policy] NEEDS_APPROVAL {tool_name} → queued for approval")
        return decision, reason

    # AUTO — always allow, don't even log (too noisy for reads)
    return "allow", ""
