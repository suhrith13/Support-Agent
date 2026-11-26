import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "support_agent"


def read(path):
    return path.read_text(encoding="utf-8")


def main():
    orders = {order["order_id"]: order for order in json.loads(read(PACKAGE / "data" / "orders.json"))}
    code = read(ROOT / "cloudflare" / "template.js")
    code = code.replace("__CONFIG__", read(PACKAGE / "config.json").strip())
    code = code.replace("__ORDERS__", json.dumps(orders))
    code = code.replace("__MODEL__", read(PACKAGE / "data" / "intent_model.json"))
    code = code.replace("__UI__", json.dumps(read(PACKAGE / "ui.html")))
    out = ROOT / "cloudflare" / "index.js"
    out.write_text(code, encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
