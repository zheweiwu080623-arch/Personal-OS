"""学业：课程、作业、考试、GPA 相关。"""
from .base import render, summarize

NAME = "academics"
TITLE = "学业"


def view(svc) -> dict:
    return summarize(svc, NAME, TITLE)


def to_text(res: dict) -> str:
    return render(res)

