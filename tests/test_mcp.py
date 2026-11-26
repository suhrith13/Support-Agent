from support_agent import load_config
from support_agent.mcp_server import TOOL_NAMES, MCPServer
from support_agent.shop import Shop
from support_agent.store import MemoryStore


def server():
    return MCPServer(Shop(MemoryStore(), load_config()))


def call(method, params=None):
    return server().handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_initialize():
    result = call("initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert "tools" in result["capabilities"]


def test_tools_list():
    tools = call("tools/list")["result"]["tools"]
    assert [tool["name"] for tool in tools] == TOOL_NAMES
    assert all("inputSchema" in tool for tool in tools)


def test_tools_call_returns_text_and_structured_content():
    result = call("tools/call", {"name": "get_order", "arguments": {"order_id": "ORD-10001"}})["result"]
    assert result["structuredContent"]["order"]["order_id"] == "ORD-10001"
    assert result["content"][0]["type"] == "text"
    assert result["isError"] is False


def test_bad_arguments_are_rejected():
    for arguments in [{}, {"order_id": 5}, {"order_id": "ORD-10001", "admin": True}]:
        result = call("tools/call", {"name": "get_order", "arguments": arguments})["result"]
        assert result["isError"] is True
        assert result["structuredContent"]["error"] == "invalid_arguments"


def test_boolean_is_not_accepted_as_amount():
    arguments = {"order_id": "ORD-10001", "amount": True}
    result = call("tools/call", {"name": "issue_refund", "arguments": arguments})["result"]
    assert result["isError"] is True


def test_unknown_tool_and_method():
    result = call("tools/call", {"name": "delete_database", "arguments": {}})["result"]
    assert result["structuredContent"]["error"] == "unknown_tool"
    assert call("files/read")["error"]["code"] == -32601


def test_notifications_get_no_reply():
    assert server().handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
