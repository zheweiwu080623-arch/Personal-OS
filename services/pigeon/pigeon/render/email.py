"""Email renderer: returns (subject, body) for the mail surface."""
from __future__ import annotations

from .viewmodels import ViewModel


def render_email(vm: ViewModel) -> tuple[str, str]:
    body = [vm.title, ""]
    if vm.summary:
        body += [vm.summary, ""]
    for section in vm.sections:
        body += [f"【{section.title}】"]
        for item in section.items:
            body.append(f"· {item.title}" + (f"（{item.meta}）" if item.meta else ""))
            if item.body:
                body.append("  " + item.body.replace("\n", "\n  "))
        body.append("")
    return f"{vm.title}", "\n".join(body).rstrip() + "\n"
