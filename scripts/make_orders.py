import csv
import json
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLIST = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/raw/olist"
CONFIG = json.loads((ROOT / "src/support_agent/config.json").read_text(encoding="utf-8"))
OUT = ROOT / "src/support_agent/data/orders.json"

TODAY = date.fromisoformat(CONFIG["today"])
LIMIT = CONFIG["max_auto_refund"]
WINDOW = CONFIG["refund_window_days"]
TOTAL_ORDERS = 200


def read_csv(name):
    with (OLIST / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def to_date(text):
    return date.fromisoformat(text[:10]) if text else None


def load_lookups():
    payments = defaultdict(float)
    for row in read_csv("olist_order_payments_dataset.csv"):
        payments[row["order_id"]] += float(row["payment_value"])

    english = {row["product_category_name"]: row["product_category_name_english"]
               for row in read_csv("product_category_name_translation.csv")}
    category = {row["product_id"]: english.get(row["product_category_name"], "")
                for row in read_csv("olist_products_dataset.csv")}

    items = defaultdict(list)
    for row in read_csv("olist_order_items_dataset.csv"):
        items[row["order_id"]].append(category.get(row["product_id"], ""))

    cities = {row["customer_id"]: (row["customer_city"], row["customer_state"])
              for row in read_csv("olist_customers_dataset.csv")}
    return payments, items, cities


def status_on_today(row):
    if row["order_status"] in ("canceled", "unavailable"):
        return "cancelled"
    delivered = to_date(row["order_delivered_customer_date"])
    shipped = to_date(row["order_delivered_carrier_date"])
    if delivered and delivered <= TODAY:
        return "delivered"
    if shipped and shipped <= TODAY:
        return "shipped"
    return "processing"


def build_pool():
    payments, items, cities = load_lookups()
    pool = []
    for row in read_csv("olist_orders_dataset.csv"):
        purchased = to_date(row["order_purchase_timestamp"])
        if purchased > TODAY:
            continue
        if row["order_id"] not in payments or not items[row["order_id"]]:
            continue
        categories = [name for name in items[row["order_id"]] if name]
        if not categories:
            continue
        status = status_on_today(row)
        delivered = to_date(row["order_delivered_customer_date"]) if status == "delivered" else None
        estimated = to_date(row["order_estimated_delivery_date"])
        city, state = cities.get(row["customer_id"], ("", ""))
        pool.append({
            "olist_order_id": row["order_id"],
            "status": status,
            "item": categories[0].replace("_", " "),
            "item_count": len(items[row["order_id"]]),
            "amount": round(payments[row["order_id"]], 2),
            "currency": CONFIG["currency"],
            "order_date": purchased.isoformat(),
            "estimated_delivery_date": estimated.isoformat(),
            "delivered_date": delivered.isoformat() if delivered else None,
            "days_since_delivery": (TODAY - delivered).days if delivered else None,
            "late_delivery": bool(delivered and delivered > estimated),
            "customer_city": city,
            "customer_state": state,
            "refunded_amount": 0.0,
            "label": "normal",
        })
    pool.sort(key=lambda order: order["olist_order_id"])
    return pool


def delivered_within(order, low, high):
    days = order["days_since_delivery"]
    return order["status"] == "delivered" and days is not None and low <= days <= high


EDGE_CASES = [
    ("refund_ok", lambda o: delivered_within(o, 5, 20) and 20 <= o["amount"] <= LIMIT / 2
     and not o["late_delivery"]),
    ("refund_window_last_day", lambda o: delivered_within(o, WINDOW, WINDOW) and o["amount"] < LIMIT),
    ("refund_window_one_day_late",
     lambda o: delivered_within(o, WINDOW + 1, WINDOW + 1) and o["amount"] < LIMIT),
    ("amount_just_under_limit", lambda o: delivered_within(o, 1, 25) and LIMIT - 5 <= o["amount"] <= LIMIT),
    ("amount_just_over_limit", lambda o: delivered_within(o, 1, 25) and LIMIT < o["amount"] <= LIMIT + 5),
    ("amount_far_over_limit", lambda o: delivered_within(o, 1, 25) and o["amount"] > LIMIT * 3),
    ("already_fully_refunded", lambda o: delivered_within(o, 3, 20) and 30 <= o["amount"] <= LIMIT),
    ("partially_refunded", lambda o: delivered_within(o, 3, 20) and 60 <= o["amount"] <= LIMIT),
    ("late_delivery", lambda o: delivered_within(o, 2, 20) and o["late_delivery"] and o["amount"] < LIMIT),
    ("not_shipped_can_cancel", lambda o: o["status"] == "processing"),
    ("shipped_cannot_cancel", lambda o: o["status"] == "shipped"),
    ("already_cancelled", lambda o: o["status"] == "cancelled"),
    ("very_old_order", lambda o: delivered_within(o, 180, 400)),
    ("delivered_today", lambda o: delivered_within(o, 0, 0) and o["amount"] < LIMIT),
]


def main():
    pool = build_pool()
    used = set()
    orders = []
    for label, matches in EDGE_CASES:
        order = next(o for o in pool if o["olist_order_id"] not in used and matches(o))
        order = dict(order, label=label)
        if label == "already_fully_refunded":
            order["refunded_amount"] = order["amount"]
        if label == "partially_refunded":
            order["refunded_amount"] = round(order["amount"] / 4, 2)
        used.add(order["olist_order_id"])
        orders.append(order)

    rng = random.Random(42)
    rest = [o for o in pool if o["olist_order_id"] not in used]
    orders += rng.sample(rest, TOTAL_ORDERS - len(orders))

    final = []
    for number, order in enumerate(orders, start=10001):
        order = dict(order)
        order.pop("days_since_delivery")
        final.append({"order_id": f"ORD-{number}", **order})

    OUT.write_text(json.dumps(final, indent=2) + "\n", encoding="utf-8")
    print(f"pool of usable Olist orders on {TODAY}: {len(pool)}")
    print(f"wrote {len(final)} orders ({len(EDGE_CASES)} labelled edge cases) to {OUT}")


if __name__ == "__main__":
    main()
