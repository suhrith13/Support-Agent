import json

from support_agent import load_config
from support_agent.agent import SupportAgent
from support_agent.store import MemoryStore


def make_agent(llm=None, **config_overrides):
    store = MemoryStore()
    agent = SupportAgent(store, config=load_config(**config_overrides), llm=llm, log_path=None)
    return agent, store


def fake_llm(*answers):
    answers = list(answers)

    async def call(messages):
        call.prompts.append(messages)
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return text, {"input": 100, "output": 20}

    call.prompts = []
    call.label = "fake"
    return call
