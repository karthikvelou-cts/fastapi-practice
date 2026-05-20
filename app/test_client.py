"""
In-process test client.

Presents the familiar `client.post(path, json=..., headers=...)` API used by
httpx / TestClient, but routes calls directly to the pure handlers in
app.main. No web server, no socket, no extra deps.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from app import main as app_module


@dataclass
class Response:
    status_code: int
    _body: Any

    def json(self) -> Any:
        return self._body

    @property
    def text(self) -> str:
        return repr(self._body)


def _ok(body: Any) -> Response:
    return Response(200, body)


def _err(exc: app_module.HTTPError) -> Response:
    return Response(exc.status, {"detail": exc.detail})


class InProcessClient:
    def __init__(self, bedrock, jira):
        self.bedrock = bedrock
        self.jira = jira

    # --- dispatch ----------------------------------------------------------- #
    def request(
        self,
        method: str,
        path: str,
        json: Optional[dict] = None,
        headers: Optional[dict] = None,
    ) -> Response:
        headers = headers or {}
        auth = headers.get("Authorization") or headers.get("authorization")
        m = method.upper()

        try:
            if m == "GET" and path == "/health":
                return _ok({"status": "ok"})

            if m == "POST" and path == "/auth/sso/callback":
                return _ok(app_module.handle_sso_callback(json or {}))

            if m == "GET" and path == "/auth/me":
                return _ok(app_module.handle_me(auth))

            if m == "POST" and path == "/ai/infer":
                return _ok(app_module.handle_infer(json or {}, auth,
                                                   bedrock=self.bedrock, jira=self.jira))

            mm = re.match(r"^/jira/([^/]+)$", path)
            if m == "PATCH" and mm:
                return _ok(app_module.handle_jira_update(
                    mm.group(1), json or {}, auth, jira=self.jira))

            mm = re.match(r"^/jira/([^/]+)/close$", path)
            if m == "POST" and mm:
                return _ok(app_module.handle_jira_close(
                    mm.group(1), auth, jira=self.jira))

            return Response(404, {"detail": f"no route for {m} {path}"})

        except app_module.HTTPError as e:
            return _err(e)

    # --- sugar -------------------------------------------------------------- #
    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, json=None, headers=None):
        return self.request("POST", path, json=json, headers=headers)

    def patch(self, path, json=None, headers=None):
        return self.request("PATCH", path, json=json, headers=headers)
