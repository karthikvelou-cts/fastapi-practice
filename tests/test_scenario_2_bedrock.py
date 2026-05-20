"""Scenario 2: AWS Bedrock integration & error handling."""
from __future__ import annotations

import unittest

from app.test_client import InProcessClient
from mocks.clients import MockBedrockClient, MockJiraClient, MockSSOProvider
from tests.support import log, auth_headers_for


class TestBedrockIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.bedrock = MockBedrockClient()
        self.jira = MockJiraClient()
        self.sso = MockSSOProvider()
        self.client = InProcessClient(self.bedrock, self.jira)
        self.headers = auth_headers_for(self.client, self.sso, "alice@example.com", "p@ss")

    def test_2_1_inference_happy_path(self):
        log.info("[S2.1] Bedrock returns parsed output to Vue 3")
        self.bedrock.script("summarize", {
            "output_text": "Summary: system is healthy.",
            "issue_detected": False,
        })
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "summarize today's logs"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["output"], "Summary: system is healthy.")
        self.assertFalse(body["issue_detected"])
        self.assertIsNone(body["jira_ticket"])
        self.assertEqual(len(self.bedrock.calls), 1)
        self.assertEqual(self.bedrock.calls[0]["modelId"],
                         "anthropic.claude-3-sonnet-20240229-v1:0")
        log.info("[S2.1] PASS: Bedrock called once, response shape valid")

    def test_2_2_inference_requires_auth(self):
        log.info("[S2.2] /ai/infer without auth must 401")
        resp = self.client.post("/ai/infer", json={"prompt": "hello"})
        self.assertEqual(resp.status_code, 401)
        log.info("[S2.2] PASS")

    def test_2_3_custom_model_id_is_forwarded(self):
        log.info("[S2.3] Caller-supplied modelId is forwarded to Bedrock")
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "ping", "model_id": "amazon.titan-text-express-v1"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.bedrock.calls[-1]["modelId"], "amazon.titan-text-express-v1")
        log.info("[S2.3] PASS")

    def test_2_4_bedrock_timeout_returns_504(self):
        log.info("[S2.4] Bedrock timeout surfaces as 504 Gateway Timeout")
        self.bedrock.raise_timeout = True
        resp = self.client.post("/ai/infer", json={"prompt": "anything"}, headers=self.headers)
        self.assertEqual(resp.status_code, 504)
        self.assertIn("timeout", resp.json()["detail"].lower())
        log.info("[S2.4] PASS: %s", resp.json()["detail"])

    def test_2_5_bedrock_exception_returns_502(self):
        log.info("[S2.5] Generic Bedrock exception surfaces as 502")
        def boom(**_):
            raise RuntimeError("model overloaded")
        self.bedrock.invoke_model = boom  # type: ignore[assignment]
        resp = self.client.post("/ai/infer", json={"prompt": "anything"}, headers=self.headers)
        self.assertEqual(resp.status_code, 502)
        self.assertIn("overloaded", resp.json()["detail"])
        log.info("[S2.5] PASS")

    def test_2_6_slow_bedrock_still_succeeds(self):
        log.info("[S2.6] Latency under threshold still returns 200")
        self.bedrock.latency_seconds = 0.1
        resp = self.client.post("/ai/infer", json={"prompt": "slow request"},
                                headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        log.info("[S2.6] PASS: 200 after %.2fs latency", self.bedrock.latency_seconds)
