---
name: ci-security-scanning-with-hexhound
metadata:
  author: Hexhound
---

# Set up Hexhound in CI/CD

This build gates changes with the self-hosted Hexhound CLI running in your own CI runner. Scans stay
entirely within your infrastructure.

# Workflow

Run a diff-scoped Hexhound scan on every change: only changed files are tested, `quick` mode keeps it
fast, and exit code `2` fails the build when validated vulnerabilities are found.

## Generic pipeline

Install Hexhound from the checked-out source tree, then run it headless:

```yaml
security-scan:
  stage: test
  variables:
    HEXHOUND_LLM: $HEXHOUND_LLM
    LLM_API_KEY: $LLM_API_KEY
  script:
    - pip install .
    - hexhound -n -t ./ --scan-mode quick --max-budget 10
```

The runner needs Docker access and the local `hexhound-sandbox:latest` image.

Notes:
- In CI/headless runs Hexhound automatically scopes to the changed files (`--scope-mode auto`). If diff
  resolution fails, fetch the base branch or set `--diff-base` explicitly.
- Exit codes: `0` pass, `2` vulnerabilities found (fails the job), `1` setup error. Add `--fail-on high`
  to fail only on high/critical findings; lower ones are still reported, so a passing job is not a
  finding-free report.
- **Size the budget so the scan completes — do not let it fail open.** A `0` exit means "no validated
  vulnerabilities in what was analyzed"; if `--max-budget` is hit before the diff is fully covered, the
  scan wraps up early and can still exit `0`. Check `hexhound_runs/<run>/run.json`: a hard budget stop
  leaves `status: "stopped"`. A run that wraps up on a budget *warning* still calls `finish_scan` and
  records `"completed"`, so also compare `llm_usage.cost` against `--max-budget`.

## Completion gate

Add an explicit check so a stopped run fails the pipeline:

```bash
run_json=$(ls -t hexhound_runs/*/run.json | head -1)
status=$(jq -r .status "$run_json")
if [ "$status" != "completed" ]; then
  echo "Hexhound run status is '$status' — the scan did not complete (likely budget exhausted)." >&2
  exit 1
fi
```

## SARIF

Hexhound writes SARIF 2.1.0 to `hexhound_runs/<run>/findings.sarif`; feed it to any code-scanning or
ASPM system that accepts SARIF.

## Diff base resolution

```bash
BASE_BRANCH="${CI_MERGE_REQUEST_TARGET_BRANCH_NAME:-}"
if [ -z "$BASE_BRANCH" ]; then
  BASE_BRANCH=$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)
  BASE_BRANCH="${BASE_BRANCH#origin/}"
fi
DIFF_BASE="origin/${BASE_BRANCH:-main}"
if ! git rev-parse --verify --quiet "$DIFF_BASE" >/dev/null; then
  echo "Cannot resolve diff base '$DIFF_BASE'. Fetch the base branch or set --diff-base explicitly." >&2
  exit 1
fi
hexhound -n -t ./ --scan-mode quick --scope-mode diff --diff-base "$DIFF_BASE" --max-budget 10
```

Gate the pipeline on the exit code (see the budget/fail-open caveat above — give the scan enough
budget to finish). Schedule `standard` scans nightly and `deep` scans for release candidates.

---

Scans stay on your runner; only the configured LLM endpoint and the authorized targets receive traffic.
