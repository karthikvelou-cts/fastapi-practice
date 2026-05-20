"""
Application under test.

Design: the request-handling logic lives in plain functions that take and
return dicts. A thin FastAPI wrapper (`build_fastapi_app`) is exposed for
production use; tests exercise the pure handlers directly so the suite has
zero hard dependency on the web framework.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
JWT_SECRET = os.getenv("JWT_SECRET", "test-secret-key-do-not-use-in-prod")
JWT_ALGO = "HS256"
JWT_TTL_MINUTES = 60


# --------------------------------------------------------------------------- #
# Exceptions used by handlers (mapped to HTTP status by the wrapper)
# --------------------------------------------------------------------------- #
class HTTPError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


# --------------------------------------------------------------------------- #
# Auth helpers
# --------------------------------------------------------------------------- #
def issue_jwt(email: str) -> dict:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=JWT_TTL_MINUTES)
    payload = {"sub": email, "iat": int(now.timestamp()), "exp": int(exp.timestamp())}
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)
    return {"access_token": token, "token_type": "bearer", "expires_in": JWT_TTL_MINUTES * 60}


def require_user(authorization: Optional[str]) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPError(401, "Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except jwt.ExpiredSignatureError:
        raise HTTPError(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPError(401, "Invalid token")
    return payload["sub"]


# --------------------------------------------------------------------------- #
# Handlers (pure: dict in, dict out)
# --------------------------------------------------------------------------- #
def handle_sso_callback(body: dict) -> dict:
    sso_token = body.get("sso_token", "")
    email = body.get("email", "")
    if not sso_token.startswith("sso-valid-"):
        raise HTTPError(401, "SSO token rejected")
    if not email:
        raise HTTPError(400, "email required")
    return issue_jwt(email)


def handle_me(authorization: Optional[str]) -> dict:
    user = require_user(authorization)
    return {"email": user}


def handle_infer(body: dict, authorization: Optional[str], *, bedrock, jira) -> dict:
    user = require_user(authorization)
    prompt = body.get("prompt", "")
    model_id = body.get("model_id", "anthropic.claude-3-sonnet-20240229-v1:0")

    try:
        bedrock_result = bedrock.invoke_model(modelId=model_id, prompt=prompt)
    except TimeoutError as exc:
        raise HTTPError(504, f"Bedrock timeout: {exc}")
    except Exception as exc:
        raise HTTPError(502, f"Bedrock error: {exc}")

    output: str = bedrock_result["output_text"]
    issue_detected: bool = bool(bedrock_result.get("issue_detected", False))

    ticket = None
    if issue_detected:
        ticket = jira.create_issue(
            project="OPS",
            summary=f"AI-detected issue from {user}",
            description=output,
            reporter=user,
        )
    return {"output": output, "issue_detected": issue_detected, "jira_ticket": ticket}


def handle_jira_update(ticket_id: str, body: dict, authorization: Optional[str], *, jira) -> dict:
    user = require_user(authorization)
    return jira.update_issue(ticket_id, fields=body, actor=user)


def handle_jira_close(ticket_id: str, authorization: Optional[str], *, jira) -> dict:
    user = require_user(authorization)
    return jira.transition_issue(ticket_id, transition="Done", actor=user)


# --------------------------------------------------------------------------- #
# Optional FastAPI wrapper (only imported when fastapi is available)
# --------------------------------------------------------------------------- #
def build_fastapi_app(bedrock_client: Any, jira_client: Any):  # pragma: no cover
    """Production wrapper. Not exercised by the test harness."""
    from fastapi import Depends, FastAPI, Header, HTTPException

    app = FastAPI(title="Bedrock x Jira Integration")

    def _auth(authorization: Optional[str] = Header(default=None)) -> str:
        try:
            return require_user(authorization)
        except HTTPError as e:
            raise HTTPException(e.status, e.detail)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/auth/sso/callback")
    def sso_cb(body: dict):
        try:
            return handle_sso_callback(body)
        except HTTPError as e:
            raise HTTPException(e.status, e.detail)

    @app.get("/auth/me")
    def me(user: str = Depends(_auth)):
        return {"email": user}

    @app.post("/ai/infer")
    def infer(body: dict, authorization: Optional[str] = Header(default=None)):
        try:
            return handle_infer(body, authorization, bedrock=bedrock_client, jira=jira_client)
        except HTTPError as e:
            raise HTTPException(e.status, e.detail)

    @app.patch("/jira/{ticket_id}")
    def jira_update(ticket_id: str, body: dict, authorization: Optional[str] = Header(default=None)):
        try:
            return handle_jira_update(ticket_id, body, authorization, jira=jira_client)
        except HTTPError as e:
            raise HTTPException(e.status, e.detail)

    @app.post("/jira/{ticket_id}/close")
    def jira_close(ticket_id: str, authorization: Optional[str] = Header(default=None)):
        try:
            return handle_jira_close(ticket_id, authorization, jira=jira_client)
        except HTTPError as e:
            raise HTTPException(e.status, e.detail)

    return app
