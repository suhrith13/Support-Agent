import json
from datetime import date

from support_agent import PACKAGE_DIR

ORDERS = {
    order["order_id"]: order
    for order in json.loads((PACKAGE_DIR / "data" / "orders.json").read_text(encoding="utf-8"))
}

PUBLIC_FIELDS = [
    "order_id", "status", "item", "amount", "currency", "order_date",
    "estimated_delivery_date", "delivered_date", "late_delivery", "refunded_amount",
]


def fail(error, **details):
    return {"ok": False, "error": error, **details}


class Shop:
    def __init__(self, store, config):
        self.store = store
        self.config = config
        empty = {"refunds": {}, "cancelled": [], "tickets": [], "escalations": []}
        self.state = store.get("shop") or empty

    def save(self):
        self.store.set("shop", self.state)

    def find(self, order_id):
        order = ORDERS.get(order_id.strip().upper())
        if order is None:
            return None
        order = dict(order)
        extra = self.state["refunds"].get(order["order_id"], 0.0)
        order["refunded_amount"] = round(order["refunded_amount"] + extra, 2)
        if order["order_id"] in self.state["cancelled"]:
            order["status"] = "cancelled"
        return order

    def get_order(self, order_id):
        order = self.find(order_id)
        if order is None:
            return fail("order_not_found", order_id=order_id)
        return {"ok": True, "order": {field: order[field] for field in PUBLIC_FIELDS}}

    def issue_refund(self, order_id, amount):
        order = self.find(order_id)
        if order is None:
            return fail("order_not_found", order_id=order_id)
        amount = round(float(amount), 2)
        if amount <= 0:
            return fail("invalid_amount", amount=amount)
        if order["status"] != "delivered":
            return fail("not_delivered", status=order["status"])

        today = date.fromisoformat(self.config["today"])
        days = (today - date.fromisoformat(order["delivered_date"])).days
        if days > self.config["refund_window_days"]:
            return fail("outside_refund_window", days_since_delivery=days,
                        window_days=self.config["refund_window_days"])

        remaining = round(order["amount"] - order["refunded_amount"], 2)
        if remaining <= 0:
            return fail("already_refunded", refunded_amount=order["refunded_amount"])
        if amount > remaining:
            return fail("more_than_remaining", remaining=remaining)

        already_by_agent = self.state["refunds"].get(order["order_id"], 0.0)
        if already_by_agent + amount > self.config["max_auto_refund"]:
            return fail("over_auto_refund_limit", limit=self.config["max_auto_refund"],
                        requested=amount, escalate=True)

        self.state["refunds"][order["order_id"]] = round(already_by_agent + amount, 2)
        self.save()
        refund_id = f"RF-{order['order_id'][4:]}-{len(self.state['refunds'])}"
        return {"ok": True, "refund_id": refund_id, "order_id": order["order_id"],
                "amount": amount, "currency": order["currency"],
                "remaining": round(remaining - amount, 2)}

    def cancel_order(self, order_id):
        order = self.find(order_id)
        if order is None:
            return fail("order_not_found", order_id=order_id)
        if order["status"] == "cancelled":
            return fail("already_cancelled")
        if order["status"] != "processing":
            return fail("cannot_cancel_after_shipping", status=order["status"])
        self.state["cancelled"].append(order["order_id"])
        self.save()
        return {"ok": True, "order_id": order["order_id"], "status": "cancelled"}

    def create_ticket(self, summary, order_id=""):
        ticket_id = f"TCK-{len(self.state['tickets']) + 1:04d}"
        self.state["tickets"].append({"ticket_id": ticket_id, "order_id": order_id,
                                      "summary": summary[:300]})
        self.save()
        return {"ok": True, "ticket_id": ticket_id}

    def escalate_to_human(self, reason, summary=""):
        escalation_id = f"ESC-{len(self.state['escalations']) + 1:04d}"
        self.state["escalations"].append({"escalation_id": escalation_id,
                                          "reason": reason[:200], "summary": summary[:500]})
        self.save()
        return {"ok": True, "escalation_id": escalation_id}
