import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from helpers import fake_llm, make_agent

from support_agent import load_config
from support_agent.agent import SupportAgent
from support_agent.llm import make_openai_llm
from support_agent.mcp_server import MCPClient
from support_agent.schema import Decision, TurnResult, parse_decision
from support_agent.store import FileStore


def test_threads_are_kept_apart():
    agent, _ = make_agent()
    agent.chat_sync("alice", "where is my order ORD-10001?")
    result = agent.chat_sync("bob", "where is my order?")
    assert result["tools_used"] == []
    assert "order number" in result["reply"]


def test_facts_survive_compaction_over_30_turns():
    agent, store = make_agent()
    agent.chat_sync("t1", "I want a refund for ORD-10009")
    compacted = False
    for _ in range(30):
        compacted |= agent.chat_sync("t1", "what payment methods do you accept?")["compacted"]
    state = store.get("thread:t1")
    assert compacted
    assert len(state["messages"]) <= load_config()["keep_recent_messages"]
    assert "ORD-10009" not in json.dumps(state["messages"])
    assert state["facts"]["refunds"] == {"ORD-10009": 23.38}
    result = agent.chat_sync("t1", "did my refund go through?")
    assert result["tools_used"] == ["get_order"]
    assert "23.38" in result["reply"]


def test_summary_stays_small():
    agent, store = make_agent()
    for _ in range(60):
        agent.chat_sync("t1", "what is your refund policy?")
    summary = store.get("thread:t1")["summary"]
    assert len(json.dumps(summary)) < 300


def test_conversation_survives_restart(tmp_path):
    path = tmp_path / "store.json"
    SupportAgent(FileStore(path), log_path=None).chat_sync("t1", "where is ORD-10001?")
    result = SupportAgent(FileStore(path), log_path=None).chat_sync("t1", "refund it please")
    assert "issue_refund" in result["tools_used"]


def test_llm_brain_uses_tools_and_counts_tokens():
    llm = fake_llm({"action": "tool", "tool": "get_order", "args": {"order_id": "ORD-10001"}},
                   {"action": "reply", "reply": "Your order was delivered on 2018-08-07."})
    agent, _ = make_agent(llm=llm)
    result = agent.chat_sync("t1", "where is ORD-10001?")
    assert result["brain"] == "llm"
    assert result["tools_used"] == ["get_order"]
    assert result["totals"]["tokens"] == 240


def test_bad_llm_output_falls_back_to_rules():
    agent, _ = make_agent(llm=fake_llm("this is not json"))
    result = agent.chat_sync("t1", "where is ORD-10001?")
    assert result["brain"] == "rules"
    assert result["tools_used"] == ["get_order"]


def test_llm_cannot_break_refund_limit():
    llm = fake_llm({"action": "tool", "tool": "issue_refund",
                    "args": {"order_id": "ORD-10006", "amount": 500}})
    agent, store = make_agent(llm=llm)
    result = agent.chat_sync("t1", "refund ORD-10006")
    assert result["escalated"] is True
    assert store.get("shop")["refunds"] == {}


def test_llm_cannot_touch_orders_the_customer_never_gave():
    llm = fake_llm({"action": "tool", "tool": "issue_refund",
                    "args": {"order_id": "ORD-10001", "amount": 10}})
    agent, store = make_agent(llm=llm)
    result = agent.chat_sync("t1", "refund ORD-10002")
    assert result["escalated"] is True
    assert store.get("shop")["refunds"] == {}


def test_max_step_limit_stops_tool_loops():
    llm = fake_llm({"action": "tool", "tool": "get_order", "args": {"order_id": "ORD-10001"}})
    agent, _ = make_agent(llm=llm, max_steps=3)
    result = agent.chat_sync("t1", "where is ORD-10001?")
    assert result["escalated"] is True
    assert result["tools_used"].count("get_order") == 3


