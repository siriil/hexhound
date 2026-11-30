"""Shell completion scripts and candidates for the local Hexhound CLI."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from hexhound.interface.terminal_text import has_terminal_control, sanitize_terminal_text


_ROOT_COMMANDS = ("view", "completions", "completion")
_VIEW_FLAGS = ("--port", "--host", "--no-open", "-h", "--help")
_RUNS_DIR = Path("hexhound_runs")


def run_completions(argv: list[str]) -> int:
    """Print a shell integration script or hidden completion candidates."""
    if argv and argv[0] == "--candidates":
        for candidate in completion_candidates(argv[1:]):
            sys.stdout.write(candidate + "\n")
        return 0
    if not argv or argv[0] in ("-h", "--help", "help"):
        sys.stdout.write(
            "Usage: hexhound completions <zsh|bash|fish>\n\n"
            "Enable tab completion for the current shell:\n"
            "  zsh:  source <(hexhound completions zsh)\n"
            "  bash: source <(hexhound completions bash)\n"
            "  fish: hexhound completions fish | source\n"
        )
        return 0
    shell = argv[0].lower()
    scripts = {"zsh": _zsh_script, "bash": _bash_script, "fish": _fish_script}
    generator = scripts.get(shell)
    if generator is None:
        sys.stderr.write(
            f"Unknown shell: {sanitize_terminal_text(shell)}. Choose zsh, bash, or fish.\n"
        )
        return 2
    sys.stdout.write(generator())
    return 0


def completion_candidates(words: list[str]) -> list[str]:
    """Return candidates for words after the ``hexhound`` executable."""
    prior, current = _split_cursor(words)
    if not prior:
        candidates = _matching(_ROOT_COMMANDS, current)
    elif prior[0] == "view":
        candidates = _view_candidates(prior[1:], current)
    elif prior[0] in ("completions", "completion"):
        candidates = _matching(("zsh", "bash", "fish"), current)
    else:
        candidates = []
    # The line-oriented shell protocol cannot represent these names safely.
    return [candidate for candidate in candidates if not has_terminal_control(candidate)]


def _split_cursor(words: list[str]) -> tuple[list[str], str]:
    if not words:
        return [], ""
    return words[:-1], words[-1]


def _view_candidates(prior: list[str], current: str) -> list[str]:
    if prior and prior[-1] in {"--port", "--host"}:
        return []
    if current.startswith("-"):
        return _matching(_VIEW_FLAGS, current)
    if not prior:
        return _matching((*_VIEW_FLAGS, *_run_names()), current)
    return []


def _run_names() -> list[str]:
    try:
        return sorted(child.name for child in _RUNS_DIR.iterdir() if child.is_dir())
    except OSError:
        return []


def _matching(candidates: Any, prefix: str) -> list[str]:
    return sorted({str(candidate) for candidate in candidates if str(candidate).startswith(prefix)})


def _zsh_script() -> str:
    return r"""#compdef hexhound
_hexhound() {
  local -a candidates
  candidates=("${(@f)$($words[1] completions --candidates "${words[@]:2}")}")
  _describe 'hexhound' candidates
}
compdef _hexhound hexhound
"""


def _bash_script() -> str:
    return r"""_hexhound_completion() {
  local -a candidates
  local candidate
  while IFS= read -r candidate; do
    candidates+=("$candidate")
  done < <(hexhound completions --candidates "${COMP_WORDS[@]:1:$COMP_CWORD}")
  COMPREPLY=("${candidates[@]}")
  for candidate in "${COMPREPLY[@]}"; do
    if [[ $candidate == */ ]]; then
      if type compopt >/dev/null 2>&1; then
        compopt -o nospace
      fi
      break
    fi
  done
}
complete -F _hexhound_completion hexhound
"""


def _fish_script() -> str:
    return r"""function __hexhound_candidates
  set -l words (commandline -opc)
  set -e words[1]
  command hexhound completions --candidates $words (commandline -ct)
end
complete -c hexhound -f -a '(__hexhound_candidates)'
"""
