# Design

## State

Each conversation is stored under its `thread_id`:

| Part | What it holds | Compacted? |
|---|---|---|
| `messages` | recent user and agent messages (PII masked) | yes, only the last 6 are kept |
| `summary` | counts of topics and tools from older messages | small and fixed size |
| `facts` | order IDs, last order, refunds, cancellations, tickets, complaints, escalated | **never** |
| `llm_calls` | LLM calls used in this thread | no |

Shop data (refunds, cancellations, tickets, escalations) is stored once under `shop`, shared by all threads.

## Flow

```
guard → understand → decide ─┬─ reply ────────────→ respond → compact → save
                             ├─ tool → act → decide (loop, max 6 steps)
                             └─ escalate ─────────→ respond
```

| Node | Job |
|---|---|
| guard | clean text, cut to 1000 chars, mask PII, refuse prompt injection, drop injected documents |
| understand | intent classifier, find order IDs and amounts, update facts, hard escalation rules |
| decide | LLM returns a JSON decision. Validated, retried once, else the rules brain decides |
| act | call the tool through MCP with retries and a timeout check |
| escalate | call `escalate_to_human`, tell the customer |
| respond | cap the reply length, save the message |
| compact | if history > 400 tokens, move old messages into the summary |

## Why each choice

| Choice | Why |
|---|---|
| Own small state graph (a dict of nodes + a loop) | Easy to read and explain. No framework needed for 7 nodes |
| Facts ledger separate from messages | Summaries lose details. Order IDs and refunds must survive any number of turns. The eval shows it: 80% without, 100% with |
| Rules enforced in `shop.py`, not in the prompt | The LLM can suggest anything. The code decides. A refund over the limit is blocked even if the LLM asks for it |
| Tools only touch orders the customer gave | Stops the LLM (or an injection) from acting on other orders |
| MCP server written by hand (JSON-RPC) | No dependencies, runs locally and on Workers. Checked with the official MCP SDK client over stdio and HTTP |
| Rules brain as fallback | Agent works with no key, when the free tier is rate limited, and in CI. Tests stay deterministic |
| Naive Bayes classifier | Trained on Bitext in about a second, no dependencies, 98.5% on the Bitext test split, easy to explain |
| Python standard library only | Runs on any machine first try. pytest and ruff only for development |
| JSON files locally, KV on Cloudflare | Simplest storage that survives restarts. Free |

## Model choices

| Brain | Where | Cost per 1M tokens (in / out) | Speed | Why |
|---|---|---|---|---|
| Rules + Naive Bayes | everywhere | $0 | about 1 ms per turn (measured) | fallback, CI, no key |
| `openai/gpt-oss-120b` on Groq | local, Docker | free tier; paid $0.15 / $0.60 | about 500 tokens/s | strongest model on the Groq free tier for this account |
| `@cf/meta/llama-3.1-8b-instruct-fp8-fast` on Workers AI | Cloudflare | free daily allowance; paid $0.045 / $0.384 | runs next to the Worker | no key needed, cheap |

Estimated cost per turn with gpt-oss-120b on paid Groq: about 1,000 input and 300 output tokens
per call and 1 to 2 calls per turn, so about $0.0003 to $0.0007 per turn, or under $0.02 for a
30-turn chat. On the free tier it is $0. Expected LLM latency is about 1 to 2 seconds per call.
The trace in the UI shows the real numbers for every step.

Ways usage is kept low: the LLM is called at most twice per turn, injections are blocked before
the LLM, compaction keeps prompts short, and `max_llm_calls_per_thread` caps each thread.

## Guardrails

| Guardrail | Setting in `config.json` |
|---|---|
| Max steps per turn | `max_steps: 6` |
| Turn time limit | `turn_timeout_seconds: 45` |
| Tool timeout and retries | `tool_timeout_seconds: 2`, `max_retries: 2` |
| LLM timeout, retries, budget | `llm_timeout_seconds: 20`, `llm_attempts: 2`, `max_llm_calls_per_thread: 80` |
| Structured output | `Decision` and `TurnResult` dataclasses validate themselves (`schema.py`) |
| Input size | `max_message_chars: 1000`, request body max 20 KB |
