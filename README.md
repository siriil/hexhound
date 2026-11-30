<p align="center">
  <img src="docs/logo/hexhound.png" alt="Hexhound" width="720">
</p>

<div align="center">

# Hexhound

### Local-first autonomous AI pentesting.

Hexhound runs teams of autonomous security agents that test code, APIs, and deployed applications, validate findings with working proofs of concept, and write a complete report to disk.

</div>

---

## Overview

Hexhound is built for developers and security teams that need fast, repeatable security testing without sending target data to a managed service. Every scan runs on your machine inside a Docker sandbox, uses the LLM endpoint you configure, and writes its evidence locally.

**Key capabilities**

- **Full pentesting toolkit** — reconnaissance, exploitation, and validation out of the box
- **Multi-agent orchestration** — specialized agents collaborate on one target
- **Real exploit validation** — working PoCs instead of static-analysis guesses
- **Actionable reporting** — severity, impact, evidence, and remediation per finding
- **Local dashboard** — live run view and bilingual PDF export (English / Spanish)

## Requirements

- Docker running locally
- Python 3.12+
- An LLM API key from any supported provider (OpenAI, Anthropic, Google, local Ollama/vLLM, and others)

## Quick Start

```bash
# Install from this source tree
uv sync

# Configure your LLM endpoint (example: local Ollama / vLLM / LM Studio)
export HEXHOUND_LLM="openai/local-model"
export LLM_API_BASE="http://127.0.0.1:11434/v1"
export LLM_API_KEY="local"

# Run your first assessment
uv run hexhound --target ./app-directory
```

> [!NOTE]
> The sandbox image must already exist locally; this build never pulls it. Build it with
> `docker build -t hexhound-sandbox:latest -f containers/Dockerfile .`
> (or set `HEXHOUND_IMAGE`). Results are saved to `hexhound_runs/<run-name>`.

### Updating

This build has no self-update command and performs no update checks. Update it from the source
checkout you installed it from:

```bash
uv sync --upgrade
```

### CheatSheet

End-to-end example: load the environment, configure an OpenAI-compatible endpoint, run a quick
multi-target scan, inspect the run, and open the report.

```bash
set -a && . ./.env && set +a

export OPENCODE_API_KEY="oc_sk_XXXX"
export HEXHOUND_LLM="openai/deepseek-v4.1-flash"
export LLM_API_BASE="https://opencode.ai/inference/go/openai/v1"
export LLM_API_KEY="$OPENCODE_API_KEY"
export HEXHOUND_API_TYPE="chat_completions"
export LLM_EXTRA_HEADERS="{\"x-opencode-session\":\"strix-$(date +%s)\",\"User-Agent\":\"strix-agent/1.0\"}"
export HEXHOUND_REASONING_EFFORT="high"
export HEXHOUND_CACHE_BLOCK_TOKENS="64"

.venv/bin/hexhound -n --target https://example.com --target ./project --scan-mode quick

# Cada auditoría crea hexhound_runs/<run-name>/
jq '.status, .llm_usage.cost' hexhound_runs/<run-name>/run.json

# report
.venv/bin/hexhound view <run-name> --port 8765
```

---

## Local-only build

Hexhound is hardened for internal networks. It sends no telemetry, performs no update checks, and
does not download code or Docker images. The only outbound traffic is to the LLM endpoint you
configure and to the targets you explicitly ask it to test.

- PostHog/Scarf telemetry removed.
- LiteLLM forced to its bundled model-cost map, with telemetry disabled.
- OpenAI Agents tracing disabled.
- No managed cloud CLI, subscription OAuth, web-search providers, remote API-spec fetching, or
  viewer email/report relays.
- The sandbox image must already exist locally (`docker build -t hexhound-sandbox:latest -f containers/Dockerfile .`,
  or set `HEXHOUND_IMAGE`).

## Local Web Viewer

Every scan writes its results to disk as it runs. Open them in the local dashboard:

```bash
# Open the most recent run
uv run hexhound view

# ...or open a specific run by name
uv run hexhound view my-run-name

# Expose the viewer on all IPv4 interfaces at a fixed port
uv run hexhound view --host 0.0.0.0 --port 8080 --no-open
```

The dashboard shows findings, a live map of the agent team, and past runs. It exports the complete
vulnerability report to PDF in English or Spanish. Nothing leaves your machine, and the UI ships
prebuilt. The viewer binds to `127.0.0.1` by default and prints a tokened link that grants access
to the run, so share it carefully.

See [`docs/usage/viewer.mdx`](docs/usage/viewer.mdx) for options and remote access.

---

## Usage Examples

### Basic usage

