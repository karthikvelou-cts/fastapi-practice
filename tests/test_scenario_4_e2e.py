"""Scenario 4: End-to-end Vue 3 -> FastAPI -> Bedrock -> Jira."""
from __future__ import annotations

import unittest

from app.test_client import InProcessClient
from mocks.clients import MockBedrockClient, MockJiraClient, MockSSOProvider
from tests.support import log


class TestEndToEndWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.bedrock = MockBedrockClient()
        self.jira = MockJiraClient()
        self.sso = MockSSOProvider()
        self.client = InProcessClient(self.bedrock, self.jira)

    def test_4_1_full_happy_path(self):
        log.info("[S4.1] Full E2E happy path")

        # 1. SSO login from Vue 3
        sso_token = self.sso.login("bob@example.com", "hunter2")
        login = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "bob@example.com"},
        )
        self.assertEqual(login.status_code, 200)
        jwt_token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {jwt_token}"}
        log.info("  step 1: SSO login OK, JWT acquired")

        # 2 & 3. Vue 3 submits prompt; FastAPI calls Bedrock
        self.bedrock.script("payment gateway", {
            "output_text": "Payment gateway is returning 500 for 12% of requests.",
            "issue_detected": True,
        })
        infer = self.client.post(
            "/ai/infer",
            json={"prompt": "Investigate payment gateway errors"},
            headers=headers,
        )
        self.assertEqual(infer.status_code, 200)
        body = infer.json()
        log.info("  step 2-3: Bedrock invoked, parsed response received")

        # 4. Jira ticket created
        ticket = body["jira_ticket"]
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket["reporter"], "bob@example.com")
        self.assertIn("Payment gateway", ticket["description"])
        log.info("  step 4: Jira ticket %s created", ticket["key"])

        # 5. Cross-component data consistency
        self.assertEqual(len(self.bedrock.calls), 1)
        self.assertIn(ticket["key"], self.jira.issues)
        stored = self.jira.issues[ticket["key"]]
        self.assertEqual(stored["reporter"], ticket["reporter"])
        self.assertEqual(stored["description"], body["output"])
        self.assertEqual(stored["created_at"], ticket["created_at"])
        log.info("  step 5: data consistent across FastAPI / Bedrock / Jira")
        log.info("[S4.1] PASS")

    def test_4_2_e2e_no_issue_no_ticket(self):
        log.info("[S4.2] E2E benign request creates no ticket")
        sso_token = self.sso.login("alice@example.com", "p@ss")
        jwt_token = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "alice@example.com"},
        ).json()["access_token"]
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "Daily summary of healthy systems"},
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.json()["jira_ticket"])
        self.assertEqual(self.jira.issues, {})
        log.info("[S4.2] PASS")

    def test_4_3_e2e_bedrock_failure_isolates_jira(self):
        log.info("[S4.3] E2E with Bedrock outage: no ticket created")
        self.bedrock.raise_timeout = True
        sso_token = self.sso.login("alice@example.com", "p@ss")
        jwt_token = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "alice@example.com"},
        ).json()["access_token"]
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "anything"},
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        self.assertEqual(resp.status_code, 504)
        self.assertEqual(self.jira.issues, {}, "No ticket should exist after Bedrock failure")
        log.info("[S4.3] PASS: 504 returned, Jira untouched")
