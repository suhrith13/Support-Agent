import json
from dataclasses import dataclass, field

from support_agent.mcp_server import TOOL_NAMES

ACTIONS = ["reply", "tool", "escalate"]
BRAINS = ["llm", "rules", "guard"]


@dataclass
class Decision:
    action: str
    reply: str = ""
    tool: str = ""
    args: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.action not in ACTIONS:
            raise ValueError(f"action must be one of {ACTIONS}")
        if not isinstance(self.reply, str) or not isinstance(self.args, dict):
            raise ValueError("reply must be text and args must be an object")
        if self.action == "tool" and self.tool not in TOOL_NAMES:
            raise ValueError(f"unknown tool: {self.tool}")
        if self.action == "reply" and not self.reply.strip():
            raise ValueError("reply action needs reply text")


def parse_decision(text):
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found")
    data = json.loads(text[start:end + 1])
    return Decision(
        action=str(data.get("action", "")),
        reply=str(data.get("reply") or ""),
        tool=str(data.get("tool") or ""),
        args=data.get("args") or {},
    )


@dataclass
class TurnResult:
    thread_id: str
    reply: str
    brain: str
    intent: str
    escalated: bool
    tools_used: list
    compacted: bool
    trace: list
    totals: dict

    def __post_init__(self):
        if not self.reply.strip():
            raise ValueError("reply must not be empty")
        if self.brain not in BRAINS:
            raise ValueError(f"brain must be one of {BRAINS}")
