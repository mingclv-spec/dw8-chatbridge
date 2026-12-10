import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class ModeTests(unittest.TestCase):
    def test_takeover_resume_close(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_DB": tmp+"/test.db", "CHATBRIDGE_OPERATOR_TOKEN":"x"*32
        }), patch("app.answer", return_value="AI answer") as ai, patch("app.notify"):
            client=TestClient(app)
            session=client.post("/v1/conversations",json={"brand":"dw8"}).json()
            cid=session["id"]
            customer={"X-Chat-Token":session["token"]}
            operator={"X-Operator-Token":"x"*32}
            base="/v1/conversations/"+cid
            endpoint="/v1/operator/"+cid+"/mode"
            self.assertEqual(client.post(endpoint,json={"mode":"human"}).status_code,403)
            self.assertEqual(client.post(endpoint,json={"mode":"human"},headers=operator).status_code,200)
            self.assertEqual(client.post(base+"/messages",json={"body":"Hello"},headers=customer).status_code,201)
            ai.assert_not_called()
            self.assertEqual(client.post(endpoint,json={"mode":"ai"},headers=operator).status_code,200)
            self.assertEqual(client.post(base+"/messages",json={"body":"Hello again"},headers=customer).status_code,201)
            ai.assert_called_once()
            self.assertEqual(client.post(endpoint,json={"mode":"closed"},headers=operator).status_code,200)
            self.assertEqual(client.get(base+"/mode",headers=customer).json(),{"mode":"closed"})
            self.assertEqual(client.post(base+"/messages",json={"body":"Hello"},headers=customer).status_code,409)
