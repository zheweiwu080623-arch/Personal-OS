"""DeepSeek CLI adapter for the Mini Collaboration Loop.

Contract (same as ``schedule_agents.providers.DeepSeekProvider``):
  stdin  -> JSON ``{"prompt": "...", "context": [...]}``
  stdout -> JSON ``{"ok": true, "text": "..."}`` or ``{"ok": false, "error": "..."}``

API key resolution (first hit wins; **the key is never printed anywhere**):
  1. environment ``DEEPSEEK_API_KEY``;
  2. file named by ``DEEPSEEK_API_KEY_FILE``;
  3. ``<repo>/scripts/.deepseek-api-key`` (gitignored; put the bare key there).

No key configured -> ``{"ok": false, "error": "DeepSeek API key 未配置（…）"}``.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_KEY_FILE = REPO_ROOT / "scripts" / ".deepseek-api-key"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"
MAX_CONTEXT_ITEMS = 8


def resolve_key() -> str | None:
    value = os.environ.get("DEEPSEEK_API_KEY")
    if value:
        return value.strip()
    file_env = os.environ.get("DEEPSEEK_API_KEY_FILE")
    candidates = [pathlib.Path(file_env).expanduser() if file_env else None, DEFAULT_KEY_FILE]
    for candidate in candidates:
        if not candidate or not candidate.exists():
            continue
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text
    return None


def build_messages(prompt: str, context: list[str] | None) -> list[dict]:
    messages = [
        {
            "role": "system",
            "content": (
                "You are a local schedule/task structuring assistant. "
                "Answer with the requested structured output only."
            ),
        }
    ]
    for item in (context or [])[:MAX_CONTEXT_ITEMS]:
        messages.append({"role": "system", "content": str(item)[:4000]})
    messages.append({"role": "user", "content": str(prompt)[:24000]})
    return messages


def call(prompt: str, context: list[str] | None = None, *, timeout: float = 120.0) -> dict:
    key = resolve_key()
    if not key:
        return {
            "ok": False,
            "error": (
                "DeepSeek API key 未配置：请设置环境变量 DEEPSEEK_API_KEY，"
                "或把 key 写入 scripts/.deepseek-api-key（已加入 .gitignore）"
            ),
            "text": None,
        }
    model = os.environ.get("DEEPSEEK_MODEL") or DEFAULT_MODEL
    endpoint = os.environ.get("DEEPSEEK_API_BASE") or DEFAULT_ENDPOINT
    payload = json.dumps(
        {
            "model": model,
            "messages": build_messages(prompt, context),
            "temperature": 0,
            "stream": False,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,  # 值只进请求头，绝不输出
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(body)
            message = (parsed.get("error") or {}).get("message")
            detail = str(message or body)[:300]
        except (ValueError, OSError):
            detail = f"HTTP {exc.code}"
        return {"ok": False, "error": f"DeepSeek API 报错：{detail}", "text": None}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "error": f"调用失败：{exc}", "text": None}
    choices = data.get("choices") or []
    if not choices:
        return {"ok": False, "error": "返回里没有 choices", "text": None}
    text = (choices[0].get("message") or {}).get("content") or ""
    return {"ok": True, "text": str(text).strip()}


def main(argv=None) -> int:
    del argv
    try:
        raw = sys.stdin.read()
        body = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        body = {}
    prompt = str(body.get("prompt") or "")
    context = body.get("context") if isinstance(body.get("context"), list) else []
    result = call(prompt, context)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
