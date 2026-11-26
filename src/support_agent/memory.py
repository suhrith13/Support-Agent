from support_agent.extract import find_order_ids


def new_facts():
    return {"order_ids": [], "last_order_id": "", "refunds": {}, "cancelled": [],
            "tickets": [], "complaints": 0, "escalated": False, "pending_intent": "",
            "injection_attempts": 0}


def new_state():
    return {"messages": [], "summary": {"topics": {}, "tools": {}, "compacted_messages": 0},
            "facts": new_facts(), "turns": 0, "llm_calls": 0}


def remember_order(facts, order_id):
    if order_id not in facts["order_ids"]:
        facts["order_ids"].append(order_id)
    facts["last_order_id"] = order_id


def facts_from_messages(messages):
    facts = new_facts()
    for message in messages:
        for order_id in find_order_ids(message["text"]):
            remember_order(facts, order_id)
    return facts


def estimate_tokens(text):
    return len(text) // 4 + 1


def history_tokens(messages):
    return sum(estimate_tokens(message["text"]) for message in messages)


def add_count(counts, key):
    counts[key] = counts.get(key, 0) + 1


def compact(state, config):
    if history_tokens(state["messages"]) <= config["compact_after_tokens"]:
        return False
    keep = config["keep_recent_messages"]
    old = state["messages"][:-keep]
    state["messages"] = state["messages"][-keep:]
    for message in old:
        if message["role"] == "user":
            add_count(state["summary"]["topics"], message.get("intent", "unknown"))
        for tool in message.get("tools", []):
            add_count(state["summary"]["tools"], tool)
    state["summary"]["compacted_messages"] += len(old)
    return True


def summary_text(state):
    summary = state["summary"]
    if not summary["compacted_messages"]:
        return ""
    topics = ", ".join(f"{name} x{count}" for name, count in summary["topics"].items())
    tools = ", ".join(f"{name} x{count}" for name, count in summary["tools"].items())
    return (f"{summary['compacted_messages']} older messages were compacted. "
            f"Customer topics: {topics or 'none'}. Tools used: {tools or 'none'}.")
