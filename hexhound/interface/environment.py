"""Startup environment validation and local Docker image checks."""

import logging
import shutil
import sys

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from hexhound.config import load_settings
from hexhound.interface.utils import check_docker_connection, image_exists


logger = logging.getLogger(__name__)


def validate_environment() -> None:
    logger.info("Validating environment")
    console = Console()
    missing_required_vars = []
    missing_optional_vars = []

    settings = load_settings()

    if not settings.llm.model:
        missing_required_vars.append("HEXHOUND_LLM")

    if not settings.llm.api_key:
        missing_optional_vars.append("LLM_API_KEY")

    if not settings.llm.api_base:
        missing_optional_vars.append("LLM_API_BASE")

    if missing_required_vars:
        error_text = Text()
        error_text.append("MISSING REQUIRED ENVIRONMENT VARIABLES", style="bold red")
        error_text.append("\n\n", style="white")

        for var in missing_required_vars:
            error_text.append(f"• {var}", style="bold yellow")
            error_text.append(" is not set\n", style="white")

        if missing_optional_vars:
            error_text.append("\nOptional environment variables:\n", style="dim white")
            for var in missing_optional_vars:
                error_text.append(f"• {var}", style="dim yellow")
                error_text.append(" is not set\n", style="dim white")

        error_text.append("\nRequired environment variables:\n", style="white")
        for var in missing_required_vars:
            if var == "HEXHOUND_LLM":
                error_text.append("• ", style="white")
                error_text.append("HEXHOUND_LLM", style="bold cyan")
                error_text.append(
                    " - Model name to use, routed through your configured endpoint\n",
                    style="white",
                )

        if missing_optional_vars:
            error_text.append("\nOptional environment variables:\n", style="white")
            for var in missing_optional_vars:
                if var == "LLM_API_BASE":
                    error_text.append("• ", style="white")
                    error_text.append("LLM_API_BASE", style="bold cyan")
                    error_text.append(
                        " - Custom API base URL if using local models (e.g., Ollama, LMStudio)\n",
                        style="white",
                    )

        error_text.append("\nExample local setup:\n", style="white")
        error_text.append("export HEXHOUND_LLM='openai/local-model'\n", style="dim white")
        error_text.append("export LLM_API_BASE='http://localhost:11434/v1'\n", style="dim white")
        error_text.append("export LLM_API_KEY='local'\n", style="dim white")

        panel = Panel(
            error_text,
            title="[bold white]HEXHOUND",
            title_align="left",
            border_style="red",
            padding=(1, 2),
        )

        logger.debug("Missing required env vars: %s", missing_required_vars)
        console.print("\n")
        console.print(panel)
        console.print()
        sys.exit(1)
    logger.info(
        "Environment OK (optional missing: %s)",
        missing_optional_vars or "none",
    )


def check_docker_installed() -> None:
    if shutil.which("docker") is None:
        logger.debug("Docker CLI not found in PATH")
        console = Console()
        error_text = Text()
        error_text.append("DOCKER NOT INSTALLED", style="bold red")
        error_text.append("\n\n", style="white")
        error_text.append("The 'docker' CLI was not found in your PATH.\n", style="white")
        error_text.append(
            "Please install Docker and ensure the 'docker' command is available.\n\n", style="white"
        )

        panel = Panel(
            error_text,
            title="[bold white]HEXHOUND",
            title_align="left",
            border_style="red",
            padding=(1, 2),
        )
        console.print("\n", panel, "\n")
        sys.exit(1)
    logger.debug("Docker CLI present")


def verify_docker_image() -> None:
    """Fail fast when the sandbox image is not present locally.

    Hexhound never pulls images from a registry. Build the sandbox image on this
    host (or load it from a local archive) before running a scan.
    """
    console = Console()
    client = check_docker_connection()
    image = load_settings().runtime.image

    try:
        present = image_exists(client, image)
    except Exception as exc:
        logger.debug("Could not inspect local Docker images", exc_info=True)
        console.print(f"[bold red]Could not inspect Docker images:[/] {exc}")
        sys.exit(1)

    if present:
        logger.debug("Docker image already present locally: %s", image)
        return

    logger.info("Docker image not found locally: %s", image)
    error_text = Text()
    error_text.append("SANDBOX IMAGE NOT FOUND", style="bold red")
    error_text.append("\n\n", style="white")
    error_text.append(f"Hexhound did not find '{image}' on this host.\n", style="white")
    error_text.append("Hexhound does not download images. Build it locally:\n\n", style="white")
    error_text.append(
        f"docker build -t {image} -f containers/Dockerfile .\n",
        style="bold cyan",
    )
    error_text.append(
        "\nOr load a prebuilt archive with 'docker load -i <archive>.tar'.\n"
        "Set HEXHOUND_IMAGE to use a different local image tag.\n",
        style="dim white",
    )
    panel = Panel(
        error_text,
        title="[bold white]HEXHOUND",
        title_align="left",
        border_style="red",
        padding=(1, 2),
    )
    console.print("\n", panel, "\n")
    sys.exit(1)
