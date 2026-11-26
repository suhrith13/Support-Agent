import json
import sys
from pathlib import Path

from support_agent import load_config
from support_agent.mcp_server import MCPServer
from support_agent.shop import Shop
from support_agent.store import FileStore

ROOT = Path(__file__).resolve().parent.parent


def main():
    server = MCPServer(Shop(FileStore(ROOT / ".data" / "store.json"), load_config()))
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = server.handle(json.loads(line))
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
