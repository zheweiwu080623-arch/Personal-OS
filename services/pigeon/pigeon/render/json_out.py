"""JSON renderer: `--json` for every command, same ViewModel as the console."""
from __future__ import annotations

import json

from .viewmodels import ViewModel


def render_json(vm: ViewModel) -> str:
    return json.dumps(vm.to_dict(), ensure_ascii=False, indent=2)
