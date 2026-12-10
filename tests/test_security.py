import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class SecurityTests(unittest.TestCase):
    def test_isolation_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CHATBRIDGE_DB":tmp+"/test.db"}), patch("app.answer",return_value="OK"), patch("app.notify"), patch("app.time.time",return_value=1800000000):
            client=TestClient(app)
            a=client.post("/v1/conversations",json={"brand":"dw8"}).json()
            b=client.post("/v1/conversations",json={"brand":"xmodel"}).json()
            url="/v1/conversations/"+a["id"]+"/messages"
            self.assertEqual(client.get(url,headers={"X-Chat-Token":b["token"]}).status_code,404)
            headers={"X-Chat-Token":a["token"]}
            for _ in range(12):
                self.assertEqual(client.post(url,headers=headers,json={"body":"Hello"}).status_code,201)
            self.assertEqual(client.post(url,headers=headers,json={"body":"Hello"}).status_code,429)
            self.assertEqual(client.get(url,headers=headers).headers["cache-control"],"no-store")
            self.assertEqual(client.get("/docs").status_code,404)
