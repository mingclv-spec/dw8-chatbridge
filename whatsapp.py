import os
import re
import httpx

def notify(brand: str, cid: str, context: str = "") -> bool:
    """Send a metadata-only alert using an approved WhatsApp template.

    context is accepted but not sent: the approved template has exactly the
    brand and conversation-id parameters, and changing that needs a new
    template review. Never forward credentials.
    """
    token = os.getenv("WA_ACCESS_TOKEN", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    recipient = os.getenv("WA_OPERATOR_NUMBER", "")
    version = os.getenv("WA_GRAPH_VERSION", "")
    template = os.getenv("WA_ALERT_TEMPLATE", "")
    if not all((token, phone_id, recipient, version, template)):
        return False
    if not re.fullmatch(r"v\d+\.\d+", version) or not phone_id.isdigit() or not recipient.isdigit():
        return False
    payload = {
        "messaging_product": "whatsapp", "to": recipient,
        "type": "template", "template": {
            "name": template,
            "language": {"code": os.getenv("WA_TEMPLATE_LANGUAGE", "en_US")},
            "components": [{"type": "body", "parameters": [
                {"type": "text", "text": brand},
                {"type": "text", "text": cid}
            ]}]
        }
    }
    try:
        response = httpx.post(
            f"https://graph.facebook.com/{version}/{phone_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json=payload, timeout=10)
        return response.is_success
    except httpx.HTTPError:
        return False
