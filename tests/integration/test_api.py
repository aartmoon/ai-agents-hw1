import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from console_agent.llm.client import LMStudio
from console_agent.security.schema import tool_definitions


class ApiTests(unittest.TestCase):
    @patch.dict(os.environ, {"LM_STUDIO_MODEL": "example/model"}, clear=True)
    def test_lm_studio_http_contract(self):
        body = io.BytesIO(
            json.dumps(
                {
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "a",
                                        "type": "function",
                                        "function": {
                                            "name": "read_file",
                                            "arguments": '{"path":"order.py"}',
                                        },
                                    }
                                ],
                            },
                        }
                    ]
                }
            ).encode()
        )
        with patch("urllib.request.urlopen", return_value=body) as request:
            message = LMStudio().complete(
                [{"role": "user", "content": "task"}], tool_definitions("execution")
            )
        args = request.call_args.args[0]
        self.assertEqual(args.full_url, "http://127.0.0.1:1234/v1/chat/completions")
        self.assertIsNone(args.get_header("Authorization"))
        payload = json.loads(args.data)
        self.assertEqual(payload["model"], "example/model")
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertNotIn("provider", payload)
        self.assertTrue(any(t["function"]["name"] == "Bash" for t in payload["tools"]))
        self.assertEqual(message["tool_calls"][0]["id"], "a")

    @patch.dict(os.environ, {}, clear=True)
    def test_api_error_is_actionable(self):
        error = urllib.error.HTTPError("http://127.0.0.1:1234/v1", 404, "missing", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
                LMStudio().complete([], [])

    def test_incomplete_model_response_is_rejected(self):
        for reason in ("length", "content_filter", "error", None):
            with self.subTest(reason=reason), self.assertRaisesRegex(RuntimeError, "finish_reason"):
                LMStudio.validate_response(
                    {
                        "choices": [
                            {
                                "finish_reason": reason,
                                "message": {"role": "assistant", "content": "Готово"},
                            }
                        ]
                    }
                )

    def test_malformed_and_empty_api_responses_are_rejected(self):
        valid_call = {
            "id": "one",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path":"order.py"}'},
        }
        for data in (
            {},
            {"choices": []},
            {"choices": [{"message": {}}]},
            {
                "choices": [
                    {"finish_reason": "stop", "message": {"role": "assistant", "content": " "}}
                ]
            },
            {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {"role": "assistant", "tool_calls": []},
                    }
                ]
            },
            {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {"role": "assistant", "tool_calls": [valid_call, valid_call]},
                    }
                ]
            },
        ):
            with self.subTest(data=data), self.assertRaises(RuntimeError):
                LMStudio.validate_response(data)

    def test_reasoning_metadata_is_preserved(self):
        message = {
            "role": "assistant",
            "content": "Готово",
            "reasoning_details": [{"type": "reasoning.encrypted", "data": "provider-state"}],
        }
        result = LMStudio.validate_response(
            {"choices": [{"finish_reason": "stop", "message": message}]}
        )
        self.assertEqual(result, message)
        self.assertIsNot(result, message)

    @patch.dict(os.environ, {}, clear=True)
    def test_local_defaults_and_remote_url_rejection(self):
        client = LMStudio()
        self.assertEqual(client.model, "qwen_qwen3.5-2b")
        with patch.dict(os.environ, {"LM_STUDIO_BASE_URL": "https://openrouter.ai/api/v1"}):
            with self.assertRaises(ValueError):
                LMStudio()
