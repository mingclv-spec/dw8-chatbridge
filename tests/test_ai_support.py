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

    def test_plain_text(self):
        from ai_support import plain_text
        cases = {
            "The Mac mini M6 is **A$135 per month, excluding GST**.": "The Mac mini M6 is A$135 per month, excluding GST.",
            "A·01 每月 **¥600**，另加 __10%__ 服务费。": "A·01 每月 ¥600，另加 10% 服务费。",
            "Use `xmodel.cc` or *the* site.": "Use xmodel.cc or the site.",
            "## Prices\n- A·01: ¥600": "Prices\n- A·01: ¥600",
            "See [Terms](https://xmodel.cc/terms.html).": "See Terms (https://xmodel.cc/terms.html).",
            "2 * 3 = 6 and file_name stays": "2 * 3 = 6 and file_name stays",
        }
        for raw, expected in cases.items():
            self.assertEqual(plain_text(raw), expected, raw)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "CHATBRIDGE_AI_KEY":"test", "CHATBRIDGE_AI_MODEL":"m",
            "CHATBRIDGE_KNOWLEDGE_DIR":tmp, "CHATBRIDGE_DB":tmp+"/test.db"
        }), patch("ai_support.httpx.post") as post:
            Path(tmp,"ultraai.txt").write_text("facts", encoding="utf-8")
            response = Mock()
            response.json.return_value = {"choices":[{"message":{"content":"It is **A$135**."}}]}
            post.return_value = response
            self.assertEqual(answer("ultraai","Price?"), "It is A$135.")
            self.assertIn("plain text only", post.call_args.kwargs["json"]["messages"][0]["content"])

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
