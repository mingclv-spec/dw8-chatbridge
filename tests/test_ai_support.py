import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from ai_support import answer

class AISupportTests(unittest.TestCase):
    def test_grounding_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_AI_KEY":"test", "CHATBRIDGE_AI_MODEL":"test-model",
            "CHATBRIDGE_KNOWLEDGE_DIR":tmp,
            # answer() reserves AI budget through app.db(); without this the
            # test wrote chatbridge.db into the working directory (the checkout).
            "CHATBRIDGE_DB":tmp+"/test.db"
        }), patch("ai_support.httpx.post") as post:
            Path(tmp,"xmodel.txt").write_text("Chinese support", encoding="utf-8")
            response = Mock()
            response.json.return_value = {"choices":[{"message":{"content":"您好"}}]}
            post.return_value = response
            self.assertIsNone(answer("ultraai","Hello"))
            self.assertIsNone(answer("xmodel","My password is 123"))
            post.assert_not_called()
            self.assertEqual(answer("xmodel","Hello"),"您好")
            self.assertIn("Chinese support",post.call_args.kwargs["json"]["messages"][0]["content"])
            response.json.return_value = {"choices":[{"message":{"content":"HANDOFF"}}]}
            self.assertIsNone(answer("xmodel","Hello"))
