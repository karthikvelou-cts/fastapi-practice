"""Scenario 1: SSO login flow & JWT lifecycle."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

import jwt

from app.main import JWT_ALGO, JWT_SECRET
from app.test_client import InProcessClient
from mocks.clients import MockBedrockClient, MockJiraClient, MockSSOProvider
from tests.support import log


class TestSSOLoginFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.bedrock = MockBedrockClient()
        self.jira = MockJiraClient()
        self.sso = MockSSOProvider()
        self.client = InProcessClient(self.bedrock, self.jira)

    def test_1_1_sso_login_issues_valid_jwt(self):
        log.info("[S1.1] SSO -> JWT exchange happy path")
        sso_token = self.sso.login("alice@example.com", "p@ss")
        self.assertTrue(sso_token.startswith("sso-valid-"))

        resp = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "alice@example.com"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["expires_in"], 3600)

        payload = jwt.decode(body["access_token"], JWT_SECRET, algorithms=[JWT_ALGO])
        self.assertEqual(payload["sub"], "alice@example.com")
        self.assertGreater(payload["exp"], payload["iat"])
        log.info("[S1.1] PASS: JWT issued for %s", payload["sub"])

    def test_1_2_sso_rejects_invalid_idp_token(self):
        log.info("[S1.2] Invalid SSO token must be rejected")
        resp = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": "forged-token", "email": "evil@example.com"},
        )
        self.assertEqual(resp.status_code, 401)
        self.assertIn("rejected", resp.json()["detail"].lower())
        log.info("[S1.2] PASS")

    def test_1_3_protected_endpoint_requires_token(self):
        log.info("[S1.3] /auth/me without bearer header must 401")
        resp = self.client.get("/auth/me")
        self.assertEqual(resp.status_code, 401)
        log.info("[S1.3] PASS")

    def test_1_4_protected_endpoint_accepts_valid_token(self):
        log.info("[S1.4] /auth/me with valid bearer returns user")
        sso_token = self.sso.login("alice@example.com", "p@ss")
        token = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "alice@example.com"},
        ).json()["access_token"]

        resp = self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"email": "alice@example.com"})
        log.info("[S1.4] PASS")

    def test_1_5_expired_token_is_rejected(self):
        log.info("[S1.5] Expired JWT must be rejected")
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        expired = jwt.encode(
            {"sub": "alice@example.com", "iat": int(past.timestamp()) - 60,
             "exp": int(past.timestamp())},
            JWT_SECRET, algorithm=JWT_ALGO,
        )
        resp = self.client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
        self.assertEqual(resp.status_code, 401)
        self.assertIn("expired", resp.json()["detail"].lower())
        log.info("[S1.5] PASS")

    def test_1_6_tampered_token_is_rejected(self):
        log.info("[S1.6] Token signed with wrong secret must be rejected")
        bogus = jwt.encode({"sub": "mallory@example.com"}, "wrong-secret", algorithm=JWT_ALGO)
        resp = self.client.get("/auth/me", headers={"Authorization": f"Bearer {bogus}"})
        self.assertEqual(resp.status_code, 401)
        log.info("[S1.6] PASS")

    def test_1_7_frontend_storage_contract(self):
        log.info("[S1.7] Vue 3 storage contract simulation (reuse token across calls)")
        sso_token = self.sso.login("alice@example.com", "p@ss")
        token = self.client.post(
            "/auth/sso/callback",
            json={"sso_token": sso_token, "email": "alice@example.com"},
        ).json()["access_token"]

        # Simulates a Pinia store / sessionStorage entry on the Vue side.
        frontend_store = {"access_token": token}
        headers = {"Authorization": f"Bearer {frontend_store['access_token']}"}

        for i in range(3):
            r = self.client.get("/auth/me", headers=headers)
            self.assertEqual(r.status_code, 200, f"call {i} failed: {r.text}")
        log.info("[S1.7] PASS: token reused across 3 calls")
