"""
Loads all YAML configs and dynamically registers agents.

Singleton access via get_config().
"""

from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PY_TO_JSON: dict[str, str] = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
}


def _api_tool(name: str, desc: str, props: dict[str, str]) -> dict:
    """Build an Anthropic-format tool schema."""
    return {
        "name": name,
        "description": desc,
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": v} for k, v in props.items()},
        },
    }


def _load_yaml(path: Path) -> dict:
    """Load a YAML file, returning {} if it doesn't exist or is empty."""
    if not path.exists():
        logger.warning("Config file not found, using defaults: %s", path)
        return {}
    try:
        with open(path, "r") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.error("Failed to load %s: %s", path, e)
        return {}


def _import_class(module_path: str):
    """
    Import a class from a dotted path like 'agents.research_agent.ResearchAgent'.
    The last component is the class name; everything before is the module.
    """
    parts = module_path.rsplit(".", 1)
    if len(parts) != 2:
        raise ImportError(f"Invalid module path (expected 'module.ClassName'): {module_path}")
    module_name, class_name = parts
    mod = importlib.import_module(module_name)
    return getattr(mod, class_name)


# ---------------------------------------------------------------------------
# Config class
# ---------------------------------------------------------------------------

class Config:
    """Central configuration loaded from YAML files."""

    def __init__(self) -> None:
        self._loaded = False

        # Raw YAML dicts
        self._assistant: dict = {}
        self._agents_cfg: dict = {}
        self._routing: dict = {}
        self._policy: dict = {}
        self._budget: dict = {}

        # Derived
        self._agents: dict[str, Any] = {}           # name -> instantiated agent
        self._agent_descriptions: dict[str, str] = {}
        self._agent_props: dict[str, dict] = {}      # name -> {param: json_type}
        self._pillar_map: dict[str, str] = {}         # agent_name -> pillar
        self._builtin_names: set[str] = set()
        self._prompts_dir: Path | None = None

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load(self, config_dir: str | Path, prompts_dir: str | Path) -> None:
        """Load all YAML configs from *config_dir* and register agents."""
        config_dir = Path(config_dir)
        self._prompts_dir = Path(prompts_dir)

        self._assistant = _load_yaml(config_dir / "assistant.yaml")
        self._agents_cfg = _load_yaml(config_dir / "agents.yaml")
        self._routing = _load_yaml(config_dir / "routing.yaml")
        self._policy = _load_yaml(config_dir / "policy.yaml")
        self._budget = _load_yaml(config_dir / "budget.yaml")

        self._validate()
        self._register_agents()
        self._register_builtins()

        self._loaded = True
        logger.info(
            "Config loaded: %d agents, %d builtins, %d routing profiles",
            len(self._agents),
            len(self._builtin_names),
            len(self._routing.get("profiles", {})),
        )

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate(self) -> None:
        """Run startup sanity checks on loaded configs."""
        # assistant.yaml — require at minimum an orchestrator model
        if not self._assistant.get("orchestrator_model"):
            logger.warning("assistant.yaml: orchestrator_model missing, defaulting to claude-haiku-4-5")
            self._assistant.setdefault("orchestrator_model", "claude-haiku-4-5")

        # budget.yaml — caps must be positive numbers
        budget = self._budget
        if budget:
            cap = budget.get("global_daily_cap_usd")
            if cap is not None and (not isinstance(cap, (int, float)) or cap <= 0):
                raise ValueError(f"budget.yaml: invalid global_daily_cap_usd: {cap}")

        # routing.yaml — each profile should have max_rounds
        for profile_name, profile in self._routing.get("profiles", {}).items():
            if "max_rounds" not in profile:
                logger.warning("routing.yaml: profile '%s' missing max_rounds, defaulting to 4", profile_name)
                profile["max_rounds"] = 4

    # ------------------------------------------------------------------
    # Agent registration
    # ------------------------------------------------------------------

    def _register_agents(self) -> None:
        """Dynamically import and instantiate agent classes."""
        agents_block = self._agents_cfg.get("agents", {})

        for name, spec in agents_block.items():
            module_path = spec.get("module")
            if not module_path:
                logger.warning("Agent '%s' has no module path, skipping", name)
                continue

            # Parse input_params → JSON-typed property map
            raw_params = spec.get("input_params", {})
            props: dict[str, str] = {}
            for param, ptype in raw_params.items():
                json_type = _PY_TO_JSON.get(str(ptype), "string")
                props[param] = json_type

            self._agent_descriptions[name] = spec.get("description", "")
            self._agent_props[name] = props

            if spec.get("pillar"):
                self._pillar_map[name] = spec["pillar"]

            # Try to import and instantiate
            try:
                cls = _import_class(module_path)
                self._agents[name] = cls()
                logger.info("Registered agent: %s (%s)", name, module_path)
            except Exception as e:
                logger.error("Failed to import agent '%s' from '%s': %s", name, module_path, e)

    def _register_builtins(self) -> None:
        """Register builtin tool definitions (no dynamic import needed)."""
        builtins_block = self._agents_cfg.get("builtins", {})

        for name, spec in builtins_block.items():
            self._builtin_names.add(name)

            raw_params = spec.get("input_params", {})
            props: dict[str, str] = {}
            for param, ptype in raw_params.items():
                json_type = _PY_TO_JSON.get(str(ptype), "string")
                props[param] = json_type

            self._agent_descriptions[name] = spec.get("description", "")
            self._agent_props[name] = props

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def prompts_dir(self) -> Path | None:
        """Path to prompts directory."""
        return self._prompts_dir

    @property
    def assistant(self) -> dict:
        """Raw assistant.yaml config."""
        return self._assistant

    @property
    def agents(self) -> dict[str, Any]:
        """Map of agent name -> instantiated agent object."""
        return self._agents

    @property
    def agent_descriptions(self) -> dict[str, str]:
        """Map of tool name (agents + builtins) -> description."""
        return self._agent_descriptions

    @property
    def agent_props(self) -> dict[str, dict]:
        """Map of tool name -> {param: json_type}."""
        return self._agent_props

    @property
    def pillar_map(self) -> dict[str, str]:
        """Map of agent name -> pillar name."""
        return self._pillar_map

    @property
    def builtin_names(self) -> set[str]:
        """Set of builtin tool names (not backed by an agent class)."""
        return set(self._builtin_names)

    @property
    def api_tools(self) -> list[dict]:
        """Full list of Anthropic-format tool dicts (agents + builtins)."""
        tools: list[dict] = []

        # Agent tools
        for name in self._agents:
            desc = self._agent_descriptions.get(name, "")
            props = self._agent_props.get(name, {})
            tools.append(_api_tool(name, desc, props))

        # Builtin tools
        for name in self._builtin_names:
            desc = self._agent_descriptions.get(name, "")
            props = self._agent_props.get(name, {})
            tools.append(_api_tool(name, desc, props))

        return tools

    @property
    def routing(self) -> dict:
        """Raw routing.yaml config."""
        return self._routing

    @property
    def policy(self) -> dict:
        """Raw policy.yaml config."""
        return self._policy

    @property
    def budget(self) -> dict:
        """Raw budget.yaml config."""
        return self._budget

    # ------------------------------------------------------------------
    # Accessor methods
    # ------------------------------------------------------------------

    def get_agent_cap(self, agent_name: str) -> float:
        """Return the daily USD cap for *agent_name*."""
        agent_caps = self._budget.get("agent_caps", {})
        if agent_name in agent_caps:
            return float(agent_caps[agent_name])
        return float(self._budget.get("default_agent_cap_usd", 0.25))

    def get_global_cap(self) -> float:
        """Return the global daily USD cap."""
        return float(self._budget.get("global_daily_cap_usd", 5.00))

    def get_default_user_id(self) -> str:
        """Return the default user ID from assistant.yaml."""
        return self._assistant.get("default_user_id", "client1")


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_config: Config | None = None


def get_config() -> Config:
    """Return the singleton Config instance (must call .load() first)."""
    global _config
    if _config is None:
        _config = Config()
    return _config
