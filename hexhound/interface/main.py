#!/usr/bin/env python3
"""
Hexhound Agent Interface
"""

import argparse
import asyncio
import contextlib
import logging
import sys
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from hexhound.config import load_settings, persist_current
from hexhound.core.paths import RUNS_DIR_NAME, run_dir_for
from hexhound.interface.cli_args import (
    FAIL_ON_SEVERITIES,
    ResumeError,
    load_resume_state,
    parse_arguments,
    resume_run_list_message,
    terminal_attached,
)
from hexhound.interface.environment import (
    check_docker_installed,
    validate_environment,
    verify_docker_image,
)
from hexhound.interface.interactive import (
    InteractiveInterfaceExitedError,
    InteractiveSetupUnavailableError,
    run_tui,
)
from hexhound.interface.scan_setup import (
    ModelConnectionError,
    preflight_model_connection,
    preflight_request,
    prepare_run,
)
from hexhound.interface.utils import (
    build_final_stats_text,
)
from hexhound.llm.warmup import start_import_warmup, wait_for_import_warmup
from hexhound.logging import setup_console_logging


logger = logging.getLogger(__name__)

_ROOT_SUBCOMMAND_HELP = """
Additional commands:
  hexhound view [RUN]         View a completed or running scan
  hexhound completions SHELL  Generate zsh, bash, or fish tab completion
"""


async def warm_up_llm() -> None:
    from hexhound.config.models import (
        configure_sdk_model_defaults,
        is_known_openai_bare_model,
    )

    console = Console()
    logger.info("Warming up LLM connection")

    raw_model = ""
    try:
        settings = load_settings()
        configure_sdk_model_defaults(settings)
        llm = settings.llm
        raw_model = (llm.model or "").strip()
        if (
            raw_model
            and "/" not in raw_model
            and not is_known_openai_bare_model(raw_model)
            and not llm.api_base
        ):
            warn_text = Text()
            warn_text.append("UNKNOWN MODEL NAME", style="bold yellow")
            warn_text.append("\n\n", style="white")
            warn_text.append(f"'{raw_model}'", style="bold cyan")
            warn_text.append(
                " is not a known OpenAI model. Bare names route to OpenAI by default.\n"
                "If you meant a non-OpenAI provider, use the '",
                style="white",
            )
            warn_text.append("<provider>/<model>", style="bold cyan")
            warn_text.append(
                "' form, e.g. 'anthropic/claude-opus-4-7', 'deepseek/deepseek-v4-pro'.",
                style="white",
            )
            console.print(
                Panel(
                    warn_text,
                    title="[bold white]HEXHOUND",
                    title_align="left",
                    border_style="yellow",
                    padding=(1, 2),
                ),
            )
            sys.exit(1)

        await preflight_model_connection(raw_model, settings=settings)
        logger.info("LLM warm-up succeeded for model %s", (llm.model or "").strip())

        if settings.dedupe.model:
            from hexhound.report.dedupe import resolve_dedupe_model

            dedupe_model = settings.dedupe.model.strip()
            raw_model = dedupe_model
            deduper = resolve_dedupe_model(settings.dedupe, dedupe_model)
            # A dedicated dedupe model may route to another provider, which must
            # never receive the main endpoint's headers or body fields; it has
            # its own DEDUPE_LLM_EXTRA_HEADERS and DEDUPE_LLM_EXTRA_BODY.
            await preflight_request(
                deduper,
                model_name=dedupe_model,
                extra_headers=settings.dedupe.extra_headers,
                extra_body=settings.dedupe.extra_body,
                timeout=llm.preflight_timeout,
                api_base_setting="DEDUPE_LLM_API_BASE",
            )
            logger.info("LLM warm-up succeeded for dedupe model %s", dedupe_model)

    except ModelConnectionError:
        logger.debug("Model route warm-up failed", exc_info=True)
        raise
    except Exception as exc:
        logger.debug("LLM warm-up failed", exc_info=True)
        raise ModelConnectionError(raw_model, exc) from exc


