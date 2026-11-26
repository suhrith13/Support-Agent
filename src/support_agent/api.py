import re

from support_agent import PACKAGE_DIR

UI_HTML = (PACKAGE_DIR / "ui.html").read_text(encoding="utf-8")


def parse_chat_request(body):
    if not isinstance(body, dict):
        raise ValueError("body must be a JSON object")
    thread_id = body.get("thread_id")
    message = body.get("message")
    attachments = body.get("attachments") or []
    if not isinstance(thread_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", thread_id):
        raise ValueError("thread_id must be 1 to 64 letters, numbers, - or _")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("message must be non-empty text")
    if not isinstance(attachments, list) or len(attachments) > 3:
        raise ValueError("attachments must be a list of up to 3 texts")
    if not all(isinstance(item, str) for item in attachments):
        raise ValueError("attachments must be a list of up to 3 texts")
    return thread_id, message, attachments
