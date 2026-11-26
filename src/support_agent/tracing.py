import json
import time
from pathlib import Path

from support_agent.security import mask_pii


class Tracer:
    def __init__(self, thread_id, config, log_path=None):
        self.thread_id = thread_id
        self.config = config
        self.log_path = log_path
        self.steps = []

    def step(self, name, started, input_tokens=0, output_tokens=0):
        cost = (input_tokens * self.config["cost_per_1k_input_tokens"]
                + output_tokens * self.config["cost_per_1k_output_tokens"]) / 1000
        self.steps.append({
            "step": name,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost, 6),
        })

    def totals(self):
        return {
            "steps": len(self.steps),
            "latency_ms": round(sum(step["latency_ms"] for step in self.steps), 2),
            "tokens": sum(step["input_tokens"] + step["output_tokens"] for step in self.steps),
            "cost_usd": round(sum(step["cost_usd"] for step in self.steps), 6),
        }

    def write(self, message, reply):
        record = {"thread_id": self.thread_id, "message": mask_pii(message),
                  "reply": mask_pii(reply), "steps": self.steps, "totals": self.totals()}
        line = json.dumps(record)
        if self.log_path is None:
            print(line)
            return
        path = Path(self.log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
