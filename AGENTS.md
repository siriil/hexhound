# Hexhound — Agent Guide

Hexhound is a local-first autonomous AI pentesting tool. This file is the quick reference for AI
coding agents that want to **use** Hexhound to run security scans or **work on** its source.

## Using Hexhound from an agent

Workflow packs live in [`skills/`](skills). Point the agent at the relevant `SKILL.md`, or copy the
folder into the agent's skills directory:

- `penetration-testing-with-hexhound` — run a headless pentest against code, URLs, domains, or IPs
- `fix-security-vulnerabilities-with-hexhound` — remediate findings and re-run to verify
- `ci-security-scanning-with-hexhound` — add scanning to a CI/CD pipeline
- `application-security-testing` — whole-product AppSec review
- `web-app-penetration-testing` — black-box test of a live web app
- `api-security-testing` — REST/GraphQL APIs and the OWASP API Security Top 10
- `owasp-top-10-testing` — systematic OWASP Top 10 assessment
- `find-security-vulnerabilities-in-code` — white-box review of a codebase

**Run locally (this build is local-only):**

```bash
export HEXHOUND_LLM="openai/local-model"
export LLM_API_BASE="http://127.0.0.1:11434/v1"
export LLM_API_KEY="local"
uv run hexhound -n -t ./ --scan-mode quick --max-budget 10  # headless; always use -n
```

- Requires Docker running. The sandbox image must already exist locally; this build never pulls it.
- Scans take minutes (`quick`) to hours (`deep`) — run in the background.
- Exit codes (headless): `0` clean, `1` fatal error, `2` vulnerabilities found. A `0` only covers
  what was analyzed — check `run.json` (`status`, `llm_usage.cost` vs the budget) before calling a
  run clean.
- Artifacts in `hexhound_runs/<run-name>/`: `penetration_test_report.md`, `vulnerabilities/*.md`,
  `vulnerabilities.json`, `findings.sarif` (SARIF 2.1.0), `run.json`.
- No telemetry, no update checks, no managed cloud, no subscription OAuth, no web-search provider,
  no remote API-spec fetching, and no viewer email/report relay.
- Only outbound traffic is the configured LLM endpoint and the authorized scan targets.
- Only scan targets the user is authorized to test.

## Working on this source tree

- Python 3.12+, managed with `uv`. Install dev deps: `make dev-install`.
- Lint, format, type-check, and security in one command: `make check-all` (ruff, mypy, bandit).
- Tests: `uv run pytest`.
- Run from source: `uv run hexhound --target <target>`.
- Layout: `hexhound/agents` (agent graph + prompts), `hexhound/tools` (proxy, browser, terminal,
  scanners), `hexhound/runtime` (Docker sandbox), `hexhound/report` (findings, SARIF),
  `hexhound/skills` (internal knowledge packs loaded by the agents — distinct from the consumer
  skills in `skills/`), `hexhound/interface` (CLI/TUI/viewer), `containers/` (sandbox image).
- Rebuild the viewer after changing `hexhound/interface/viewer/frontend/`: `make viewer`. The built
  bundle is stored under `hexhound/interface/viewer/static/`.
