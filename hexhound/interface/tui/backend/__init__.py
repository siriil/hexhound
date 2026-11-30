"""Backend bridge for external TUI clients."""

from hexhound.interface.tui.backend.controller import TuiController
from hexhound.interface.tui.backend.server import TuiBackendServer


__all__ = ["TuiBackendServer", "TuiController"]
