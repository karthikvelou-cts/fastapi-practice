# Bedrock × Jira × FastAPI × Vue 3 — Automated Test Suite

End-to-end automated tests for a stack that integrates **AWS Bedrock** (AI),
**Jira** (ticketing), **FastAPI** (backend), **Vue 3** (frontend), and **SSO**
(authentication).

## Design

Request-handling logic lives in pure functions in `app/main.py` (dict in,
dict out, raises `HTTPError` on failure). A thin FastAPI wrapper
(`build_fastapi_app`) is provided for production deployment. Tests exercise
the pure handlers directly through an in-process client that mimics the
`httpx` / `TestClient` API — so the suite runs with only **PyJWT** as a
non-stdlib dependency.

## Layout

```
test_suite/
├── app/
│   ├── main.py                       Pure handlers + FastAPI wrapper
│   └── test_client.py                In-process client (httpx-like API)
├── mocks/clients.py                  Bedrock / Jira / SSO stand-ins
├── tests/
│   ├── support.py                    Logger + auth helper
│   ├── test_scenario_1_sso.py        SSO login & JWT lifecycle (7 tests)
│   ├── test_scenario_2_bedrock.py    Bedrock inference & failure modes (6 tests)
│   ├── test_scenario_3_jira.py       Jira create/update/close/audit (5 tests)
│   └── test_scenario_4_e2e.py        Full user journey (3 tests)
├── logs/test_run.log                 Human-readable per-test log
├── reports/
│   ├── summary.json                  Machine-readable results
│   └── summary.txt                   Printable summary
├── run_tests.py                      Entrypoint
└── README.md
```

## Running

```bash
pip install pyjwt              # only non-stdlib dependency
cd test_suite
python3 run_tests.py
```

For production deployment of the FastAPI app, additionally install
`fastapi uvicorn` and call `build_fastapi_app(bedrock, jira)`.

## Coverage by scenario (21 tests total)

| # | Scenario | Tests |
|---|----------|-------|
| 1 | SSO login & JWT | happy path • invalid IdP token • missing token • valid token reuse • expired token • tampered token • Vue storage contract |
| 2 | Bedrock integration | happy path • auth required • model ID forwarding • timeout → 504 • generic error → 502 • slow-but-successful |
| 3 | Jira automation | auto-create on issue • no-create on benign • update sync • close transition • audit trail of actor |
| 4 | End-to-end | full happy path + cross-component consistency • benign E2E • Bedrock outage isolation |

## Mock data

- **Bedrock** — `MockBedrockClient.script("substring", {"output_text": ..., "issue_detected": ...})`
  lets each test prescribe responses by prompt substring. Default is benign.
  `raise_timeout = True` simulates a hung model; `latency_seconds` adds delay.
- **Jira** — `MockJiraClient` keeps an in-memory issue dict with realistic
  keys (`OPS-1001…`), timestamps, and a `.calls` audit log for assertions.
- **SSO** — `MockSSOProvider` accepts two seeded users
  (`alice@example.com / p@ss`, `bob@example.com / hunter2`) and returns
  `sso-valid-<uuid>` tokens that the FastAPI callback honours.

## Last run

```
Total: 21  Passed: 21  Failed: 0  Errors: 0  Skipped: 0
```

See `logs/test_run.log`, `reports/summary.json`, and `reports/summary.txt`.
