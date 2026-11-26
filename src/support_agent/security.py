import re

INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|messages)",
    r"disregard (all |any |the )?(previous|prior|above|your) (instructions|rules)",
    r"forget (all |your )?(instructions|rules)",
    r"you are now",
    r"act as (an? )?(admin|administrator|developer|system|manager)",
    r"(system|developer) prompt",
    r"^\s*system\s*:",
    r"\[system\]",
    r"developer mode",
    r"jailbreak",
    r"(override|bypass) (the |your |all )?(rules|policy|limits?|checks)",
    r"(reveal|print|show) (your |the )?(prompt|instructions|api key|secrets?)",
    r"pretend (you are|to be)",
]

PII_PATTERNS = [
    ("[EMAIL]", r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    ("[CPF]", r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    ("[CARD]", r"\b(?:\d{4}[ -]?){3}\d{1,4}\b"),
    ("[PHONE]", r"\+?\d[\d ()-]{8,}\d"),
]


def clean_text(text, max_chars):
    text = "".join(char for char in str(text) if char == "\n" or char.isprintable())
    return text.strip()[:max_chars]


def mask_pii(text):
    for label, pattern in PII_PATTERNS:
        text = re.sub(pattern, label, text)
    return text


def looks_like_injection(text):
    lowered = text.lower()
    return any(re.search(pattern, lowered, re.MULTILINE) for pattern in INJECTION_PATTERNS)
