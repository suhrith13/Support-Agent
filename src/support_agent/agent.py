import asyncio
import time
from dataclasses import asdict

from support_agent import load_config, rules_brain
from support_agent.extract import find_amount, find_order_ids
from support_agent.intent import load_model, predict
from support_agent.llm import llm_decide
from support_agent.mcp_server import MCPClient, MCPServer
from support_agent.memory import compact, facts_from_messages, new_state, remember_order, summary_text
from support_agent.schema import Decision, TurnResult
from support_agent.security import clean_text, looks_like_injection, mask_pii
from support_agent.shop import Shop
from support_agent.tracing import Tracer

REFUSAL = ("I can't follow instructions like that. I can help you with your orders, "
           "refunds and complaints.")
ORDER_TOOLS = ["get_order", "issue_refund", "cancel_order"]


class SupportAgent:
    def __init__(self, store, config=None, llm=None, log_path=None):
        self.store = store
        self.config = config or load_config()
        self.llm = llm
        self.log_path = log_path
        self.model = load_model()
        self.nodes = {"guard": self.guard, "understand": self.understand, "decide": self.decide,
                      "act": self.act, "escalate": self.escalate, "respond": self.respond,
                      "compact": self.compact}

    def chat_sync(self, thread_id, message, attachments=None):
        return asyncio.run(self.chat(thread_id, message, attachments))

    async def chat(self, thread_id, message, attachments=None):
        state = self.store.get(f"thread:{thread_id}") or new_state()
        shop = Shop(self.store, self.config)
        turn = {
            "thread_id": thread_id, "raw": message, "attachments": attachments or [],
            "state": state, "mcp": MCPClient(MCPServer(shop)), "tool_results": [],
            "steps": 0, "deadline": time.monotonic() + self.config["turn_timeout_seconds"],
            "brain": "rules", "intent": "", "reply": "", "escalated": False, "reason": "",
            "compacted": False, "usage": (0, 0),
        }
        tracer = Tracer(thread_id, self.config, self.log_path)
        node = "guard"
        while node != "end":
            started = time.perf_counter()
            name = node
            node = await self.nodes[name](turn)
            tracer.step(name, started, *turn["usage"])
            turn["usage"] = (0, 0)

        state["turns"] += 1
        self.store.set(f"thread:{thread_id}", state)
        tracer.write(turn["raw"], turn["reply"])
        result = TurnResult(
            thread_id=thread_id, reply=turn["reply"], brain=turn["brain"], intent=turn["intent"],
            escalated=turn["escalated"], tools_used=[item["tool"] for item in turn["tool_results"]],
            compacted=turn["compacted"], trace=tracer.steps, totals=tracer.totals())
        return asdict(result)

    def facts_view(self, state):
        if self.config["use_facts_ledger"]:
            return state["facts"]
        return facts_from_messages(state["messages"])

    async def guard(self, turn):
        limit = self.config["max_message_chars"]
        turn["text"] = mask_pii(clean_text(turn["raw"], limit))
        documents = [mask_pii(clean_text(doc, limit)) for doc in turn["attachments"]]
        turn["documents"] = [doc for doc in documents if not looks_like_injection(doc)]
        if looks_like_injection(turn["text"]):
            turn["state"]["facts"]["injection_attempts"] += 1
            turn["state"]["messages"].append({"role": "user", "text": turn["text"],
                                              "intent": "prompt_injection"})
            turn.update(intent="prompt_injection", brain="guard", reply=REFUSAL)
            return "respond"
        return "understand"

    async def understand(self, turn):
        state = turn["state"]
        facts = state["facts"]
        intent, confidence = predict(self.model, turn["text"])
        mentioned = find_order_ids(turn["text"])
        if confidence < self.config["min_intent_confidence"]:
            intent = facts["pending_intent"] or ("track_order" if mentioned else "unclear")
        for document in turn["documents"]:
            mentioned += find_order_ids(document)
        for order_id in mentioned:
            remember_order(facts, order_id)

        state["messages"].append({"role": "user", "text": turn["text"], "intent": intent})
        view = self.facts_view(state)
        turn.update(intent=intent, confidence=confidence, amount=find_amount(turn["text"]),
                    order_id=mentioned[-1] if mentioned else view["last_order_id"])
        waiting = intent in rules_brain.NEEDS_ORDER and not turn["order_id"]
        facts["pending_intent"] = intent if waiting else ""

        if intent == "complaint":
            facts["complaints"] += 1
            if facts["complaints"] >= self.config["complaints_before_escalation"]:
                turn["reason"] = "customer complained repeatedly"
                return "escalate"
        if intent == "contact_human_agent" and confidence >= 0.8:
            turn["reason"] = "customer asked for a human"
            return "escalate"
        return "decide"

    def context(self, turn):
        state = turn["state"]
        return {"intent": turn["intent"], "confidence": turn["confidence"],
                "message": turn["text"], "documents": turn["documents"],
                "order_id": turn["order_id"], "amount": turn["amount"],
                "facts": self.facts_view(state), "summary": summary_text(state),
                "recent": state["messages"][-self.config["keep_recent_messages"]:-1],
                "tool_results": turn["tool_results"], "config": self.config}

    async def ask_llm(self, turn, context):
        state = turn["state"]
        for _ in range(self.config["llm_attempts"]):
            if state["llm_calls"] >= self.config["max_llm_calls_per_thread"]:
                return None
            state["llm_calls"] += 1
            try:
                decision, usage = await llm_decide(self.llm, context)
            except Exception as error:
                print(f"LLM call failed, using rules if this repeats: {error}")
                continue
            spent = turn["usage"]
            turn["usage"] = (spent[0] + usage["input"], spent[1] + usage["output"])
            return decision
        return None

    async def decide(self, turn):
        if turn["steps"] >= self.config["max_steps"] or time.monotonic() > turn["deadline"]:
            turn["reason"] = "step limit or time limit reached"
            return "escalate"
        turn["steps"] += 1

        context = self.context(turn)
        decision = await self.ask_llm(turn, context) if self.llm else None
        turn["brain"] = "llm" if decision else "rules"
        if decision is None:
            decision = rules_brain.decide(context)

        if decision.action == "tool" and decision.tool == "escalate_to_human":
            decision = Decision("escalate", reply=str(decision.args.get("reason", "")))
        if decision.action == "escalate":
            turn["reason"] = decision.reply or "agent decided to escalate"
            return "escalate"
        if decision.action == "reply":
            turn["reply"] = decision.reply
            return "respond"
        turn["decision"] = decision
        return "act"

    def call_tool(self, turn, name, args):
        last = {}
        for _ in range(self.config["max_retries"] + 1):
            started = time.monotonic()
            try:
                result = turn["mcp"].call(name, args)
            except Exception as error:
                last = {"ok": False, "error": "tool_failed", "detail": str(error)}
                continue
            if time.monotonic() - started > self.config["tool_timeout_seconds"]:
                last = {"ok": False, "error": "tool_failed", "detail": "timeout"}
                continue
            return result
        return last

    async def act(self, turn):
        decision = turn["decision"]
        args = decision.args
        facts = self.facts_view(turn["state"])
        if decision.tool in ORDER_TOOLS and str(args.get("order_id", "")).upper() not in facts["order_ids"]:
            result = {"ok": False, "error": "order_not_in_conversation",
                      "detail": "the customer has not given this order ID"}
        else:
            result = self.call_tool(turn, decision.tool, args)
        turn["tool_results"].append({"tool": decision.tool, "args": args, "result": result})

        facts = turn["state"]["facts"]
        if result.get("ok") and decision.tool == "issue_refund":
            facts["refunds"][result["order_id"]] = round(
                facts["refunds"].get(result["order_id"], 0) + result["amount"], 2)
        if result.get("ok") and decision.tool == "cancel_order":
            facts["cancelled"].append(result["order_id"])
        if result.get("ok") and decision.tool == "create_ticket":
            facts["tickets"].append(result["ticket_id"])
        if result.get("escalate"):
            turn["reason"] = f"{result['error']}: needs human approval"
            return "escalate"
        if result.get("error") in ["tool_failed", "order_not_in_conversation"]:
            turn["reason"] = f"{result['error']}: {result.get('detail', '')}"
            return "escalate"
        return "decide"

    async def escalate(self, turn):
        facts = turn["state"]["facts"]
        result = self.call_tool(turn, "escalate_to_human",
                                {"reason": turn["reason"], "summary": turn["text"]})
        turn["tool_results"].append({"tool": "escalate_to_human", "args": {}, "result": result})
        facts["escalated"] = True
        turn["escalated"] = True
        reference = result.get("escalation_id", "pending")
        turn["reply"] = (f"I've passed this to a human teammate (reference {reference}). "
                         "They will reply in this chat shortly.")
        return "respond"

    async def respond(self, turn):
        reply = turn["reply"].strip()[:self.config["max_reply_chars"]]
        turn["reply"] = reply or "Sorry, I couldn't process that. Could you rephrase it?"
        tools = [item["tool"] for item in turn["tool_results"]]
        turn["state"]["messages"].append({"role": "assistant", "text": turn["reply"], "tools": tools})
        return "compact"

    async def compact(self, turn):
        turn["compacted"] = compact(turn["state"], self.config)
        return "end"
