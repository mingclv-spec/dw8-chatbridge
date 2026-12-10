import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app

def starts(client, ip=None, n=11):
    headers = {"CF-Connecting-IP": ip} if ip else {}
    return [client.post("/v1/conversations", json={"brand": "dw8"}, headers=headers).status_code for _ in range(n)]

class ClientIPTests(unittest.TestCase):
    def env(self, tmp, trust):
        values = {"CHATBRIDGE_DB": tmp + "/test.db"}
        if trust:
            values["CHATBRIDGE_TRUST_CF_HEADER"] = "1"
        return patch.dict(os.environ, values)

    def test_tunnel_visitors_get_separate_buckets(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp, True), patch("app.time.time", return_value=1800000000):
            os.environ.pop("CHATBRIDGE_TRUST_CF_HEADER_UNUSED", None)
            client = TestClient(app, client=("127.0.0.1", 50000))
            self.assertEqual(starts(client, "203.0.113.7")[-1], 429)
            # A different visitor through the same tunnel is not blocked.
            self.assertEqual(starts(client, "198.51.100.9", 1), [201])
            # IPv6 visitors work too.
            self.assertEqual(starts(client, "2001:db8::1", 1), [201])

    def test_header_ignored_unless_trusted_and_from_loopback(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp, False), patch("app.time.time", return_value=1800000000):
            client = TestClient(app, client=("127.0.0.1", 50000))
            # Trust switched off: rotating the header does not escape the limit.
            codes = [client.post("/v1/conversations", json={"brand": "dw8"},
                                 headers={"CF-Connecting-IP": "203.0.113.%d" % i}).status_code for i in range(11)]
            self.assertEqual(codes[-1], 429)
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp, True), patch("app.time.time", return_value=1800000000):
            client = TestClient(app, client=("192.0.2.50", 50000))
            # Trust on, but the peer is not loopback: header ignored.
            codes = [client.post("/v1/conversations", json={"brand": "dw8"},
                                 headers={"CF-Connecting-IP": "203.0.113.%d" % i}).status_code for i in range(11)]
            self.assertEqual(codes[-1], 429)
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp, True), patch("app.time.time", return_value=1800000000):
            client = TestClient(app, client=("127.0.0.1", 50000))
            # Malformed header falls back to the peer address.
            codes = starts(client, "not-an-ip")
            self.assertEqual(codes[-1], 429)
            self.assertEqual(starts(client, None, 1), [429])

    def test_operator_failures_are_per_visitor(self):
        with tempfile.TemporaryDirectory() as tmp, self.env(tmp, True), patch.dict(os.environ, {"CHATBRIDGE_OPERATOR_TOKEN": "x" * 40}), patch("app.time.time", return_value=1800000000):
            client = TestClient(app, client=("127.0.0.1", 50000))
            bad = {"X-Operator-Token": "wrong", "CF-Connecting-IP": "203.0.113.7"}
            codes = [client.get("/v1/operator/conversations", headers=bad).status_code for _ in range(11)]
            self.assertEqual(codes[-1], 429)
            other = {"X-Operator-Token": "wrong", "CF-Connecting-IP": "198.51.100.9"}
            self.assertEqual(client.get("/v1/operator/conversations", headers=other).status_code, 403)

if __name__ == "__main__":
    unittest.main()
