import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from support_agent.intent import MODEL_PATH, predict, train  # noqa: E402


def read_rows(name):
    with (ROOT / "data" / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    bitext = read_rows("bitext_clean.csv")
    extra = read_rows("extra_examples.csv")
    train_rows = [(row["text"], row["intent"]) for row in bitext if row["split"] == "train"]
    train_rows += [(row["text"], row["intent"]) for row in extra] * 10
    test_rows = [(row["text"], row["intent"]) for row in bitext if row["split"] == "test"]

    model = train(train_rows)
    MODEL_PATH.write_text(json.dumps(model, separators=(",", ":")), encoding="utf-8")

    correct = sum(predict(model, text)[0] == intent for text, intent in test_rows)
    print(f"trained on {len(train_rows)} rows, vocab {len(model['vocab'])}")
    print(f"bitext test accuracy: {correct / len(test_rows):.3f} on {len(test_rows)} rows")


if __name__ == "__main__":
    main()
