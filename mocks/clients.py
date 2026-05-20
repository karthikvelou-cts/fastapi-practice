"""
Mock clients used to stand in for AWS Bedrock, Jira, and the SSO IdP.

Each mock records its calls so tests can assert on interaction patterns
in addition to return values.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any


class MockBedrockClient:
    """In-memory stand-in for boto3 bedrock-runtime client."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.scripted_responses: dict[str, dict] = {}
        self.raise_timeout: bool = False
        self.latency_seconds: float = 0.0

    def script(self, prompt_substring: str, response: dict) -> None:
        self.scripted_responses[prompt_substring] = response

    def invoke_model(self, modelId: str, prompt: str) -> dict:
        self.calls.append({"modelId": modelId, "prompt": prompt, "at": datetime.now(timezone.utc)})
        if self.latency_seconds:
            time.sleep(self.latency_seconds)
        if self.raise_timeout:
            raise TimeoutError("Bedrock invocation timed out after 30s")

        for needle, resp in self.scripted_responses.items():
            if needle in prompt:
                return resp

        # Default benign response
        return {
            "output_text": f"OK: processed '{prompt[:40]}'",
            "issue_detected": False,
            "model_id": modelId,
        }


class MockJiraClient:
    """In-memory stand-in for a Jira REST client."""

    def __init__(self) -> None:
        self.issues: dict[str, dict] = {}
        self.calls: list[dict] = []
        self._counter = 1000

    def create_issue(self, project: str, summary: str, description: str, reporter: str) -> dict:
        self._counter += 1
        key = f"{project}-{self._counter}"
        now = datetime.now(timezone.utc).isoformat()
        issue = {
            "key": key,
            "project": project,
            "summary": summary,
            "description": description,
            "reporter": reporter,
            "status": "To Do",
            "created_at": now,
            "updated_at": now,
        }
        self.issues[key] = issue
        self.calls.append({"action": "create", "key": key, "reporter": reporter})
        return issue

    def update_issue(self, key: str, fields: dict, actor: str) -> dict:
        if key not in self.issues:
            raise KeyError(f"Unknown ticket {key}")
        self.issues[key].update(fields)
        self.issues[key]["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.calls.append({"action": "update", "key": key, "fields": fields, "actor": actor})
        return self.issues[key]

    def transition_issue(self, key: str, transition: str, actor: str) -> dict:
        if key not in self.issues:
            raise KeyError(f"Unknown ticket {key}")
        self.issues[key]["status"] = transition
        self.issues[key]["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.calls.append({"action": "transition", "key": key, "to": transition, "actor": actor})
        return self.issues[key]


class MockSSOProvider:
    """Stand-in for an external SSO/IdP."""

    def __init__(self) -> None:
        self.users = {"alice@example.com": "p@ss", "bob@example.com": "hunter2"}

    def login(self, email: str, password: str) -> str:
        if self.users.get(email) != password:
            raise PermissionError("Bad credentials")
        return f"sso-valid-{uuid.uuid4().hex[:12]}"
