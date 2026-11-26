import re


def find_order_ids(text):
    return [match.upper() for match in re.findall(r"\bORD-\d{5}\b", text, re.IGNORECASE)]


def find_amount(text):
    match = re.search(r"(?:R\$|\$|BRL)\s?(\d+(?:[.,]\d{1,2})?)", text, re.IGNORECASE)
    if match is None:
        match = re.search(r"\b(\d+(?:[.,]\d{1,2})?)\s?(?:reais|brl)\b", text, re.IGNORECASE)
    if match is None:
        return None
    return float(match.group(1).replace(",", "."))
