import os
import tempfile
import unittest
from unittest.mock import Mock, patch
from fastapi.testclient import TestClient
from app import app

class TelegramTests(unittest.TestCase):
    def test_notify(self):
        from telegram import notify
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "-1001234"}), patch("telegram.httpx.post") as post:
            post.return_value = Mock(is_success=True, json=Mock(return_value={"result": {"message_id": 77}}))
            self.assertTrue(notify("xmodel", "3f9a" + "0" * 28))
            self.assertIn("api.telegram.org/bot123:abc/sendMessage", post.call_args.args[0])
            sent = post.call_args.kwargs["json"]
            self.assertEqual(sent["chat_id"], "-1001234")
            self.assertIn("xmodel", sent["text"])
            self.assertIn("reply 3f9a", sent["text"])
            self.assertIn("Reply to this message", sent["text"])
            self.assertNotIn("Customer:", sent["text"])
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "12345"}), patch("telegram.httpx.post") as post:
            post.return_value = Mock(is_success=True)
            self.assertTrue(notify("xmodel", "3f9a" + "0" * 28, "I want a\nhuman,  please"))
            sent = post.call_args.kwargs["json"]["text"]
            self.assertIn("Customer: I want a human, please", sent)
            self.assertIn("reply 3f9a", sent)
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "12345"}), patch("telegram.httpx.post") as post:
            post.return_value = Mock(is_success=True)
            notify("dw8", "3f9a" + "0" * 28, "x" * 500)
            sent = post.call_args.kwargs["json"]["text"]
            self.assertIn("Customer: " + "x" * 400 + "\n", sent)
            self.assertNotIn("x" * 401, sent)
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(notify("xmodel", "3f9a" + "0" * 28))
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "not-a-chat"}), patch("telegram.httpx.post") as post:
            self.assertFalse(notify("xmodel", "3f9a" + "0" * 28))
            post.assert_not_called()
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "12345"}), patch("telegram.httpx.post", side_effect=__import__("httpx").HTTPError("down")) as post:
            self.assertFalse(notify("xmodel", "3f9a" + "0" * 28))
            self.assertTrue(post.called)
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_OPERATOR_CHAT_ID": "12345"}), patch("telegram.httpx.post") as post, self.assertLogs("telegram", level="WARNING") as logs:
            post.return_value = Mock(is_success=False, status_code=401)
            self.assertFalse(notify("xmodel", "3f9a" + "0" * 28))
            self.assertIn("401", logs.output[0])
        with patch.dict(os.environ, {"CHATBRIDGE_ALERT_CHANNEL": "whatsapp", "WA_ACCESS_TOKEN": "t", "WA_PHONE_NUMBER_ID": "1", "WA_OPERATOR_NUMBER": "2", "WA_GRAPH_VERSION": "v20.0", "WA_ALERT_TEMPLATE": "x"}), patch("whatsapp.httpx.post") as post:
            post.return_value = Mock(is_success=True)
            from notifier import notify as channel_notify
            self.assertTrue(channel_notify("dw8", "3f9a" + "0" * 28))
            self.assertIn("graph.facebook.com", post.call_args.args[0])

    def test_operator_reply(self):
        cid = None
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_DB": tmp + "/test.db",
            "TELEGRAM_WEBHOOK_SECRET": "hook-secret",
            "TELEGRAM_OPERATOR_CHAT_ID": "-1001234",
        }):
            client = TestClient(app)
            session = client.post("/v1/conversations", json={"brand": "ultraai"}).json()
            cid = session["id"]
            url = "/webhooks/telegram"
            def send(update_id, text, chat=-1001234, secret="hook-secret"):
                return client.post(url, json={"update_id": update_id, "message": {"chat": {"id": chat}, "text": text}},
                                   headers={"X-Telegram-Bot-Api-Secret-Token": secret})
            self.assertEqual(send(1, "reply " + cid + " Hello", secret="wrong").status_code, 403)
            self.assertEqual(send(2, "reply " + cid + " Hello", chat=-1009999).status_code, 200)
            self.assertEqual(send(3, "reply " + cid + " Hello").status_code, 200)
            # Telegram redelivers updates; the same one must not double-post.
            self.assertEqual(send(3, "reply " + cid + " Hello").status_code, 200)
            self.assertEqual(send(4, "takeover " + cid).status_code, 200)
            rows = client.get("/v1/conversations/" + cid + "/messages", headers={"X-Chat-Token": session["token"]}).json()
            self.assertEqual([(r["sender"], r["body"]) for r in rows], [("operator", "Hello")])
            self.assertEqual(client.get("/v1/conversations/" + cid + "/mode", headers={"X-Chat-Token": session["token"]}).json()["mode"], "human")
            audit = client.get("/v1/operator/" + cid + "/audit", headers={"X-Operator-Token": ""})
            self.assertEqual(audit.status_code, 403)

    def test_quoted_reply_needs_no_conversation_id(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_DB": tmp + "/test.db",
            "TELEGRAM_WEBHOOK_SECRET": "hook-secret",
            "TELEGRAM_OPERATOR_CHAT_ID": "-1001234",
        }):
            client = TestClient(app)
            session = client.post("/v1/conversations", json={"brand": "xmodel"}).json()
            cid = session["id"]
            con = __import__("sqlite3").connect(tmp + "/test.db")
            con.execute("insert into telegram_alerts(message_id,conversation,created) values (500,?,0)", (cid,))
            con.commit()
            def send(update_id, text, quoted=None):
                msg = {"chat": {"id": -1001234}, "text": text}
                if quoted is not None:
                    msg["reply_to_message"] = {"message_id": quoted}
                return client.post("/webhooks/telegram", json={"update_id": update_id, "message": msg},
                                   headers={"X-Telegram-Bot-Api-Secret-Token": "hook-secret"})
            # Quoting the alert: the whole text is the answer, no id typed.
            self.assertTrue(send(20, "你好，我帮您看看", 500).json()["applied"])
            self.assertFalse(send(20, "你好，我帮您看看", 500).json()["applied"])
            # Command words still work when quoted.
            self.assertTrue(send(21, "takeover", 500).json()["applied"])
            # Quoting an unrelated message falls back to the typed forms.
            self.assertFalse(send(22, "随便说点什么", 999).json()["applied"])
            rows = client.get("/v1/conversations/" + cid + "/messages", headers={"X-Chat-Token": session["token"]}).json()
            self.assertEqual([(r["sender"], r["body"]) for r in rows], [("operator", "你好，我帮您看看")])
            self.assertEqual(client.get("/v1/conversations/" + cid + "/mode", headers={"X-Chat-Token": session["token"]}).json()["mode"], "human")

    def test_queue_carries_the_customer_line(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CHATBRIDGE_DB": tmp + "/test.db"}), patch("app.answer", return_value=None), patch("app.notify"):
            client = TestClient(app)
            session = client.post("/v1/conversations", json={"brand": "xmodel"}).json()
            client.post("/v1/conversations/" + session["id"] + "/messages", json={"body": "我要找人工客服"}, headers={"X-Chat-Token": session["token"]})
            con = __import__("sqlite3").connect(tmp + "/test.db")
            self.assertEqual([r[0] for r in con.execute("select context from notification_queue")], ["我要找人工客服"])

    def test_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CHATBRIDGE_DB": tmp + "/test.db"}, clear=False):
            for key in ("TELEGRAM_WEBHOOK_SECRET", "TELEGRAM_OPERATOR_CHAT_ID"):
                os.environ.pop(key, None)
            client = TestClient(app)
            self.assertEqual(client.post("/webhooks/telegram", json={"update_id": 1}).status_code, 503)
