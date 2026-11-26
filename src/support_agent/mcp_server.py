import json


def schema(properties, required):
    return {"type": "object", "properties": properties, "required": required,
            "additionalProperties": False}


TEXT = {"type": "string"}
NUMBER = {"type": "number"}

TOOLS = [
    {"name": "get_order",
     "description": "Look up an order: status, item, amount, dates and refunds so far.",
     "inputSchema": schema({"order_id": TEXT}, ["order_id"])},
    {"name": "issue_refund",
     "description": "Refund money for a delivered order. Business rules are checked here.",
     "inputSchema": schema({"order_id": TEXT, "amount": NUMBER}, ["order_id", "amount"])},
    {"name": "cancel_order",
     "description": "Cancel an order that has not shipped yet.",
     "inputSchema": schema({"order_id": TEXT}, ["order_id"])},
    {"name": "create_ticket",
     "description": "Open a support ticket for a complaint.",
     "inputSchema": schema({"summary": TEXT, "order_id": TEXT}, ["summary"])},
    {"name": "escalate_to_human",
     "description": "Hand the conversation to a human agent.",
     "inputSchema": schema({"reason": TEXT, "summary": TEXT}, ["reason"])},
]

TOOL_NAMES = [tool["name"] for tool in TOOLS]
TYPES = {"string": str, "number": (int, float)}


def check_arguments(tool, arguments):
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    properties = tool["inputSchema"]["properties"]
    for name in tool["inputSchema"]["required"]:
        if name not in arguments:
            return f"missing argument: {name}"
    for name, value in arguments.items():
        if name not in properties:
            return f"unknown argument: {name}"
        expected = TYPES[properties[name]["type"]]
        if isinstance(value, bool) or not isinstance(value, expected):
            return f"wrong type for {name}"
    return ""


def tool_result(data, is_error=False):
    return {"content": [{"type": "text", "text": json.dumps(data)}],
            "structuredContent": data, "isError": is_error}


class MCPServer:
    def __init__(self, shop):
        self.shop = shop

    def handle(self, message):
        if "id" not in message:
            return None
        method = message.get("method")
        params = message.get("params") or {}
        if method == "initialize":
            result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "support-agent-tools", "version": "1.0.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = self.call_tool(params.get("name"), params.get("arguments") or {})
        else:
            return {"jsonrpc": "2.0", "id": message["id"],
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def call_tool(self, name, arguments):
        tool = next((tool for tool in TOOLS if tool["name"] == name), None)
        if tool is None:
            return tool_result({"ok": False, "error": "unknown_tool", "tool": name}, True)
        problem = check_arguments(tool, arguments)
        if problem:
            return tool_result({"ok": False, "error": "invalid_arguments", "detail": problem}, True)
        return tool_result(getattr(self.shop, name)(**arguments))


class MCPClient:
    def __init__(self, server):
        self.server = server
        self.next_id = 0

    def request(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        response = self.server.handle(json.loads(json.dumps(message)))
        if "error" in response:
            raise RuntimeError(response["error"]["message"])
        return response["result"]

    def list_tools(self):
        return self.request("tools/list")["tools"]

    def call(self, name, arguments):
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        return result["structuredContent"]
