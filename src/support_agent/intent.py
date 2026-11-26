import json
import math
import re
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).parent / "data" / "intent_model.json"


def words(text):
    text = re.sub(r"\bORD-\d+\b", " ", text, flags=re.IGNORECASE)
    return re.findall(r"[a-z]+", text.lower())


def train(examples):
    model = {"intents": {}, "vocab": []}
    vocab = set()
    for text, intent in examples:
        stats = model["intents"].setdefault(intent, {"docs": 0, "total": 0, "counts": {}})
        stats["docs"] += 1
        for word in words(text):
            stats["counts"][word] = stats["counts"].get(word, 0) + 1
            stats["total"] += 1
            vocab.add(word)
    model["vocab"] = sorted(vocab)
    model["total_docs"] = len(examples)
    return model


def predict(model, text):
    vocab_size = len(model["vocab"])
    scores = {}
    for intent, stats in model["intents"].items():
        score = 0.0
        for word in words(text):
            count = stats["counts"].get(word, 0)
            score += math.log((count + 1) / (stats["total"] + vocab_size))
        scores[intent] = score
    best = max(scores, key=scores.get)
    top = scores[best]
    total = sum(math.exp(score - top) for score in scores.values())
    return best, round(1 / total, 3)


@lru_cache(maxsize=1)
def load_model():
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))
