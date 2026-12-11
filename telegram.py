import logging
import os
import re
import httpx

log = logging.getLogger(__name__)

def _send(text: str) -> bool:
    """Post one plain-text message to the operator chat."""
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
            return True
        # A silent False only shows up as a retry; say why once per attempt so
        # an expired token or a wrong chat id is visible in the journal.
        log.warning("Telegram rejected the alert: HTTP %s", response.status_code)
        return False
    except httpx.HTTPError as exc:
        log.warning("Telegram alert failed: %s", type(exc).__name__)
        return False

def notify(brand: str, cid: str) -> bool:
    """Alert the operator that a customer is waiting for a human.

    Metadata only: brand, conversation id and how to answer. Message contents
    are never forwarded, same rule as the WhatsApp alert.
    """
    return _send(
        f"Customer support requested - {brand}\n"
        f"Conversation: {cid}\n"
        f"Open https://chat.dw8solutions.com.au/admin to answer, or reply here:\n"
        f"reply {cid} <your message>")
