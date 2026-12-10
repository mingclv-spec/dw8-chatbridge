import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

class StaticCacheTests(unittest.TestCase):
    def test_scripts_are_revalidated_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"CHATBRIDGE_DB": tmp + "/test.db"}):
            client = TestClient(app)
            for path in ("/static/chat.js", "/static/admin.js", "/static/widget.js"):
                r = client.get(path)
                self.assertEqual(r.status_code, 200, path)
                self.assertEqual(r.headers.get("cache-control"), "no-cache", path)
                self.assertEqual(r.headers.get("x-content-type-options"), "nosniff", path)
                etag = r.headers.get("etag")
                self.assertTrue(etag, path)
                self.assertEqual(client.get(path, headers={"If-None-Match": etag}).status_code, 304, path)
            # Pages and the API keep no-store.
            self.assertEqual(client.get("/chat").headers.get("cache-control"), "no-store")
            self.assertEqual(client.get("/v1/conversations/x/mode").headers.get("cache-control"), "no-store")
            self.assertEqual(client.get("/health").headers.get("cache-control"), "no-store")

if __name__ == "__main__":
    unittest.main()
