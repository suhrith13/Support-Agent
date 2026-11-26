import sys
from pathlib import Path

from support_agent import load_config
from support_agent.agent import SupportAgent
from support_agent.env import load_env
from support_agent.llm import make_openai_llm, settings_from_env
from support_agent.store import FileStore

ROOT = Path(__file__).resolve().parent.parent


def main():
    load_env(ROOT / ".env")
    config = load_config()
    settings = settings_from_env()
    llm = make_openai_llm(settings, config) if settings else None
    agent = SupportAgent(FileStore(ROOT / ".data" / "store.json"), config, llm, ROOT / "logs" / "trace.jsonl")
    thread_id = sys.argv[1] if len(sys.argv) > 1 else "cli"

    print(f"Support agent | thread: {thread_id} | brain: {settings['model'] if settings else 'rules only'}")
    print("Try: where is my order ORD-10009?   (type 'quit' to stop)\n")
    while True:
        try:
            message = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message.lower() in ["quit", "exit"]:
            break
        if not message:
            continue
        result = agent.chat_sync(thread_id, message)
        print(f"agent> {result['reply']}")
        totals = result["totals"]
        print(f"       [{result['brain']} | intent: {result['intent']} | "
              f"tools: {', '.join(result['tools_used']) or 'none'} | {totals['latency_ms']} ms | "
              f"{totals['tokens']} tokens{' | ESCALATED' if result['escalated'] else ''}]\n")


if __name__ == "__main__":
    main()
