"""Markdown renderer: what digests and archived reports use."""
from __future__ import annotations

from .viewmodels import ViewModel


def render_markdown(vm: ViewModel) -> str:
    out = [f"# {vm.title}", ""]
    if vm.summary:
        out += [vm.summary, ""]
    for section in vm.sections:
        out += [f"## {section.title}", ""]
        if section.note:
            out += [f"_{section.note}_", ""]
        for item in section.items:
            line = f"- **{item.title}**"
            if item.meta:
                line += f" — {item.meta}"
            out.append(line)
            if item.body:
                out += ["", "  " + item.body.replace("\n", "\n  ")]
        out.append("")
    return "\n".join(out).rstrip() + "\n"
