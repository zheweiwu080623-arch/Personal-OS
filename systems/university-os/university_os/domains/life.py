"""生活：睡眠、身体、关系、音乐 / 动漫 / 游戏 / 旅行等"只有一次"的部分。"""
from .base import render, summarize

NAME = "life"
TITLE = "生活"


def view(svc) -> dict:
    return summarize(svc, NAME, TITLE)


def to_text(res: dict) -> str:
    return render(res)

