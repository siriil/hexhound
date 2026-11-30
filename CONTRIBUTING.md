# Development Guide

## Prerequisites

- Python 3.12+
- Docker (running)
- `uv` for Python dependency management
- Node.js 20+ (only to rebuild the local viewer)
- Go 1.24.x (only to rebuild the Bubble Tea TUI)

## Setup

```bash
uv sync
```

The sandbox image must exist locally:

```bash
docker build -t hexhound-sandbox:latest -f containers/Dockerfile .
```

## Run from source

```bash
export HEXHOUND_LLM="openai/local-model"
export LLM_API_BASE="http://127.0.0.1:11434/v1"
export LLM_API_KEY="local"
uv run hexhound --target https://example.com
```

## Checks

```bash
make check-all   # ruff, mypy, pyright, bandit
uv run pytest
```

## Local viewer

The viewer source is a Vite + React app under `hexhound/interface/viewer/frontend/`. The built
bundle ships from `hexhound/interface/viewer/static/`; end users never run a JS build.

```bash
make viewer
```

Rebuild the bundle after any change under `frontend/` and keep both directories in sync.

## Go TUI

```bash
make tui-build
make tui-test
make tui-lint
```

Editable installs do not require Go; they run the TUI from source with `go run`. Wheels bundle
the matching sidecar as `hexhound/bin/hexhound-tui` and are platform-specific.

## Package builds

```bash
make wheel
```

The build hook (`scripts/tui_sidecar_hook.py`) requires Go 1.24.x or newer.

## Reporting problems

Include the Python version, OS, `hexhound --version`, the LLM provider/model, the full traceback,
and the steps to reproduce.
