import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from support_agent import load_config
from support_agent.agent import SupportAgent
from support_agent.api import UI_HTML, parse_chat_request
from support_agent.env import load_env
from support_agent.llm import make_openai_llm, settings_from_env
from support_agent.mcp_server import MCPServer
from support_agent.shop import Shop
from support_agent.store import FileStore

ROOT = Path(__file__).resolve().parent.parent
load_env(ROOT / ".env")
CONFIG = load_config()
SETTINGS = settings_from_env()
LLM = make_openai_llm(SETTINGS, CONFIG) if SETTINGS else None
BRAIN = f"LLM: {SETTINGS['model']}" if SETTINGS else "Rules only (no API key)"
STORE = FileStore(ROOT / ".data" / "store.json")
AGENT = SupportAgent(STORE, CONFIG, LLM, ROOT / "logs" / "trace.jsonl")


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, content_type="application/json"):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, data):
        self.send(status, json.dumps(data))

    def do_GET(self):
        if self.path == "/":
            self.send(200, UI_HTML, "text/html; charset=utf-8")
        elif self.path == "/health":
            self.send_json(200, {"status": "ok", "brain": BRAIN})
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > 20000:
            self.send_json(413, {"error": "request too large"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/chat":
                thread_id, message, attachments = parse_chat_request(body)
                self.send_json(200, AGENT.chat_sync(thread_id, message, attachments))
            elif self.path == "/mcp":
                response = MCPServer(Shop(STORE, CONFIG)).handle(body)
                if response is None:
                    self.send(202, "")
                else:
                    self.send_json(200, response)
            else:
                self.send_json(404, {"error": "not found"})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})

    def log_message(self, *args):
        pass


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Support agent running on http://{host}:{port}  (brain: {BRAIN})")
    HTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
