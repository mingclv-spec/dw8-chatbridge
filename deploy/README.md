# P50 staging deployment

Do not modify UltraAI, XModel, existing tunnel routes or production databases. Run as sa. Verify port 8800 and both unit names are unused before proceeding. If occupied, stop and report.

1. Clone https://github.com/mingclv-spec/dw8-chatbridge.git into /home/sa/dw8-chatbridge (do not overwrite an existing checkout). Record git rev-parse HEAD. Run bash deploy/install.sh. Stop on any failure.
2. Review ~/.config/chatbridge/staging.env locally; never paste credentials into reports. Leave AI and WhatsApp credentials blank for initial tests.
3. Review units, then sudo install -m 644 deploy/chatbridge.service deploy/chatbridge-worker.service /etc/systemd/system/ (only if neither unit already exists). sudo systemctl daemon-reload; sudo systemctl start chatbridge.service chatbridge-worker.service. Do not enable until acceptance.
4. curl --fail http://127.0.0.1:8800/health. Check both units and logs. Test conversation isolation, operator auth, 429 rate limit, reply, mode, audit and AI usage. Verify database path and permissions. Run node --check on each static JS file.
5. Run .venv/bin/python deploy/backup.py. Record backup path and test integrity.
6. Only after local acceptance and owner approval, add a new public hostname chat.dw8solutions.com.au pointing to http://127.0.0.1:8800 in the existing tunnel. Preserve all other routes. Verify TLS and health externally. Current proxy headers are deliberately disabled: all tunnel clients may share a rate-limit bucket. Resolve trusted client IP handling before public customer rollout.
7. Configure Meta test credentials and approved alert template (brand and conversation ID parameters), verify webhook at /webhooks/whatsapp, test retry and signed reply. Configure AI test credentials and approved brand knowledge files. Verify budget fallback. Do not add website widgets until approved.
8. Test desktop/mobile browser chat, refresh recovery, admin sign-out, frame restrictions and restart recovery. Report commit, test results, service status, backup path and blockers, without secrets. Enable units only after acceptance.

## Rollback
Stop only chatbridge-worker.service and chatbridge.service. Disable them if enabled. Remove only the newly added ChatBridge tunnel hostname if one was created. Preserve the database and logs. For database restore, stop both services, take a fresh backup, verify selected backup integrity, preserve the current database and any WAL/SHM files, then restore the verified backup with owner approval. Never restore over a running database. For code rollback use a reviewed known-good commit and reinstall dependencies; verify schema compatibility before restarting. Do not reset unrelated repositories or services.
