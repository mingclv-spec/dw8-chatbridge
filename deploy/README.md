# P50 staging deployment

Do not modify UltraAI, XModel, existing tunnel routes or production databases. Run as sa. Verify port 8800 and both unit names are unused before proceeding. If occupied, stop and report.

1. Clone https://github.com/mingclv-spec/dw8-chatbridge.git into /home/sa/dw8-chatbridge (do not overwrite an existing checkout). Record git rev-parse HEAD. Run bash deploy/install.sh. Stop on any failure.
2. Review ~/.config/chatbridge/staging.env locally; never paste credentials into reports. Leave AI and WhatsApp credentials blank for initial tests.
3. Review units, then sudo install -m 644 deploy/chatbridge.service deploy/chatbridge-worker.service /etc/systemd/system/ (only if neither unit already exists). sudo systemctl daemon-reload; sudo systemctl start chatbridge.service chatbridge-worker.service. Do not enable until acceptance.
4. curl --fail http://127.0.0.1:8800/health. Check both units and logs. Test conversation isolation, operator auth, 429 rate limit, reply, mode, audit and AI usage. Verify database path and permissions. Run node --check on each static JS file.
5. Run .venv/bin/python deploy/backup.py. Record backup path and test integrity.
6. Only after local acceptance and owner approval, add a new public hostname chat.dw8solutions.com.au pointing to http://127.0.0.1:8800 in the existing tunnel. Preserve all other routes. Verify TLS and health externally. Current proxy headers are deliberately disabled: all tunnel clients may share a rate-limit bucket. Resolve trusted client IP handling before public customer rollout.
7. Configure the operator alert channel. Telegram needs no approval: create a bot with @BotFather, set TELEGRAM_BOT_TOKEN, TELEGRAM_OPERATOR_CHAT_ID and a random TELEGRAM_WEBHOOK_SECRET, then point the bot's webhook at /webhooks/telegram with that secret as secret_token. WhatsApp stays available: set CHATBRIDGE_ALERT_CHANNEL=whatsapp with Meta test credentials and an approved alert template (brand and conversation ID parameters) and verify /webhooks/whatsapp. Either way, test retry and that a signed reply reaches the customer. Configure AI test credentials and approved brand knowledge files. Verify budget fallback. Do not add website widgets until approved.
8. Test desktop/mobile browser chat, refresh recovery, admin sign-out, frame restrictions and restart recovery. Report commit, test results, service status, backup path and blockers, without secrets. Enable units only after acceptance.

## Rollback
Stop only chatbridge-worker.service and chatbridge.service. Disable them if enabled. Remove only the newly added ChatBridge tunnel hostname if one was created. Preserve the database and logs. For database restore, stop both services, take a fresh backup, verify selected backup integrity, preserve the current database and any WAL/SHM files, then restore the verified backup with owner approval. Never restore over a running database. For code rollback use a reviewed known-good commit and reinstall dependencies; verify schema compatibility before restarting. Do not reset unrelated repositories or services.

## Check Telegram inbound delivery

Run from the repository root with the same environment as the ChatBridge API.
Use the service environment file through systemd. Keep credentials out of command arguments and shell history.

    .venv/bin/python deploy/telegram_webhook.py

The check exits nonzero on failure. It never changes Telegram registration.
An empty URL stops webhook delivery even when outgoing alerts still work.
Before recovery, confirm that this bot belongs to ChatBridge, that no polling
consumer needs it, and that the shared service owner approves the change.
Only then run the following command.

    .venv/bin/python deploy/telegram_webhook.py --restore-missing

This verifies endpoint authentication, registers only an empty URL, retains
pending updates and reads back the registration. A different destination
requires investigation. A successful check cannot prove the secret stored
by Telegram or recover previously consumed updates.

For acceptance, open two test chats, trigger handoff, reply to each Telegram
alert and check that each answer appears only in the matching window without
reloading. Reply again, refresh, and verify ordered history without duplicates.
Recheck registration after a few minutes to catch competing bot consumers.
