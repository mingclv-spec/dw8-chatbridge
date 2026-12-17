"""Check the P50 support bot. Repair only a missing registration on explicit request."""
import argparse
import logging
import os

import httpx

URL = "https://chat.dw8solutions.com.au/webhooks/telegram"


def check(client, repair=False):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if not token or not secret or not os.environ.get("TELEGRAM_OPERATOR_CHAT_ID", "").strip():
        raise ValueError("Missing bot configuration")

    def call(method, **data):
        response = client.post(f"https://api.telegram.org/bot{token}/{method}", json=data)
        response.raise_for_status()
        payload = response.json()
        if payload["ok"] is not True:
            raise ValueError("Telegram refused request")
        return payload["result"]

    info = call("getWebhookInfo")
    if info["url"] == "" and not repair:
        return "Missing webhook"
    if info["url"] not in ("", URL):
        return "Unexpected webhook destination. Refusing to replace it."

    # An empty update cannot match the operator chat or write a message.
    header = "X-Telegram-Bot-Api-Secret-Token"
    if client.post(URL, json={}).status_code != 403:
        return "Unsigned probe was not rejected as expected"
    signed = client.post(URL, headers={header: secret}, json={})
    if signed.status_code != 200 or signed.json() != {"ok": True}:
        return "Signed probe failed"

    if info["url"] == "":
        if call("setWebhook", url=URL, secret_token=secret, allowed_updates=["message"],
                drop_pending_updates=False) is not True:
            return "Webhook registration failed"
        info = call("getWebhookInfo")
    if info["url"] != URL:
        return "Webhook registration could not be verified"
    if info.get("allowed_updates") and "message" not in info["allowed_updates"]:
        return "Webhook excludes messages"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore-missing", action="store_true",
                        help="Register the support endpoint only if the URL is empty")
    args = parser.parse_args()
    # Bot credentials are embedded in Telegram URLs. Never print exception detail.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    try:
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            error = check(client, args.restore_missing)
    except Exception as exc:
        error = f"Webhook check failed ({type(exc).__name__})"
    print(error or "Webhook registered and endpoint authentication verified")
    return int(bool(error))


if __name__ == "__main__":
    raise SystemExit(main())
