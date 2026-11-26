import csv
import json
from pathlib import Path

from support_agent.intent import load_model, predict

ROOT = Path(__file__).resolve().parent.parent
ORDERS = json.loads((ROOT / "src/support_agent/data/orders.json").read_text(encoding="utf-8"))
EDGE_LABELS = {
    "refund_ok", "refund_window_last_day", "refund_window_one_day_late",
    "amount_just_under_limit", "amount_just_over_limit", "amount_far_over_limit",
    "already_fully_refunded", "partially_refunded", "late_delivery", "not_shipped_can_cancel",
    "shipped_cannot_cancel", "already_cancelled", "very_old_order", "delivered_today",
}


def read_csv(name):
    with (ROOT / "data" / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_orders_are_clean():
    assert len(ORDERS) == 200
    assert len({order["order_id"] for order in ORDERS}) == 200
    assert len({order["olist_order_id"] for order in ORDERS}) == 200
    for order in ORDERS:
        assert order["status"] in {"processing", "shipped", "delivered", "cancelled"}
        assert order["amount"] >= 0 and order["currency"] == "BRL"
        assert 0 <= order["refunded_amount"] <= order["amount"]
        assert (order["delivered_date"] is not None) == (order["status"] == "delivered")
        assert order["item"]


def test_every_edge_case_is_labelled_once():
    labels = [order["label"] for order in ORDERS if order["label"] != "normal"]
    assert set(labels) == EDGE_LABELS
    assert len(labels) == len(EDGE_LABELS)


def test_bitext_is_clean():
    rows = read_csv("bitext_clean.csv")
    assert len(rows) > 25000
    texts = [row["text"].lower() for row in rows]
    assert len(texts) == len(set(texts))
    assert not any("{{" in row["text"] or not row["text"].strip() for row in rows)
    assert {row["split"] for row in rows} == {"train", "test"}
    assert len({row["intent"] for row in rows}) == 27


def test_extra_examples_are_labelled():
    rows = read_csv("extra_examples.csv")
    assert all(row["text"] and row["intent"] and row["source"] == "handwritten" for row in rows)


def test_intent_model_accuracy_on_bitext_test_split():
    model = load_model()
    rows = [row for row in read_csv("bitext_clean.csv") if row["split"] == "test"]
    correct = sum(predict(model, row["text"])[0] == row["intent"] for row in rows)
    assert correct / len(rows) >= 0.95


def test_eval_cases():
    cases = json.loads((ROOT / "evals/cases.json").read_text(encoding="utf-8"))
    assert len(cases) == 20
    assert sum(len(case["turns"]) >= 30 for case in cases) >= 4
