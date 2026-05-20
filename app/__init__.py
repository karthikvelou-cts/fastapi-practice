"""Package entrypoint for the example app.

This module exposes a top-level ASGI application named ``main`` so the
package can be started with ``uvicorn app:main`` in development.

The real application factory lives in :mod:`app.main` as ``build_fastapi_app``
and is intentionally optional (tests exercise the pure handlers directly).
Here we wire lightweight mocks for local runs.
"""
from __future__ import annotations

from .main import build_fastapi_app
from mocks.clients import MockBedrockClient, MockJiraClient


# Create simple in-memory clients for local development. Tests import handlers
# directly and do not use this package-level app, so this is safe and low-risk.
_bedrock = MockBedrockClient()
_jira = MockJiraClient()

# Expose the ASGI app under the name expected by the user's uvicorn command.
main = build_fastapi_app(_bedrock, _jira)