def display_completion_message(args: argparse.Namespace, results_path: Path) -> None:
    from hexhound.report.state import get_global_report_state

    console = Console()
    report_state = get_global_report_state()

    scan_completed = False
    if report_state:
        scan_completed = report_state.run_record.get("status") == "completed"

    completion_text = Text()
    if scan_completed:
        completion_text.append("Penetration test completed", style="bold #22c55e")
    else:
        completion_text.append("SESSION ENDED", style="bold #eab308")

    target_text = Text()
    target_text.append("Target", style="dim")
    target_text.append("  ")
    if len(args.targets_info) == 1:
        target_text.append(args.targets_info[0]["original"], style="bold white")
    else:
        target_text.append(f"{len(args.targets_info)} targets", style="bold white")
        for target_info in args.targets_info:
            target_text.append("\n        ")
            target_text.append(target_info["original"], style="white")

    stats_text = build_final_stats_text(report_state)

    panel_parts: list[Text | str] = [completion_text, "\n\n", target_text]

    if stats_text.plain:
        panel_parts.extend(["\n", stats_text])

    results_text = Text()
    results_text.append("\n")
    results_text.append("Output", style="dim")
    results_text.append("  ")
    results_text.append(str(results_path), style="#60a5fa")
    panel_parts.extend(["\n", results_text])

    view_text = Text()
    view_text.append("\n")
    view_text.append("View", style="dim")
    view_text.append("    ")
    view_text.append(f"hexhound view {args.run_name}", style="#22c55e")
    panel_parts.extend(["\n", view_text])

    if not scan_completed:
        resume_text = Text()
        resume_text.append("\n")
        resume_text.append("Resume", style="dim")
        resume_text.append("  ")
        resume_text.append(f"hexhound --resume {args.run_name}", style="#22c55e")
        panel_parts.extend(["\n", resume_text])

    panel_content = Text.assemble(*panel_parts)

    border_style = "#22c55e" if scan_completed else "#eab308"

    panel = Panel(
        panel_content,
        title="[bold white]HEXHOUND",
        title_align="left",
        border_style=border_style,
        padding=(1, 2),
    )

    console.print("\n")
    console.print(panel)
    console.print()


def findings_fail_build(reports: list[dict[str, Any]], fail_on: str | None) -> bool:
    """Whether headless findings should exit 2 under the ``--fail-on`` threshold.

    With no threshold any finding fails. Otherwise a finding fails when its
    severity is at or above the threshold. A severity outside the known scale
    fails too, so a gate never passes on a value it cannot rank. ``none`` is a
    known level below ``info`` and only fails without a threshold.
    """
    if not reports:
        return False
    if fail_on is None:
        return True
    threshold = FAIL_ON_SEVERITIES.index(fail_on)
    for report in reports:
        severity = str(report.get("severity") or "").strip().lower()
        if severity == "none":
            continue
        if severity not in FAIL_ON_SEVERITIES:
            return True
        if FAIL_ON_SEVERITIES.index(severity) <= threshold:
            return True
    return False


def _print_error_panel(title: str, message: str) -> None:
    console = Console()
    error_text = Text()
    error_text.append(title, style="bold red")
    error_text.append("\n\n", style="white")
    error_text.append(message, style="white")
    panel = Panel(
        error_text,
        title="[bold white]HEXHOUND",
        title_align="left",
        border_style="red",
        padding=(1, 2),
    )
    console.print("\n")
    console.print(panel)
    console.print()


def _print_model_connection_error(exc: BaseException) -> None:
    console = Console()
    error_text = Text()
    border_style = "red"
    error_text.append("LLM CONNECTION FAILED", style="bold red")
    error_text.append("\n\n", style="white")
    error_text.append("Could not establish connection to the language model.\n", style="white")
    error_text.append("Please check your configuration and try again.\n", style="white")
    error_text.append(f"\nError: {exc}", style="dim white")

    panel = Panel(
        error_text,
        title="[bold white]HEXHOUND",
        title_align="left",
        border_style=border_style,
        padding=(1, 2),
    )
    console.print("\n")
    console.print(panel)
    console.print()


def _print_cli_error(message: str) -> None:
    Console(stderr=True, soft_wrap=True).print(
        f"hexhound: error: {message}", markup=False, highlight=False
    )


HEADLESS_HINT = "If Hexhound runs without a terminal (CI, nohup, pipes), pass -n to run headless."


def _fall_back_to_headless(args: argparse.Namespace) -> None:
    """Run headless when there is no terminal for the TUI to attach to.

    CI jobs, ``nohup``, pipes and cron have no tty; the Go TUI exits as soon
    as it tries to take over the screen. With a target the scan can still run
    as if ``-n`` was given. Without one the start screen is the only way to
    enter a target, so stop with the fix instead. A bare ``--resume`` is left
    to the picker, which already explains itself without a terminal.
    """
    if args.non_interactive or args.resume_picker or terminal_attached():
        return
    if args.needs_setup:
        _print_error_panel(
            "NO TERMINAL ATTACHED",
            "The interactive interface needs a terminal and no target was given.\n"
            "Pass -t <target> -n to run headless.",
        )
        sys.exit(1)
    args.non_interactive = True
    Console().print("No terminal attached, running headless (same as -n).", style="dim")


