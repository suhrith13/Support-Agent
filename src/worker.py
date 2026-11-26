import json
from urllib.parse import urlparse

from js import Object
from pyodide.ffi import to_js
from workers import Response, WorkerEntrypoint

from support_agent import load_config
from support_agent.agent import SupportAgent
from support_agent.api import UI_HTML, parse_chat_request
from support_agent.mcp_server import MCPServer
from support_agent.shop import Shop
from support_agent.store import MemoryStore

CONFIG = load_config()


def json_response(data, status=200):
    return Response(json.dumps(data), status=status, headers={"content-type": "application/json"})


class Default(WorkerEntrypoint):
    async def load_store(self, keys):
        data = {}
        for key in keys:
            value = await self.env.THREADS.get(key)
            if value:
                data[key] = json.loads(value)
        return MemoryStore(data), json.dumps(data, sort_keys=True)

    async def save_store(self, store, before):
        old = json.loads(before)
        for key, value in store.data.items():
            if old.get(key) != value:
                await self.env.THREADS.put(key, json.dumps(value))

    def workers_ai(self):
        model = self.env.WORKERS_AI_MODEL

        async def call(messages):
            payload = {"messages": messages, "max_tokens": CONFIG["llm_max_tokens"],
                       "temperature": CONFIG["llm_temperature"]}
            result = await self.env.AI.run(model, to_js(payload, dict_converter=Object.fromEntries))
            data = result.to_py()
            text = data.get("response")
            if not isinstance(text, str):
                text = json.dumps(text)
            usage = data.get("usage") or {}
            return text, {"input": usage.get("prompt_tokens", 0), "output": usage.get("completion_tokens", 0)}

        call.label = f"Workers AI: {model}"
        return call

    async def fetch(self, request):
        path = urlparse(request.url).path
        if request.method == "GET" and path == "/":
            return Response(UI_HTML, headers={"content-type": "text/html; charset=utf-8"})
        if request.method == "GET" and path == "/health":
            return json_response({"status": "ok", "brain": f"Workers AI: {self.env.WORKERS_AI_MODEL}"})
        if request.method != "POST" or path not in ["/chat", "/mcp"]:
            return json_response({"error": "not found"}, 404)

        try:
            body = json.loads(await request.text())
            if path == "/chat":
                thread_id, message, attachments = parse_chat_request(body)
                store, before = await self.load_store(["shop", f"thread:{thread_id}"])
                agent = SupportAgent(store, CONFIG, self.workers_ai(), log_path=None)
                result = await agent.chat(thread_id, message, attachments)
                await self.save_store(store, before)
                return json_response(result)
            store, before = await self.load_store(["shop"])
            response = MCPServer(Shop(store, CONFIG)).handle(body)
            await self.save_store(store, before)
            if response is None:
                return Response("", status=202)
            return json_response(response)
        except ValueError as error:
            return json_response({"error": str(error)}, 400)
