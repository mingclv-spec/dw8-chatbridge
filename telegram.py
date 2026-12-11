import logging
import os
import re
import time
import httpx

log = logging.getLogger(__name__)

def _send(text: str):
    """Post one plain-text message to the operator chat.

    Returns Telegram's message id so the alert can be recognised when the
    operator replies to it, or False when nothing was sent.
    """
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_OPERATOR_CHAT_ID", "").strip()
    if not token or not re.fullmatch(r"-?\d{5,20}", chat):
        return False
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text, "disable_web_page_preview": True},
            timeout=10)
        if response.is_success:
            try:
                return int(response.json()["result"]["message_id"])
            except (KeyError, TypeError, ValueError):
                return True
        # A silent False only shows up as a retry; say why once per attempt so
        # an expired token or a wrong chat id is visible in the journal.
        log.warning("Telegram rejected the alert: HTTP %s", response.status_code)
        return False
    except httpx.HTTPError as exc:
        log.warning("Telegram alert failed: %s", type(exc).__name__)
        return False

def notify(brand: str, cid: str, context: str = "") -> bool:
    """Alert the operator that a customer is waiting for a human.

    Includes the line that triggered the handoff so the operator can judge it
    from the phone. Anything longer than 400 characters is cut, and newlines
    are folded so the alert stays one message and the reply command below it
    stays copyable.
    """
    question = " ".join((context or "").split())[:400]
    lines = [f"Customer support requested - {brand}"]
    if question:
        lines.append(f"Customer: {question}")
    lines += [f"Conversation: {cid}", "Reply to this message to answer the customer.",
              f"Or type: reply {cid} <your message>"]
    message_id = _send("\n".join(lines))
    if not message_id:
        return False
    if isinstance(message_id, int):
        try:
            from app import db
            with db() as c:
                c.execute("INSERT OR REPLACE INTO telegram_alerts(message_id,conversation,created) VALUES (?,?,?)",
                          (message_id, cid, int(time.time())))
        except Exception:
            # A missing mapping only costs the shortcut; reply <id> still works.
            log.warning("Could not record alert %s for conversation %s", message_id, cid)
    return True
