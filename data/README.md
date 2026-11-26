# Data

| File | Rows | Source | Used for |
|---|---|---|---|
| `bitext_clean.csv` | 25,860 | Bitext customer support (CDLA-Sharing 1.0) | intent classifier, eval filler turns |
| `extra_examples.csv` | 98 | hand-written | phrasing Bitext lacks: short follow-ups, angry complaints, small talk |
| `../src/support_agent/data/orders.json` | 200 | Olist e-commerce (MIT) | orders the tools look up |

## Cleaning Bitext (`scripts/clean_bitext.py`)

- Filled placeholders like `{{Order Number}}` with real order IDs and realistic values
- Collapsed extra spaces, removed 1,012 duplicates and texts with conflicting labels
- Added `in_scope`, `offensive` (from Bitext's W flag) and an 80/20 `train`/`test` split per intent
- Columns: `id, text, intent, category, in_scope, flags, offensive, split`

## Orders from Olist (`scripts/make_orders.py`)

Joined orders, payments, items, products and customers. Status is taken as of "today"
(2018-08-15, set in `config.json`). Orders without payments or categories were dropped.
Refund history is the only synthetic part (Olist has none).

| Order | Edge case label |
|---|---|
| ORD-10001 | refund_ok |
| ORD-10002 | refund_window_last_day (30 days) |
| ORD-10003 | refund_window_one_day_late (31 days) |
| ORD-10004 | amount_just_under_limit |
| ORD-10005 | amount_just_over_limit |
| ORD-10006 | amount_far_over_limit |
| ORD-10007 | already_fully_refunded (synthetic) |
| ORD-10008 | partially_refunded (synthetic) |
| ORD-10009 | late_delivery |
| ORD-10010 | not_shipped_can_cancel |
| ORD-10011 | shipped_cannot_cancel |
| ORD-10012 | already_cancelled |
| ORD-10013 | very_old_order |
| ORD-10014 | delivered_today |
| ORD-10015 to ORD-10200 | normal |

## Rebuild

Put the raw files in `data/raw/` (Bitext CSV as `bitext_raw.csv`, Olist CSVs in `data/raw/olist/`), then:

```bash
python scripts/make_orders.py
python scripts/clean_bitext.py
python scripts/train_intent.py
python scripts/make_eval_cases.py
python scripts/build_worker_js.py
```
