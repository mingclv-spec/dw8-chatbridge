# DW8 ChatBridge

Multi-website customer support with website live chat, planned AI assistance and two-way WhatsApp integration.

## Development

Python 3.11+; FastAPI and SQLite. Run locally with `uvicorn app:app --host 127.0.0.1 --port 8800` after installing `requirements.txt`. Initial prototype only; no production deployment or WhatsApp credentials required.

## Roadmap

- Anonymous website chat with isolated conversation tokens
- Authenticated operator replies
- WhatsApp Cloud API notifications and verified inbound webhooks
- AI assistance and human handover
- Brand-specific knowledge and deployment on P50

Never commit credentials, customer messages or database files.

## Telegram support bot: separate from OpenClaw

ChatBridge's Telegram operator notifications and inbound customer replies must use a **dedicated bot** (currently `@xmodelSupportbot`). Never reuse the bot token configured for OpenClaw or another Telegram polling consumer. A Telegram bot cannot receive updates through `getUpdates` polling and webhooks at the same time; sharing a token can silently break replies while outgoing alerts still succeed.

On P50, ChatBridge's service environment is `~/.config/chatbridge/staging.env`. Keep these credentials **out of Git, tickets and terminal output**:

- `TELEGRAM_BOT_TOKEN`: dedicated ChatBridge support bot token, not the OpenClaw token.
- `TELEGRAM_OPERATOR_CHAT_ID`: authorized support operator's Telegram chat ID.
- `TELEGRAM_WEBHOOK_SECRET`: random, independently generated secret for webhook verification.

After changing credentials, back up the environment file securely, restart **only** `chatbridge.service` and `chatbridge-worker.service`, and perform the non-mutating check with the service's actual environment:

```bash
cd ~/dw8-chatbridge
.venv/bin/python deploy/telegram_webhook.py
```

If the webhook URL is empty, first verify the token belongs to the dedicated support bot and that no other consumer uses it. With operator approval, run `.venv/bin/python deploy/telegram_webhook.py --restore-missing` using the same service environment. The recovery command refuses to overwrite a different registered destination and preserves pending updates. Never register this webhook on the OpenClaw bot.

Acceptance: create a fresh XModel website support session, request human support, confirm the notification arrives at the **dedicated** bot, reply using Telegram Reply, verify the answer appears automatically in the matching web conversation without refresh, send multiple replies and check isolation/deduplication, then confirm the existing OpenClaw bot still works. Monitor webhook health after deployment. Closing a GitHub issue does not replace a real runtime check.
