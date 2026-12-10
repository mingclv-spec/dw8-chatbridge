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
