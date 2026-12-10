import hashlib
import hmac
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class WhatsAppTests(unittest.TestCase):
    def test_reply(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_DB": tmp + "/test.db", "WA_APP_SECRET": "test-secret",
            "WA_OPERATOR_NUMBER": "61400000000", "WA_PHONE_NUMBER_ID": "123",
            "WA_VERIFY_TOKEN": "verify-test"
        }):
            client = TestClient(app)
            session = client.post("/v1/conversations", json={"brand":"xmodel"}).json()
            cid = session["id"]
            url = "/webhooks/whatsapp"
            self.assertEqual(client.get(url, params={"hub.mode":"subscribe","hub.verify_token":"verify-test","hub.challenge":"42"}).text,"42")
            def deliver(sender, mid, signature=True):
                raw = json.dumps({"object":"whatsapp_business_account","entry":[{"changes":[{"field":"messages","value":{"metadata":{"phone_number_id":"123"},"messages":[{"from":sender,"id":mid,"type":"text","text":{"body":"reply "+cid+" Hello"}}]}}]}]}).encode()
                sig = "sha256="+hmac.new(b"test-secret",raw,hashlib.sha256).hexdigest()
                return client.post(url,content=raw,headers={"X-Hub-Signature-256":sig if signature else "bad"})
            self.assertEqual(deliver("61400000000","bad",False).status_code,403)
            self.assertEqual(deliver("61400000001","other").status_code,200)
            self.assertEqual(deliver("61400000000","one").status_code,200)
            self.assertEqual(deliver("61400000000","one").status_code,200)
            rows = client.get("/v1/conversations/"+cid+"/messages",headers={"X-Chat-Token":session["token"]}).json()
            self.assertEqual([(r["sender"],r["body"]) for r in rows],[("operator","Hello")])
