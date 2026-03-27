import os
from engine.base_agent import BaseAgent
from tools import fetch, search


class WebAgent(BaseAgent):
    def __init__(self):
        tools = [
            {
                "name": "fetch_url",
                "description": "Fetch and read the content of any URL. Fast HTTP GET.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "Full URL to fetch"},
                        "max_chars": {"type": "integer", "description": "Max characters to return (default 6000)", "default": 6000},
                    },
                    "required": ["url"],
                },
            },
            {
                "name": "search_web",
                "description": "Search the web for additional context.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "count": {"type": "integer", "description": "Number of results (default 5)", "default": 5},
                    },
                    "required": ["query"],
                },
            },
        ]

        prompt_path = os.path.join(os.path.dirname(__file__), "..", "prompts", "web.txt")
        with open(prompt_path) as f:
            system_prompt = f.read()

        super().__init__(
            name="web_agent",
            description="Web browsing specialist — visits URLs and extracts structured information",
            tools=tools,
            system_prompt=system_prompt,
        )

    async def execute_tool(self, tool_name: str, tool_input: dict):
        if tool_name == "fetch_url":
            return await fetch.fetch_url(tool_input["url"], tool_input.get("max_chars", 6000))
        elif tool_name == "search_web":
            return await search.search_web(tool_input["query"], tool_input.get("count", 5))
        return f"Unknown tool: {tool_name}"
