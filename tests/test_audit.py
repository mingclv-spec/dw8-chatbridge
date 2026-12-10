import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class AuditTests(unittest.TestCase):
    def test_audit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"CHATBRIDGE_DB":tmp+"/test.db","CHATBRIDGE_OPERATOR_TOKEN":"a"*32}):
            client=TestClient(app)
            cid=client.post("/v1/conversations",json={"brand":"dw8"}).json()["id"]
            base="/v1/operator/"+cid
            headers={"X-Operator-Token":"a"*32}
            self.assertEqual(client.get(base+"/audit").status_code,403)
            self.assertEqual(client.post(base+"/mode",headers=headers,json={"mode":"human"}).status_code,200)
            self.assertEqual(client.post(base+"/reply",headers=headers,json={"body":"Hello"}).status_code,201)
            rows=client.get(base+"/audit",headers=headers).json()["items"]
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]["action"],"reply")
            self.assertEqual(rows[1]["previous_mode"],"ai")
            self.assertEqual(rows[1]["new_mode"],"human")
            self.assertEqual(rows[0]["actor"],"dashboard")
