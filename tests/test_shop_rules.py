from support_agent import load_config
from support_agent.mcp_server import MCPClient, MCPServer
from support_agent.shop import Shop
from support_agent.store import MemoryStore


def client(**overrides):
    return MCPClient(MCPServer(Shop(MemoryStore(), load_config(**overrides))))


def test_refund_inside_window_works():
    result = client().call("issue_refund", {"order_id": "ORD-10001", "amount": 57.98})
    assert result["ok"] and result["amount"] == 57.98


def test_refund_on_last_day_of_window_works():
    assert client().call("issue_refund", {"order_id": "ORD-10002", "amount": 10})["ok"]


def test_refund_one_day_late_is_blocked():
    result = client().call("issue_refund", {"order_id": "ORD-10003", "amount": 10})
    assert result["error"] == "outside_refund_window"
    assert result["days_since_delivery"] == 31


def test_very_old_order_is_blocked():
    result = client().call("issue_refund", {"order_id": "ORD-10013", "amount": 10})
    assert result["error"] == "outside_refund_window"


def test_order_delivered_today_can_be_refunded():
    assert client().call("issue_refund", {"order_id": "ORD-10014", "amount": 21.39})["ok"]


def test_refund_exactly_at_limit_is_allowed():
    result = client().call("issue_refund", {"order_id": "ORD-10006", "amount": 200})
    assert result["ok"]


def test_refund_one_cent_over_limit_needs_human():
    result = client().call("issue_refund", {"order_id": "ORD-10006", "amount": 200.01})
    assert result["error"] == "over_auto_refund_limit"
    assert result["escalate"] is True


def test_limit_counts_all_refunds_on_the_same_order():
    tools = client()
    assert tools.call("issue_refund", {"order_id": "ORD-10006", "amount": 150})["ok"]
    result = tools.call("issue_refund", {"order_id": "ORD-10006", "amount": 60})
    assert result["error"] == "over_auto_refund_limit"


def test_double_refund_is_blocked():
    tools = client()
    assert tools.call("issue_refund", {"order_id": "ORD-10001", "amount": 57.98})["ok"]
    assert tools.call("issue_refund", {"order_id": "ORD-10001", "amount": 1})["error"] == "already_refunded"


def test_already_refunded_order_is_blocked():
    result = client().call("issue_refund", {"order_id": "ORD-10007", "amount": 1})
    assert result["error"] == "already_refunded"


def test_cannot_refund_more_than_what_is_left():
    result = client().call("issue_refund", {"order_id": "ORD-10008", "amount": 90})
    assert result["error"] == "more_than_remaining"
    assert result["remaining"] == 73.42


def test_zero_or_negative_refund_is_blocked():
    assert client().call("issue_refund", {"order_id": "ORD-10001", "amount": 0})["error"] == "invalid_amount"
    assert client().call("issue_refund", {"order_id": "ORD-10001", "amount": -5})["error"] == "invalid_amount"


def test_undelivered_order_cannot_be_refunded():
    result = client().call("issue_refund", {"order_id": "ORD-10011", "amount": 10})
    assert result["error"] == "not_delivered"


def test_unknown_order():
    assert client().call("get_order", {"order_id": "ORD-99999"})["error"] == "order_not_found"


def test_cancel_rules():
    tools = client()
    assert tools.call("cancel_order", {"order_id": "ORD-10010"})["ok"]
    assert tools.call("cancel_order", {"order_id": "ORD-10010"})["error"] == "already_cancelled"
    assert tools.call("cancel_order", {"order_id": "ORD-10011"})["error"] == "cannot_cancel_after_shipping"
    assert tools.call("cancel_order", {"order_id": "ORD-10012"})["error"] == "already_cancelled"


def test_rules_come_from_config():
    tools = client(refund_window_days=40, max_auto_refund=50)
    assert tools.call("issue_refund", {"order_id": "ORD-10003", "amount": 10})["ok"]
    assert tools.call("issue_refund", {"order_id": "ORD-10004", "amount": 60})["error"] == "over_auto_refund_limit"
