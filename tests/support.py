"""Shared test support: logger, helpers."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)


def _build_logger() -> logging.Logger:
    log = logging.getLogger("test_suite")
    if log.handlers:
        return log
    log.setLevel(logging.DEBUG)

    fh = logging.FileHandler(LOG_DIR / "test_run.log", mode="w")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s"))
    log.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setLevel(logging.INFO)
    sh.setFormatter(logging.Formatter("%(levelname)-7s | %(message)s"))
    log.addHandler(sh)
    return log


log = _build_logger()


def auth_headers_for(client, sso, email: str, password: str) -> dict:
    """Drive full SSO -> JWT exchange and return an Authorization header dict."""
    sso_token = sso.login(email, password)
    resp = client.post(
        "/auth/sso/callback",
        json={"sso_token": sso_token, "email": email},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
