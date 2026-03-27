import os
from engine.base_agent import BaseAgent
from tools import gmail


class EmailAgent(BaseAgent):
    def __init__(self):
        tools = [
            {
                "name": "list_messages",
                "description": "List emails from Gmail inbox. Supports Gmail search query syntax.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Gmail search query", "default": ""},
                        "max_results": {"type": "integer", "description": "Max messages to return (default 10)", "default": 10},
                    },
                    "required": [],
                },
            },
            {
                "name": "get_message",
                "description": "Read the full content of a specific email by message ID.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "message_id": {"type": "string", "description": "Gmail message ID to retrieve"},
                    },
                    "required": ["message_id"],
                },
            },
            {
                "name": "create_draft",
                "description": "Create a draft email. ALWAYS use this instead of sending directly.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "to": {"type": "string", "description": "Recipient email address"},
                        "subject": {"type": "string", "description": "Email subject line"},
                        "body": {"type": "string", "description": "Full email body text"},
                        "cc": {"type": "string", "description": "CC email addresses (optional)", "default": ""},
                    },
                    "required": ["to", "subject", "body"],
                },
            },
            {
                "name": "list_drafts",
                "description": "List existing email drafts.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "max_results": {"type": "integer", "description": "Max drafts to return (default 10)", "default": 10},
                    },
                    "required": [],
                },
            },
            {
                "name": "get_profile",
                "description": "Get the Gmail profile for the authenticated user.",
                "input_schema": {"type": "object", "properties": {}, "required": []},
            },
        ]

        prompt_path = os.path.join(os.path.dirname(__file__), "..", "prompts", "email.txt")
        with open(prompt_path) as f:
            system_prompt = f.read()

        super().__init__(
            name="email_agent",
            description="Email specialist — reads inbox, summarizes, and creates drafts",
            tools=tools,
            system_prompt=system_prompt,
        )

    async def execute_tool(self, tool_name: str, tool_input: dict):
        if tool_name == "list_messages":
            return await gmail.list_messages(tool_input.get("query", ""), tool_input.get("max_results", 10))
        elif tool_name == "get_message":
            return await gmail.get_message(tool_input["message_id"])
        elif tool_name == "create_draft":
            return await gmail.create_draft(tool_input["to"], tool_input["subject"], tool_input["body"], tool_input.get("cc", ""))
        elif tool_name == "list_drafts":
            return await gmail.list_drafts(tool_input.get("max_results", 10))
        elif tool_name == "get_profile":
            return await gmail.get_profile()
        return f"Unknown tool: {tool_name}"
