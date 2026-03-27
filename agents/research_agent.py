import os
from engine.base_agent import BaseAgent, SubagentRequest
from tools import search, fetch


class ResearchAgent(BaseAgent):
    def __init__(self):
        self._deep_dive_tools = [
            {
                "name": "fetch_url",
                "description": "Fetch and read the full text content of a URL.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to fetch"},
                        "max_chars": {"type": "integer", "default": 8000},
                    },
                    "required": ["url"],
                },
            },
            {
                "name": "scrape_page",
                "description": "Scrape specific elements from a page using CSS selectors.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to scrape"},
                        "selectors": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "CSS selectors to extract",
                        },
                        "max_chars": {"type": "integer", "default": 8000},
                    },
                    "required": ["url"],
                },
            },
        ]

        tools = [
            {
                "name": "search_web",
                "description": "Search the web for current information on any topic. Returns titles, URLs, and descriptions.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query to look up"},
                        "count": {"type": "integer", "description": "Number of results (default 5, max 10)", "default": 5},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "fetch_url",
                "description": "Fetch and read the full text content of a URL. Returns clean plain text.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "Full URL to fetch and read"},
                        "max_chars": {"type": "integer", "description": "Max characters to return (default 5000)", "default": 5000},
                    },
                    "required": ["url"],
                },
            },
            {
                "name": "scrape_page",
                "description": "Scrape a page with CSS selectors to extract structured data.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "Full URL to scrape"},
                        "selectors": {"type": "array", "items": {"type": "string"}, "description": "CSS selectors to extract"},
                        "max_chars": {"type": "integer", "description": "Max characters to return (default 5000)", "default": 5000},
                    },
                    "required": ["url"],
                },
            },
            {
                "name": "deep_dive",
                "description": "Spawn a focused subagent to analyze a single URL in depth. Returns a concise summary.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "URL to deep-dive into"},
                        "focus": {"type": "string", "description": "What to focus on when analyzing"},
                    },
                    "required": ["url", "focus"],
                },
            },
        ]

        prompt_path = os.path.join(os.path.dirname(__file__), "..", "prompts", "research.txt")
        with open(prompt_path) as f:
            system_prompt = f.read()

        super().__init__(
            name="research_agent",
            description="Deep web research specialist — searches, fetches, and synthesizes information",
            tools=tools,
            system_prompt=system_prompt,
        )

    async def execute_tool(self, tool_name: str, tool_input: dict):
        if tool_name == "search_web":
            return await search.search_web(tool_input["query"], tool_input.get("count", 5))
        elif tool_name == "fetch_url":
            return await fetch.fetch_url(tool_input["url"], tool_input.get("max_chars", 8000))
        elif tool_name == "scrape_page":
            return await fetch.scrape_page(tool_input["url"], tool_input.get("selectors"), tool_input.get("max_chars", 8000))
        elif tool_name == "deep_dive":
            url = tool_input["url"]
            focus = tool_input["focus"]
            return await self.run_subagent(SubagentRequest(
                task=f"Fetch and analyze this URL in depth: {url}\n\nFocus on: {focus}\n\nReturn a concise summary (under 500 words) of the key findings.",
                tools=self._deep_dive_tools,
                system_prompt="You are a focused research subagent. Fetch a single URL, analyze its content, and return a concise, fact-dense summary.",
            ))
        return f"Unknown tool: {tool_name}"
