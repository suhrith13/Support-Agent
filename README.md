# Long-running Support Agent

A customer support agent for an online store. Customers chat over 30+ turns about orders,
refunds and complaints. The agent answers, calls tools through an MCP server, and hands off
to a human when needed. Long chats are compacted without losing order IDs or refunds already
issued. Business rules (refund window, refund limit) live in a config file and are enforced in code.

**Live demo:** https://support-agent-6lqp.onrender.com/
**Eval report:** [evals/report.md](evals/report.md)

## Architecture

![Architecture](docs/flowchart.png)

Every message goes through the same state graph:
**guard → understand → decide → act (loop) → respond → compact**. Details in [DESIGN.md](DESIGN.md).

## Run it (one command)

Needs Python 3.10+. No packages and no API key needed.

```bash
python src/serve.py
```

Open http://127.0.0.1:8000. Without a key the agent uses its built-in rules brain.

To use an LLM, copy `.env.example` to `.env` and add a free Groq key
(https://console.groq.com/keys). Restart the server. The badge at the top shows which brain is active.

Other ways to run:

```bash
python src/chat.py                                   # chat in the terminal
docker build -t support-agent . && docker run -p 8000:8000 --env-file .env support-agent
```

## Tests and evals

```bash
pip install -r requirements-dev.txt
ruff check .                     # lint
pytest -q                        # 55 tests
python evals/run_evals.py        # 20 conversations, writes evals/report.md
python evals/run_evals.py --llm  # same evals with the LLM from .env
```

| Version | Eval pass rate |
|---|---|
| Before: facts read only from messages left after compaction | 80% |
| After: facts ledger that compaction never touches | **100%** |

CI (`.github/workflows/ci.yml`) runs lint, tests and evals on every push, and fails if the
eval score is below `eval_pass_threshold` (85%). It also builds and smoke-tests the Docker image.

## Deploy (Cloudflare Workers, free)

`cloudflare/index.js` is the whole agent in one file, with the same UI.

1. Cloudflare dashboard → Workers & Pages → Create → Worker → Deploy.
2. Edit code → paste `cloudflare/index.js` → Deploy.
3. Settings → Bindings → add **KV namespace** named `THREADS` and **Workers AI** named `AI` → Deploy.
4. Open the `*.workers.dev` URL. `/health` shows the brain and memory in use.

After changing config or data, rebuild the file with `python scripts/build_worker_js.py`.

## Rollback

| Where | How |
|---|---|
| Cloudflare | Worker → Deployments → pick the previous version → Rollback |
| Code | `git revert <commit>` and push. CI runs again before anything is redeployed |
| Docker | Run the previous image tag: `docker run -p 8000:8000 support-agent:<old-tag>` |
| Business rules | Change `src/support_agent/config.json` back. No code change needed |

## Known limits

- No customer login: anyone who types an order ID can act on it. A real system would check the order belongs to the customer.
- Prompt injection checks are regex based. The real protection is in code: refund limits and only touching orders the customer gave.
- The rules brain only understands phrasing close to Bitext and the hand-written examples.
- Timeouts are checked after each tool call returns, not by stopping it.
- Escalation saves a record but does not notify a person.
- The store is one JSON file locally and KV on Cloudflare, so two requests at the same moment can race.
- Data: 200 Olist orders with a fixed "today" (2018-08-15), amounts in BRL.

## What I'd do next

1. Customer login and an order ownership check in every tool.
2. A database with transactions (D1 or Postgres) so refunds cannot race.
3. A real handoff: send escalations to a ticket queue or Slack and pause the bot.
4. LLM-written summaries for compaction, alongside the facts ledger.
5. More eval cases written by someone else, plus a held-out set of real customer messages.

## Project layout

```
src/support_agent/   agent code (agent.py is the state graph)
src/serve.py         web UI + /chat + /mcp     src/chat.py   terminal chat
src/mcp_stdio.py     MCP server over stdio      cloudflare/   Worker (index.js)
data/                cleaned datasets           evals/        cases, runner, report
tests/               pytest                     scripts/      data and build scripts
```

Data: Bitext customer support (CDLA-Sharing 1.0) and Olist e-commerce orders (MIT). See [data/README.md](data/README.md).