```bash
# Scan a local codebase
uv run hexhound --target ./app-directory

# Review a source repository
uv run hexhound --target https://git.example.com/org/repo

# Black-box web application assessment
uv run hexhound --target https://your-app.com
```

### API testing (OpenAPI / Swagger / Postman)

Point Hexhound at an API contract and it tests every declared endpoint instead of crawling for
them. Pair the spec with the live base URL so the agent knows where to send traffic:

```bash
uv run hexhound --target ./openapi.yaml --target https://api.your-app.com
uv run hexhound --target ./collection.postman_collection.json --target https://api.your-app.com
```

### Advanced scenarios

```bash
# Grey-box authenticated testing
uv run hexhound --target https://your-app.com \
  --instruction "Perform authenticated testing using credentials: user:pass"

# Multi-target testing (source code + deployed app)
uv run hexhound -t https://git.example.com/org/app -t https://your-app.com

# Targets from a file, one target per non-empty, non-comment line
uv run hexhound --target-list ./targets.txt
```

See [`docs/usage/cli.mdx`](docs/usage/cli.mdx) for every option, including scan modes, diff scope,
instruction files, and budgets.

### Headless mode

Run Hexhound programmatically without the interactive UI using `-n/--non-interactive`. The CLI
prints findings and the final report before exiting, and returns a non-zero code when
vulnerabilities are found.

```bash
uv run hexhound -n --target https://your-app.com
```

### Configuration

```bash
export HEXHOUND_LLM="openai/local-model"
export LLM_API_BASE="http://127.0.0.1:11434/v1"  # Ollama, LM Studio, vLLM, etc.
export LLM_API_KEY="local"                        # whatever your endpoint expects
```

> [!NOTE]
> Hexhound saves your configuration to `~/.hexhound/cli-config.json`, so you don't have to re-enter
> it on every run. See [`docs/advanced/configuration.mdx`](docs/advanced/configuration.mdx) for
> every environment variable.

#### Connect your own MCP servers

Hexhound can connect to Model Context Protocol (MCP) servers you list and expose their tools to
the agent during a run. Create `~/.hexhound/mcp-servers.json` with a JSON list of local `stdio`
servers or remote `http` servers:

```json
[
  {
    "name": "internal",
    "transport": "http",
    "url": "https://mcp.internal.example.com/",
    "auth": { "kind": "bearer", "token": "your-token" },
    "allowed_tools": ["list_issues"]
  }
]
```

Each server's tools are namespaced by `name`, for example `internal_list_issues`. See
[`docs/integrations/mcp.mdx`](docs/integrations/mcp.mdx) for the full schema, tool filtering, and
`stdio` servers.

#### Recommended models

- Z.ai GLM-5.3 — `vercel_ai_gateway/zai/glm-5.3` or `openrouter/z-ai/glm-5.3`
- DeepSeek V4.1 Flash — `openrouter/deepseek/deepseek-v4.1-flash-1017`
- Anthropic Claude Opus 5.5 — `anthropic/claude-opus-5-5`
- OpenAI GPT-6.1 Sol — `openai/gpt-6.1-sol`
- Any local model exposed through an OpenAI-compatible endpoint

See [`docs/llm-providers/overview.mdx`](docs/llm-providers/overview.mdx) for all supported
providers including Vertex AI, Bedrock, Azure, and local models.

## Agent Skills

The [`skills/`](skills) directory contains ready-to-use workflow packs for coding agents:

- `penetration-testing-with-hexhound` — run a headless pentest and read the results
- `fix-security-vulnerabilities-with-hexhound` — remediate findings and verify the fix
- `ci-security-scanning-with-hexhound` — add scanning to a CI pipeline
- `application-security-testing`, `web-app-penetration-testing`, `api-security-testing`
- `owasp-top-10-testing`, `find-security-vulnerabilities-in-code`

Point your agent at the relevant `SKILL.md`, or copy the folder into your agent's skills
directory. [`AGENTS.md`](AGENTS.md) is a short operator reference.

## Documentation

The `docs/` directory contains the full documentation source: CLI reference, scan modes,
instructions, viewer, LLM providers, integrations, tools, and advanced configuration.

## Security and authorized use

Hexhound actively tests the targets you point it at. Only run it against systems you own or have
explicit written permission to test, and stay within the agreed scope. Unauthorized testing is
illegal in most jurisdictions. You alone are responsible for obtaining authorization and complying
with the law. Hexhound is provided "as is" with no warranty or liability for misuse.

## Acknowledgements

Hexhound builds on open-source work from LiteLLM, Caido, Nuclei, Playwright, Bubble Tea, and many
other projects. Thanks to their maintainers.

