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

    def test_provider_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_AI_KEY":"test", "CHATBRIDGE_AI_MODEL":"test-model",
            "CHATBRIDGE_KNOWLEDGE_DIR":tmp, "CHATBRIDGE_DB":tmp+"/test.db"
        }), patch("ai_support.httpx.post") as post:
            Path(tmp,"dw8.txt").write_text("DW8 facts", encoding="utf-8")
            response = Mock()
            response.json.return_value = {"choices":[{"message":{"content":"Hi"}}]}
            post.return_value = response
            # Default stays OpenAI with its own output-limit field.
            os.environ.pop("CHATBRIDGE_AI_URL", None)
            self.assertEqual(answer("dw8","Hello"),"Hi")
            self.assertEqual(post.call_args.args[0],"https://api.openai.com/v1/chat/completions")
            self.assertIn("max_completion_tokens", post.call_args.kwargs["json"])
            # An OpenAI-compatible provider gets its URL and max_tokens.
            os.environ["CHATBRIDGE_AI_URL"] = "https://api.deepseek.com/chat/completions"
            self.assertEqual(answer("dw8","Hello"),"Hi")
            self.assertEqual(post.call_args.args[0],"https://api.deepseek.com/chat/completions")
            self.assertIn("max_tokens", post.call_args.kwargs["json"])
            self.assertNotIn("max_completion_tokens", post.call_args.kwargs["json"])
            # A plain-http URL is refused before the key is ever sent.
            post.reset_mock()
            os.environ["CHATBRIDGE_AI_URL"] = "http://api.deepseek.com/chat/completions"
            self.assertIsNone(answer("dw8","Hello"))
            post.assert_not_called()
