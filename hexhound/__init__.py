"""Hexhound — local-only autonomous security testing.

Third-party SDKs are forced into offline/local mode before any of them are
imported. Importing ``hexhound`` is the first thing a Hexhound process does, so
setting the knobs here covers every entry point (CLI, TUI, library use).
"""

from __future__ import annotations

import os


# Never fetch LiteLLM's model-cost map from the network; use the copy that
# ships inside the installed wheel.
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

# LiteLLM telemetry/feedback beacons are opt-out through environment flags.
# Older releases read LITELLM_TELEMETRY, newer ones the DISABLE_* spelling.
os.environ["LITELLM_TELEMETRY"] = "False"
os.environ["DISABLE_LITELLM_TELEMETRY"] = "True"
os.environ["LITELLM_DONT_SHOW_FEEDBACK_BOX"] = "1"

# The OpenAI Agents SDK uploads traces to OpenAI unless tracing is disabled.
# Hexhound also calls set_tracing_disabled(True), but the env flag closes the
# window before that code runs.
os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"

# Generic do-not-track signal honored by several libraries.
os.environ.setdefault("DO_NOT_TRACK", "1")
