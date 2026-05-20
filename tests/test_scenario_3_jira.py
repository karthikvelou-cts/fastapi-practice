"""Scenario 3: Jira ticket automation."""
from __future__ import annotations

import unittest

from app.test_client import InProcessClient
from mocks.clients import MockBedrockClient, MockJiraClient, MockSSOProvider
from tests.support import log, auth_headers_for


class TestJiraAutomation(unittest.TestCase):
    def setUp(self) -> None:
        self.bedrock = MockBedrockClient()
        self.jira = MockJiraClient()
        self.sso = MockSSOProvider()
        self.client = InProcessClient(self.bedrock, self.jira)
        self.headers = auth_headers_for(self.client, self.sso, "alice@example.com", "p@ss")

    def test_3_1_ticket_created_when_issue_detected(self):
        log.info("[S3.1] Issue-detecting Bedrock response triggers Jira create")
        self.bedrock.script("CPU spike", {
            "output_text": "Detected sustained CPU > 95% on node-7.",
            "issue_detected": True,
        })
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "Investigate CPU spike on node-7"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["issue_detected"])
        self.assertIsNotNone(body["jira_ticket"])
        ticket = body["jira_ticket"]
        self.assertTrue(ticket["key"].startswith("OPS-"))
        self.assertEqual(ticket["reporter"], "alice@example.com")
        self.assertEqual(ticket["status"], "To Do")
        self.assertIn("CPU", ticket["description"])
        self.assertIn(ticket["key"], self.jira.issues)
        log.info("[S3.1] PASS: created %s", ticket["key"])

    def test_3_2_no_ticket_when_no_issue(self):
        log.info("[S3.2] Benign Bedrock output must NOT create a ticket")
        resp = self.client.post(
            "/ai/infer",
            json={"prompt": "everything ok?"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.json()["jira_ticket"])
        self.assertEqual(self.jira.issues, {})
        log.info("[S3.2] PASS")

    def test_3_3_ticket_update_syncs_metadata(self):
        log.info("[S3.3] PATCH /jira/{key} updates fields & timestamps")
        self.bedrock.script("disk full", {
            "output_text": "Disk usage > 90%.",
            "issue_detected": True,
        })
        created = self.client.post(
            "/ai/infer",
            json={"prompt": "disk full on db-1"},
            headers=self.headers,
        ).json()["jira_ticket"]
        original_updated = created["updated_at"]

        resp = self.client.patch(
            f"/jira/{created['key']}",
            json={"priority": "High", "assignee": "ops-oncall"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        updated = resp.json()
        self.assertEqual(updated["priority"], "High")
        self.assertEqual(updated["assignee"], "ops-oncall")
        self.assertGreaterEqual(updated["updated_at"], original_updated)
        log.info("[S3.3] PASS: fields synced, updated_at advanced")

    def test_3_4_ticket_close_transitions_status(self):
        log.info("[S3.4] POST /jira/{key}/close transitions to Done")
        self.bedrock.script("memory leak", {
            "output_text": "Memory growth detected.",
            "issue_detected": True,
        })
        key = self.client.post(
            "/ai/infer", json={"prompt": "memory leak suspected"}, headers=self.headers,
        ).json()["jira_ticket"]["key"]

        resp = self.client.post(f"/jira/{key}/close", headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "Done")
        self.assertEqual(self.jira.issues[key]["status"], "Done")
        log.info("[S3.4] PASS: %s -> Done", key)

    def test_3_5_jira_call_log_records_actor(self):
        log.info("[S3.5] Jira interaction log captures actor for audit")
        self.bedrock.script("anomaly", {
            "output_text": "Anomaly observed.",
            "issue_detected": True,
        })
        key = self.client.post(
            "/ai/infer", json={"prompt": "anomaly"}, headers=self.headers,
        ).json()["jira_ticket"]["key"]
        self.client.patch(f"/jira/{key}", json={"label": "urgent"}, headers=self.headers)
        self.client.post(f"/jira/{key}/close", headers=self.headers)

        actions = [c["action"] for c in self.jira.calls]
        self.assertEqual(actions, ["create", "update", "transition"])
        for c in self.jira.calls:
            actor = c.get("actor") or c.get("reporter")
            self.assertEqual(actor, "alice@example.com")
        log.info("[S3.5] PASS: full audit trail captured")