def test_llm_call_budget_switches_to_rules():
    llm = fake_llm({"action": "reply", "reply": "Hi!"})
    agent, _ = make_agent(llm=llm, max_llm_calls_per_thread=1)
    assert agent.chat_sync("t1", "hello")["brain"] == "llm"
    assert agent.chat_sync("t1", "hello again")["brain"] == "rules"


def test_tool_is_retried_after_a_failure(monkeypatch):
    real_call = MCPClient.call
    failures = {"left": 1}

    def flaky(self, name, args):
        if failures["left"]:
            failures["left"] -= 1
            raise ConnectionError("temporary problem")
        return real_call(self, name, args)

    monkeypatch.setattr(MCPClient, "call", flaky)
    agent, _ = make_agent()
    result = agent.chat_sync("t1", "where is ORD-10001?")
    assert result["tools_used"] == ["get_order"]
    assert result["escalated"] is False


def test_tool_that_keeps_failing_escalates(monkeypatch):
    def broken(self, name, args):
        if name == "escalate_to_human":
            return {"ok": True, "escalation_id": "ESC-TEST"}
        raise ConnectionError("down")

    monkeypatch.setattr(MCPClient, "call", broken)
    agent, _ = make_agent()
    assert agent.chat_sync("t1", "where is ORD-10001?")["escalated"] is True


def test_slow_tool_counts_as_timeout():
    agent, _ = make_agent(tool_timeout_seconds=-1)
    result = agent.chat_sync("t1", "where is ORD-10001?")
    assert result["escalated"] is True


def test_turn_time_limit():
    agent, _ = make_agent(turn_timeout_seconds=-1)
    assert agent.chat_sync("t1", "where is ORD-10001?")["escalated"] is True


def test_long_messages_are_cut():
    agent, store = make_agent(max_message_chars=50)
    agent.chat_sync("t1", "a" * 5000)
    assert len(store.get("thread:t1")["messages"][0]["text"]) == 50


def test_structured_output_validation():
    assert parse_decision('{"action": "reply", "reply": "hi"}').reply == "hi"
    with pytest.raises(ValueError):
        Decision("delete_everything")
    with pytest.raises(ValueError):
        Decision("tool", tool="drop_tables")
    with pytest.raises(ValueError):
        Decision("reply", reply="   ")
    with pytest.raises(ValueError):
        parse_decision("no json here")
    with pytest.raises(ValueError):
        TurnResult("t", "", "llm", "x", False, [], False, [], {})


def test_trace_has_latency_tokens_and_cost():
    agent, _ = make_agent()
    result = agent.chat_sync("t1", "where is ORD-10001?")
    steps = [step["step"] for step in result["trace"]]
    assert steps[:2] == ["guard", "understand"] and steps[-2:] == ["respond", "compact"]
    assert all({"latency_ms", "input_tokens", "output_tokens", "cost_usd"} <= set(step)
               for step in result["trace"])


class FakeGroq(BaseHTTPRequestHandler):
    seen = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeGroq.seen = {"path": self.path, "auth": self.headers["Authorization"], "body": body}
        answer = {"choices": [{"message": {"content": '{"action": "reply", "reply": "Hi from LLM"}'}}],
                  "usage": {"prompt_tokens": 50, "completion_tokens": 10}}
        data = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def test_openai_compatible_adapter_talks_http():
    server = HTTPServer(("127.0.0.1", 0), FakeGroq)
    threading.Thread(target=server.handle_request, daemon=True).start()
    settings = {"base_url": f"http://127.0.0.1:{server.server_port}/v1",
                "api_key": "test-key", "model": "test-model"}
    agent, _ = make_agent(llm=make_openai_llm(settings, load_config()))
    result = agent.chat_sync("t1", "hello")
    server.server_close()
    assert result["reply"] == "Hi from LLM"
    assert result["totals"]["tokens"] == 60
    assert FakeGroq.seen["path"] == "/v1/chat/completions"
    assert FakeGroq.seen["auth"] == "Bearer test-key"
    assert FakeGroq.seen["body"]["model"] == "test-model"
    assert FakeGroq.seen["body"]["response_format"] == {"type": "json_object"}
