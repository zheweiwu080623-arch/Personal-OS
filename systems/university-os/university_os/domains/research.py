"""科研：方向、论文、实验、导师与组的关系。"""
from .base import render, summarize

NAME = "research"
TITLE = "科研"


def view(svc) -> dict:
    return summarize(svc, NAME, TITLE)


def to_text(res: dict) -> str:
    return render(res)

