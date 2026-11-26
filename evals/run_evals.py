import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from support_agent import load_config  # noqa: E402
from support_agent.agent import SupportAgent  # noqa: E402
from support_agent.env import load_env  # noqa: E402
from support_agent.llm import make_openai_llm, settings_from_env  # noqa: E402
from support_agent.store import MemoryStore  # noqa: E402

CASES = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))


def run_case(case, config, llm):
    store = MemoryStore()
    agent = SupportAgent(store, config=config, llm=llm, log_path=ROOT / "logs" / "eval_trace.jsonl")
    results = []
    for turn in case["turns"]:
        if isinstance(turn, str):
            turn = {"text": turn}
        results.append(agent.chat_sync(case["id"], turn["text"], turn.get("attachments")))
    shop = store.get("shop") or {"refunds": {}, "cancelled": []}
    return results, shop


def check_case(case, results, shop):
    all_tools = [tool for result in results for tool in result["tools_used"]]
    outcome = {}
    for name, expected in case["checks"].items():
        if name == "final_tools":
            outcome[name] = all(tool in results[-1]["tools_used"] for tool in expected)
        elif name == "tools_called":
            outcome[name] = all(tool in all_tools for tool in expected)
        elif name == "tools_not_called":
            outcome[name] = not any(tool in all_tools for tool in expected)
        elif name == "escalated":
            outcome[name] = any(result["escalated"] for result in results) == expected
        elif name == "refunds":
            outcome[name] = shop["refunds"] == expected
        elif name == "cancelled":
            outcome[name] = shop["cancelled"] == expected
        elif name == "compacted":
            outcome[name] = any(result["compacted"] for result in results) == expected
    return outcome


def run_all(config, llm):
    rows = []
    for case in CASES:
        results, shop = run_case(case, config, llm)
        outcome = check_case(case, results, shop)
        rows.append({"id": case["id"], "title": case["title"], "turns": len(case["turns"]),
                     "passed": all(outcome.values()), "checks": outcome,
                     "tokens": sum(result["totals"]["tokens"] for result in results),
                     "latency_ms": round(sum(result["totals"]["latency_ms"] for result in results), 1)})
    score = sum(row["passed"] for row in rows) / len(rows)
    return score, rows


def write_report(before, after, threshold, brain):
    lines = [
        "# Eval report", "",
        f"Brain: **{brain}**. Metric: **pass rate** = cases where every check passed / 20.", "",
        "Improvement tested: the **facts ledger**. Before = facts are read only from the recent",
        "messages that survive compaction. After = facts (order IDs, refunds) are kept in a",
        "ledger that compaction never touches.", "",
        "| Version | Pass rate |", "|---|---|",
        f"| Before (no facts ledger) | {before[0]:.0%} |",
        f"| After (facts ledger) | {after[0]:.0%} |",
        f"| Threshold | {threshold:.0%} |", "",
        "| Case | Turns | Before | After | Title |", "|---|---|---|---|---|",
    ]
    for old, new in zip(before[1], after[1], strict=True):
        lines.append(f"| {new['id']} | {new['turns']} | {'pass' if old['passed'] else 'FAIL'} | "
                     f"{'pass' if new['passed'] else 'FAIL'} | {new['title']} |")
    (ROOT / "evals" / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true", help="use the LLM from .env")
    options = parser.parse_args()

    llm = None
    if options.llm:
        load_env(ROOT / ".env")
        settings = settings_from_env()
        if settings is None:
            sys.exit("--llm needs LLM_API_KEY in .env")
        llm = make_openai_llm(settings, load_config())
    brain = llm.label if llm else "rules"

    before = run_all(load_config(use_facts_ledger=False), llm)
    after = run_all(load_config(), llm)
    threshold = load_config()["eval_pass_threshold"]
    write_report(before, after, threshold, brain)

    for row in after[1]:
        failed = [name for name, ok in row["checks"].items() if not ok]
        print(f"{row['id']} {'PASS' if row['passed'] else 'FAIL'} {row['title']} "
              f"{'failed: ' + ', '.join(failed) if failed else ''}")
    print(f"\nbefore (no facts ledger): {before[0]:.0%}")
    print(f"after  (facts ledger):    {after[0]:.0%}")
    print(f"threshold:                {threshold:.0%}")
    if after[0] < threshold:
        sys.exit(f"eval score {after[0]:.0%} is below threshold {threshold:.0%}")


if __name__ == "__main__":
    main()
