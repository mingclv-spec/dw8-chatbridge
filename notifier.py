import logging
import os
from telegram import notify as telegram_notify
from whatsapp import notify as whatsapp_notify

# Both senders take (brand, conversation id) and return True when delivered,
# so the notification queue does not need to know which channel is in use.
SENDERS = {"telegram": telegram_notify, "whatsapp": whatsapp_notify}
log = logging.getLogger(__name__)

def notify(brand: str, cid: str, context: str = "") -> bool:
    """Send the operator alert over the configured channel.

    CHATBRIDGE_ALERT_CHANNEL picks one explicitly. With nothing set, Telegram
    wins when it has a token, so a half-configured WhatsApp account cannot
    silently swallow alerts; with neither configured nothing is sent and the
    queue retries, exactly as before.
    """
    channel = os.getenv("CHATBRIDGE_ALERT_CHANNEL", "").strip().lower()
    if not channel:
        channel = "telegram" if os.getenv("TELEGRAM_BOT_TOKEN", "").strip() else "whatsapp"
    sender = SENDERS.get(channel)
    if sender is None:
        log.warning("Unknown alert channel %r; check CHATBRIDGE_ALERT_CHANNEL", channel)
        return False
    return sender(brand, cid, context)