def _pick_run_to_resume(args: argparse.Namespace) -> None:
    """A bare --resume: let the user pick a run, then load it like --resume <name>."""
    from hexhound.interface.resume_picker import PickerUnavailableError, pick_run
    from hexhound.report.runs import list_run_summaries

    try:
        chosen = pick_run(list_run_summaries(), runs_dir=RUNS_DIR_NAME)
    except PickerUnavailableError as exc:
        _print_cli_error(resume_run_list_message(f"{exc}."))
        sys.exit(2)
    if chosen is None:
        Console().print("No run selected.", style="dim")
        sys.exit(0)
    args.resume = chosen.run_name
    try:
        load_resume_state(args)
    except ResumeError as exc:
        _print_cli_error(str(exc))
        sys.exit(2)


def _bootstrap_scan(args: argparse.Namespace) -> None:
    """Warm up the model and prepare the run before the interface starts.

    Start-screen launches skip this: they verify the model and prepare the
    run once the user has entered a target.
    """
    try:
        asyncio.run(warm_up_llm())
    except ModelConnectionError as exc:
        _print_model_connection_error(exc)
        sys.exit(1)
    persist_current()
    try:
        prepare_run(args)
    except ValueError as e:
        _print_error_panel("SCAN PREPARATION FAILED", str(e))
        sys.exit(1)


def _force_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(ValueError, OSError):
            reconfigure(encoding="utf-8")


def main() -> None:
    if sys.platform == "win32":
        _force_utf8_streams()
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    setup_console_logging()

    if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
        try:
            parse_arguments()
        except SystemExit as exc:
            Console().print(_ROOT_SUBCOMMAND_HELP.strip(), markup=False)
            raise SystemExit(exc.code) from None

    # `hexhound view [<run>]` is a viewer-only subcommand, dispatched before the
    # scan argument parser (which requires a target) and before any scan setup.
    if len(sys.argv) > 1 and sys.argv[1] == "view":
        from hexhound.interface.viewer.cli import run_view

        run_view(sys.argv[2:])
        return

    # Generate native shell completion scripts before scan argument parsing.
    if len(sys.argv) > 1 and sys.argv[1] in ("completion", "completions"):
        from hexhound.interface.completions import run_completions

        sys.exit(run_completions(sys.argv[2:]))

    start_import_warmup()

    args = parse_arguments()
    _fall_back_to_headless(args)

    if args.resume_picker:
        _pick_run_to_resume(args)

    check_docker_installed()
    verify_docker_image()
    validate_environment()

    # Everything below imports the scan engine; do not race the warm-up thread.
    wait_for_import_warmup()

    if args.non_interactive or not args.needs_setup:
        _bootstrap_scan(args)

    from hexhound.report.state import get_global_report_state

    exit_reason = "user_exit"
    try:
        if args.non_interactive:
            from hexhound.interface.cli import run_cli

            asyncio.run(run_cli(args))
            # Headless runs have no user to quit: the agent either finished
            # or stopped on its own.
            exit_reason = "agent_stopped"
        else:
            asyncio.run(run_tui(args))
    except InteractiveSetupUnavailableError as exc:
        exit_reason = "error"
        _print_error_panel("INTERACTIVE SETUP UNAVAILABLE", str(exc))
        sys.exit(1)
    except InteractiveInterfaceExitedError as exc:
        exit_reason = "error"
        _print_error_panel("INTERACTIVE INTERFACE STOPPED", f"{exc}.\n{HEADLESS_HINT}")
        sys.exit(1)
    except KeyboardInterrupt:
        exit_reason = "interrupted"
    except Exception:
        exit_reason = "error"
        raise
    finally:
        report_state = get_global_report_state()
        if report_state:
            status = {"interrupted": "interrupted", "error": "failed"}.get(
                exit_reason,
                "stopped",
            )
            report_state.cleanup(status=status)

    if not args.run_name:
        # Setup mode where the user quit before starting a scan: nothing ran.
        return

    results_path = run_dir_for(args.run_name)

    display_completion_message(args, results_path)

    if args.non_interactive:
        report_state = get_global_report_state()
        if report_state and findings_fail_build(report_state.vulnerability_reports, args.fail_on):
            sys.exit(2)


if __name__ == "__main__":
    main()
