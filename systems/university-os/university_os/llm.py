"""LLM 接入点（**可选**，默认关闭）。

构建指令说得很清楚：LLM 是推理层，但系统**不许依赖它**才能跑。
所以这里只有一个显式的 provider 接口：
  * 没配 `UNIVERSITY_OS_LLM_CMD` 时，`available()` 为 False，编排器走确定性路径；
  * 配了以后，也只有"需要理解自然语言"的步骤才调用它，且**只发选中的上下文**，
    绝不把全部 Personal Context 一次性丢出去。
"""
from __future__ import annotations

import json
import os
import subprocess


def provider_cmd() -> str | None:
    return os.environ.get("UNIVERSITY_OS_LLM_CMD") or None


def available() -> bool:
    return bool(provider_cmd())


def ask(prompt: str, context: list[str] | None = None, *, timeout: float = 60.0) -> dict:
    """调用外部 LLM 命令：stdin 收到 JSON {prompt, context}，stdout 返回文本或 JSON。

    没配就**明确说没配**，不假装有答案 —— 这是设计的一部分，不是缺陷。
    """
    cmd = provider_cmd()
    if not cmd:
        return {"ok": False, "error": "未配置 LLM（UNIVERSITY_OS_LLM_CMD 为空）—— 当前走确定性路径。",
                "text": None}
    payload = json.dumps({"prompt": prompt, "context": context or []}, ensure_ascii=False)
    try:
        proc = subprocess.run(cmd, shell=True, input=payload, timeout=timeout,
                              capture_output=True, text=True, encoding="utf-8")
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "error": f"LLM 调用失败：{exc}", "text": None}
    text = (proc.stdout or "").strip()
    if not text:
        return {"ok": False, "error": (proc.stderr or "").strip()[:300] or "空输出", "text": None}
    try:
        data = json.loads(text)
        return {"ok": True, "text": data.get("text") or data.get("answer") or text, "raw": data}
    except json.JSONDecodeError:
        return {"ok": True, "text": text}

