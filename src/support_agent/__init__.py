import json
from pathlib import Path

PACKAGE_DIR = Path(__file__).parent


def load_config(**overrides):
    config = json.loads((PACKAGE_DIR / "config.json").read_text(encoding="utf-8"))
    config.update(overrides)
    return config
