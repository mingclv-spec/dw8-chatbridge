import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class AdminTests(unittest.TestCase):
    def test_admin_access(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_DB":tmp+"/test.db","CHATBRIDGE_OPERATOR_TOKEN":"a"*32
        }):
            client=TestClient(app)
            headers={"X-Operator-Token":"a"*32}
            cid=client.post("/v1/conversations",json={"brand":"xmodel"}).json()["id"]
            client.post("/v1/conversations",json={"brand":"dw8"})
            url="/v1/operator/conversations"
            history="/v1/operator/"+cid+"/history"
            self.assertEqual(client.get(url).status_code,403)
            self.assertEqual(client.get(history).status_code,403)
            self.assertEqual(client.get(url,headers=headers,params={"brand":"xmodel"}).json()["items"],[{"id":cid,"brand":"xmodel","mode":"ai"}])
            self.assertEqual(client.post("/v1/operator/"+cid+"/reply",headers=headers,json={"body":"Hello"}).status_code,201)
            self.assertEqual(client.get(history,headers=headers).json()["messages"][0]["body"],"Hello")
            self.assertEqual(client.get(url,headers=headers,params={"mode":"human"}).json()["items"][0]["id"],cid)
