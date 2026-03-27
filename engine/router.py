"""
Smart router — config-driven tool profiles and execution limits.

OpenClaw approach: tools grouped into PROFILES, not classified per-message.
The LLM gets only the tools for its profile. LLM decides what to call.

Paperclip approach: hard limits on rounds and tool calls per profile to prevent
runaway loops and control token burn.

Profiles:
  - minimal:  no tools, just chat (greetings, thanks, yes/no)
  - standard: core tools + research/web agents for simple lookups
  - full:     all agents + all tools (complex multi-step tasks)

Pipeline: detect profile → filter tools → set history limit → set execution limits
"""

import re
import logging

from engine.config_loader import get_config

logger = logging.getLogger(__name__)

# ── Profile constants ────────────────────────────────────────────────────
PROFILE_MINIMAL = "minimal"
PROFILE_STANDARD = "standard"
PROFILE_FULL = "full"

# ── Hardcoded fallback defaults (matched from Donna) ──────────────────

_DEFAULT_MINIMAL_PATTERNS = [
    r"^(hi|hey|hello|yo|sup|good morning|good evening|good night)\s*[!?.]*$",
    r"^(thanks|thank you|thx|cheers|ok|okay|cool|great|bye|see you)\s*[!?.]*$",
    r"^(perfect|got it|nice|awesome|sounds good|sure thing|noted)\s*[!?.]*$",
    r"^(yes|no|yep|nope|sure|nah|yea|yeah)\s*[!?.]*$",
    r"^how are you\s*\??$",
    r"^what('s| is) up\s*\??$",
    r"^who are you\s*\??$",
]

_DEFAULT_FULL_KEYWORDS = [
    # Research & analysis
    "research", "investigate", "deep dive", "analyze", "look up", "look into",
    # Content creation
    "draft", "write a", "compose", "create a post",
    # Outreach & sales
    "outreach", "cold email", "prospect", "reach out to",
    "linkedin", "blog post", "content plan",
    # CRM
    "update the crm", "add this lead", "log the deal", "pipeline",
    # Calendar
    "find a time and book", "schedule a meeting with",
    # Lead gen
    "find leads", "find prospects", "find agencies", "lead gen", "scrape",
    # Scheduling
    "schedule a task", "recurring", "cron", "every hour", "every day",
    # File ops
    "save to file", "write to file", "git log", "show me the diff",
    # Web/research triggers that need agents
    "price of", "stock price", "gold rate", "gold price",
    "search for", "find me", "get me", "look for",
    "leads in", "agencies in", "companies in",
    "compare", "summarize", "deep research",
    "fetch from", "scrape from", "extract from",
]

# Standard tools — builtins + lightweight agents for simple lookups
_DEFAULT_STANDARD_TOOLS = ["mcp", "obsidian", "remember", "research_agent", "web_agent"]

_DEFAULT_PROFILE_LIMITS = {
    PROFILE_MINIMAL:  {"max_rounds": 1,  "max_tool_calls": 0,  "history_limit": 4},
    PROFILE_STANDARD: {"max_rounds": 4,  "max_tool_calls": 6,  "history_limit": 10},
    PROFILE_FULL:     {"max_rounds": 8,  "max_tool_calls": 15, "history_limit": 16},
}

# Max chars for a message to be considered a greeting
_MINIMAL_MAX_LENGTH = 40


def _get_routing_cfg() -> dict:
    """Return routing config or empty dict if not loaded yet."""
    try:
        return get_config().routing
    except Exception:
        return {}


def _get_patterns(key: str, defaults: list) -> list:
    """Load pattern list from routing.yaml, falling back to defaults."""
    cfg = _get_routing_cfg()
    patterns = cfg.get("profiles", {}).get(key, {})
    if isinstance(patterns, dict):
        return patterns.get("patterns", defaults)
    return defaults


def _get_keywords(key: str, defaults: list) -> list:
    """Load keyword list from routing.yaml, falling back to defaults."""
    cfg = _get_routing_cfg()
    profile = cfg.get("profiles", {}).get(key, {})
    if isinstance(profile, dict):
        return profile.get("keywords", defaults)
    return defaults


def classify_profile(message: str) -> str:
    """
    Classify message into a tool profile (OpenClaw-style).
    minimal = no tools, standard = mcp/memory + web/research, full = all agents.
    """
    msg = message.lower().strip()

    # Check if it needs full agent access FIRST (takes priority)
    full_keywords = _get_keywords(PROFILE_FULL, _DEFAULT_FULL_KEYWORDS)
    for kw in full_keywords:
        if kw in msg:
            return PROFILE_FULL

    # Check minimal (chat) — ONLY for short messages that are purely greetings
    # A message like "hey get me 3 leads" should NOT be minimal
    if len(msg) <= _MINIMAL_MAX_LENGTH:
        minimal_patterns = _get_patterns(PROFILE_MINIMAL, _DEFAULT_MINIMAL_PATTERNS)
        for pattern in minimal_patterns:
            if re.search(pattern, msg):
                return PROFILE_MINIMAL

    # Default: standard profile (has basic agents for lookups)
    return PROFILE_STANDARD


def get_tools_for_profile(profile: str) -> list[str]:
    """Return tool names for the given profile."""
    if profile == PROFILE_MINIMAL:
        return []

    cfg = _get_routing_cfg()
    profiles = cfg.get("profiles", {})

    if profile in profiles and "tools" in profiles[profile]:
        tools = list(profiles[profile]["tools"])
        # Ensure standard always has at least research + web agents
        if profile == PROFILE_STANDARD:
            for agent in ["research_agent", "web_agent"]:
                if agent not in tools:
                    tools.append(agent)
        return tools

    if profile == PROFILE_STANDARD:
        return list(_DEFAULT_STANDARD_TOOLS)

    # Full: return all agent names + all builtin names from config
    try:
        config = get_config()
        return list(config.agents.keys()) + list(config.builtin_names)
    except Exception:
        return list(_DEFAULT_STANDARD_TOOLS)


def get_history_limit(profile: str) -> int:
    """How many messages of history to send based on profile."""
    cfg = _get_routing_cfg()
    profile_cfg = cfg.get("profiles", {}).get(profile, {})
    if isinstance(profile_cfg, dict) and "history_limit" in profile_cfg:
        return int(profile_cfg["history_limit"])
    return _DEFAULT_PROFILE_LIMITS.get(profile, _DEFAULT_PROFILE_LIMITS[PROFILE_FULL]).get("history_limit", 16)


def get_execution_limits(profile: str) -> dict:
    """Return max_rounds and max_tool_calls for the given profile."""
    cfg = _get_routing_cfg()
    profile_cfg = cfg.get("profiles", {}).get(profile, {})
    if isinstance(profile_cfg, dict):
        return {
            "max_rounds": profile_cfg.get("max_rounds", _DEFAULT_PROFILE_LIMITS.get(profile, {}).get("max_rounds", 8)),
            "max_tool_calls": profile_cfg.get("max_tool_calls", _DEFAULT_PROFILE_LIMITS.get(profile, {}).get("max_tool_calls", 15)),
        }
    return dict(_DEFAULT_PROFILE_LIMITS.get(profile, _DEFAULT_PROFILE_LIMITS[PROFILE_FULL]))


# ── Backward-compatible aliases ──────────────────────────────────────────

def classify_intent(message: str) -> str:
    return classify_profile(message)

def get_tools_for_intent(intent: str) -> list[str]:
    return get_tools_for_profile(intent)

INTENT_CHAT = PROFILE_MINIMAL
