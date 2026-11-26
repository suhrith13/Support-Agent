import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/raw/bitext_raw.csv"
OUT = ROOT / "data/bitext_clean.csv"
ORDERS = json.loads((ROOT / "src/support_agent/data/orders.json").read_text(encoding="utf-8"))

IN_SCOPE = {
    "track_order", "cancel_order", "change_order", "get_refund", "track_refund",
    "check_refund_policy", "complaint", "contact_human_agent", "contact_customer_service",
    "delivery_period",
}

FILLERS = {
    "Order Number": [order["order_id"] for order in ORDERS],
    "Person Name": ["Asha", "Ben Miller", "Chloe", "Dev Kumar", "Emma"],
    "Account Type": ["premium", "standard", "gold", "business", "free"],
    "Account Category": ["personal", "business", "family", "student"],
    "Refund Amount": ["40", "85", "120", "199.90", "350"],
    "Currency Symbol": ["R$"],
    "Delivery City": ["Chennai", "Austin", "Leeds", "Toronto", "Pune"],
    "Delivery Country": ["India", "USA", "UK", "Canada", "Australia"],
    "Invoice Number": ["INV-2041", "INV-3307", "INV-5120"],
}


def fill_placeholders(text, rng):
    def replace(match):
        name = match.group(1).strip()
        options = FILLERS.get(name, [name.lower()])
        return rng.choice(options)
    return re.sub(r"\{\{(.*?)\}\}", replace, text)


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def main():
    rng = random.Random(7)
    with RAW.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    total_raw = len(rows)

    cleaned = []
    for row in rows:
        text = normalize(fill_placeholders(row["instruction"], rng))
        if len(text) < 3:
            continue
        cleaned.append({
            "text": text,
            "intent": row["intent"].strip(),
            "category": row["category"].strip(),
            "flags": row["flags"].strip(),
        })

    labels_per_text = defaultdict(set)
    for row in cleaned:
        labels_per_text[row["text"].lower()].add(row["intent"])
    conflicting = {text for text, labels in labels_per_text.items() if len(labels) > 1}

    seen = set()
    unique = []
    for row in cleaned:
        key = row["text"].lower()
        if key in conflicting or key in seen:
            continue
        seen.add(key)
        unique.append(row)

    by_intent = defaultdict(list)
    for row in unique:
        by_intent[row["intent"]].append(row)

    final = []
    for intent in sorted(by_intent):
        group = by_intent[intent]
        rng.shuffle(group)
        cut = int(len(group) * 0.8)
        for index, row in enumerate(group):
            row["split"] = "train" if index < cut else "test"
            row["in_scope"] = "yes" if intent in IN_SCOPE else "no"
            row["offensive"] = "yes" if "W" in row["flags"] else "no"
            final.append(row)

    for number, row in enumerate(final, start=1):
        row["id"] = f"BX-{number:05d}"

    columns = ["id", "text", "intent", "category", "in_scope", "flags", "offensive", "split"]
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in final:
            writer.writerow({column: row[column] for column in columns})

    print(f"raw rows: {total_raw}")
    print(f"dropped as duplicates or conflicting labels: {total_raw - len(final)}")
    print(f"clean rows: {len(final)}")
    print(f"intents: {len(by_intent)}")
    print(f"splits: {dict(Counter(row['split'] for row in final))}")
    print(f"in scope rows: {sum(row['in_scope'] == 'yes' for row in final)}")


if __name__ == "__main__":
    main()
