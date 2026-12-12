"""项目：自己造的东西（含 Cairn / Pigeon 这类长期工程）。"""
from .base import render, summarize

NAME = "projects"
TITLE = "项目"


def view(svc) -> dict:
    return summarize(svc, NAME, TITLE)


def to_text(res: dict) -> str:
    return render(res)

