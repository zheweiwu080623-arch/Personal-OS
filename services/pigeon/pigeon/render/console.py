"""Console renderer: the legacy text surface, kept byte-identical."""
from __future__ import annotations

from .viewmodels import ViewModel


def render_console(vm: ViewModel) -> str:
    """Return the exact text the legacy CLI printed (no trailing newline added)."""
    return "\n".join(vm.console_lines)


def print_console(vm: ViewModel, printer=print) -> None:
    printer(render_console(vm))
