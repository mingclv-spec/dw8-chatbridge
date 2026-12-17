from contextlib import redirect_stdout
import io
import os
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import app, db
from deploy import telegram_webhook as hook


class WebhookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, TELEGRAM_BOT_TOKEN="private-token",
                         TELEGRAM_WEBHOOK_SECRET="private-header",
                         TELEGRAM_OPERATOR_CHAT_ID="12345", CHATBRIDGE_DB=tmp.name + "/db")
        env.start()
        self.addCleanup(env.stop)
        self.api = TestClient(app)
        self.destination = ""
        self.writes = []

    def transport(self, request):
        import json
        if request.url == hook.URL:
            result = self.api.post("/webhooks/telegram", json={}, headers=request.headers)
            return httpx.Response(result.status_code, json=result.json())
        if request.url.path.endswith("/getWebhookInfo"):
            return httpx.Response(200, json={"ok": True, "result": {"url": self.destination}})
        self.assertTrue(request.url.path.endswith("/setWebhook"))
        self.writes.append(json.loads(request.content))
        self.destination = self.writes[-1]["url"]
        return httpx.Response(200, json={"ok": True, "result": True})

    def test_repair_once(self):
        with httpx.Client(transport=httpx.MockTransport(self.transport)) as client:
            self.assertTrue(hook.check(client))
            self.assertFalse(self.writes)
            self.assertIsNone(hook.check(client, True))
            self.assertIsNone(hook.check(client, True))
            self.assertEqual(self.writes, [{"url": hook.URL, "secret_token": "private-header",
                                           "drop_pending_updates": False, "allowed_updates": ["message"]}])
            self.destination = "https://another.example"
            self.assertTrue(hook.check(client, True))
            self.assertEqual(len(self.writes), 1)

    def test_redaction(self):
        output = io.StringIO()
        with patch("sys.argv", ["check"]), redirect_stdout(output), patch.object(
                hook, "check", side_effect=httpx.HTTPError("private-token private-header")):
            self.assertEqual(hook.main(), 1)
        self.assertNotIn("private", output.getvalue())

    def test_reply_isolation_and_cursor(self):
        sessions = [self.api.post("/v1/conversations", json={"brand": b}).json()
                    for b in ("xmodel", "xmodel", "ultraai")]
        with db() as conn:
            for i, session in enumerate(sessions):
                conn.execute("INSERT INTO telegram_alerts VALUES (?,?,0)", (100+i, session["id"]))

        def poll(i, after=0):
            s = sessions[i]
            rows = self.api.get(f"/v1/conversations/{s['id']}/messages?after={after}",
                                headers={"X-Chat-Token": s["token"]}).json()
            return [(r["id"], r["sender"], r["body"]) for r in rows]

        for update, alert in [(1, 100), (1, 100), (2, 101), (3, 102), (4, 100)]:
            response = self.api.post("/webhooks/telegram", headers={
                "X-Telegram-Bot-Api-Secret-Token": "private-header"}, json={
                "update_id": update, "message": {"chat": {"id": 12345}, "text": str(update),
                                                 "reply_to_message": {"message_id": alert}}})
            self.assertEqual(response.status_code, 200)
        history = poll(0)
        self.assertEqual([r[1:] for r in history], [("operator", "1"), ("operator", "4")])
        self.assertEqual(poll(0, history[0][0]), history[1:])
        self.assertEqual([r[2] for r in poll(1)], ["2"])
        self.assertEqual([r[2] for r in poll(2)], ["3"])
