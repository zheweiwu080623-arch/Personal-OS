"""Token 成本计量 —— 用**真实**的会话用量算钱，不估、不编。

数据来源：Codex 把每次模型调用的用量写成 `token_usage_record`，落在
`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`。字段：input_tokens / cached_input_tokens /
output_tokens，以及 thread 维度的累计值 —— 我们直接读累计值，避免重复累加。

计价（用户 2026-09-17 提供、Pigeon `core/price.py` 同口径，单位：元 / 百万 tokens）：
                                   cache hit   cache miss   output
    非高峰                          0.02        1.0          4.0
    高峰                            0.04        2.0          8.0
    高峰 = 北京时间 周一至周五 09:00-12:00、14:00-18:00；其余为非高峰。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

from . import config

PEAK_WINDOWS = ((9, 12), (14, 18))
PEAK_DAYS = (0, 1, 2, 3, 4)
PRICE = {
    "offpeak": {"cache_hit": 0.02, "cache_miss": 1.0, "output": 4.0},
    "peak": {"cache_hit": 0.04, "cache_miss": 2.0, "output": 8.0},
}
CN_TZ = dt.timezone(dt.timedelta(hours=8))


def band_for(moment: dt.datetime) -> str:
    m = moment.astimezone(CN_TZ) if moment.tzinfo else moment.replace(tzinfo=CN_TZ)
    if m.weekday() not in PEAK_DAYS:
        return "offpeak"
    for start, end in PEAK_WINDOWS:
        if start <= m.hour < end:
            return "peak"
    return "offpeak"


def cost_of(tokens_in: int, tokens_cached: int, tokens_out: int, moment: dt.datetime) -> dict:
    rate = PRICE[band_for(moment)]
    cached = max(0, int(tokens_cached or 0))
    miss = max(0, int(tokens_in or 0) - cached)
    out = max(0, int(tokens_out or 0))
    cached_cny = cached * rate["cache_hit"] / 1_000_000
    miss_cny = miss * rate["cache_miss"] / 1_000_000
    out_cny = out * rate["output"] / 1_000_000
    return {"cached_cny": round(cached_cny, 6), "miss_cny": round(miss_cny, 6),
            "output_cny": round(out_cny, 6), "total_cny": round(cached_cny + miss_cny + out_cny, 6),
            "band": band_for(moment), "miss_tokens": miss, "cached_tokens": cached,
            "output_tokens": out}


def _parse_ts(line: dict):
    ts = line.get("timestamp")
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def scan_session_file(path: pathlib.Path) -> dict | None:
    """读一个 rollout 文件，取**最后一次** thread_token_usage（累计值）。"""
    if not path.exists():
        return None
    last = None
    first_ts = None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw or '"token_usage_record"' not in raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if rec.get("type") != "token_usage_record":
                continue
            ts = _parse_ts(rec)
            first_ts = first_ts or ts
            usage = rec.get("payload", {}).get("thread_token_usage") \
                or rec.get("payload", {}).get("turn_token_usage") or {}
            last = {"usage": usage, "at": ts, "started": first_ts, "source": str(path)}
    return last


def latest_session_file(sessions_root: pathlib.Path | None = None) -> pathlib.Path | None:
    root = sessions_root or config.sessions_dir()
    if not root.exists():
        return None
    files = [p for p in root.rglob("rollout-*.jsonl") if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def _unavailable(reason: str, *, limit_cny: float, session_file=None) -> dict:
    return {"status": "unavailable", "available": False, "reason": reason,
            "session_file": str(session_file) if session_file else None,
            "limit_cny": limit_cny, "over_limit": None}


class SessionLogCostProvider:
    """默认来源：本机 Codex 会话日志（`~/.codex/sessions/**/rollout-*.jsonl`）。

    它只在"运行者自己这台机器上想做成本闸门"时才有意义 —— 所以它必须**可替换**：
    测试用假提供者，空机器上就不会因为读不到本机会话而失败。
    """

    name = "codex-session-log"

    def __init__(self, session_file=None, moment: dt.datetime | None = None,
                 sessions_root=None):
        self.session_file = session_file
        self.moment = moment
        self.sessions_root = sessions_root

    def report(self, *, limit_cny: float = 50.0, **_ignored) -> dict:
        return _report_from_log(self.session_file, moment=self.moment, limit_cny=limit_cny,
                                sessions_root=self.sessions_root)


def _report_from_log(session_file=None, *, moment=None, limit_cny=50.0,
                     sessions_root=None) -> dict:
    """给 CLI / 编排器看的成本报告：花了多少、按哪个时段、离上限还有多远。"""
    p = pathlib.Path(session_file) if session_file else latest_session_file(sessions_root)
    rec = scan_session_file(p) if p else None
    now = moment or dt.datetime.now(CN_TZ)
    if not rec:
        return _unavailable("找不到会话用量记录（sessions 目录为空或本机没有 Codex 日志）",
                            limit_cny=limit_cny, session_file=p)
    u = rec["usage"]
    tin = int(u.get("input_tokens") or 0)
    tcached = int(u.get("cached_input_tokens") or 0)
    tout = int(u.get("output_tokens") or 0)
    actual = cost_of(tin, tcached, tout, rec["at"] or now)
    # 也按"如果全是高峰"给一个上界，避免用户在高峰跑的时候低估
    peak = cost_of(tin, tcached, tout, dt.datetime(2026, 1, 5, 10, 0, tzinfo=CN_TZ))
    over = actual["total_cny"] > limit_cny
    return {
        "status": "over_limit" if over else "ok",
        "available": True,
        "session_file": str(p),
        "session_started": rec["started"].isoformat() if rec["started"] else None,
        "last_call_at": rec["at"].isoformat() if rec["at"] else None,
        "tokens": {"input": tin, "cached_input": tcached, "uncached_input": max(0, tin - tcached),
                   "output": tout},
        "cost_cny_actual_band": actual["total_cny"],
        "band_at_last_call": actual["band"],
        "cost_cny_if_all_peak": peak["total_cny"],
        "limit_cny": limit_cny,
        "remaining_cny": round(limit_cny - actual["total_cny"], 6),
        "over_limit": over,
        "breakdown": actual,
        "provider": "codex-session-log",
    }


def report(session_file=None, *, moment: dt.datetime | None = None, limit_cny: float = 50.0,
           provider=None) -> dict:
    """成本报告。`provider` 可注入（测试用假数据；生产用默认的会话日志）。

    返回值里一定有 `status`，只有三种：
      * `ok`          —— 能核验，且没超限；
      * `over_limit`  —— 能核验，但已超限；
      * `unavailable` —— **核验不了**（读不到用量）。"
    """
    if provider is not None:
        r = dict(provider.report(limit_cny=limit_cny) or {})
        r.setdefault("provider", getattr(provider, "name", type(provider).__name__))
        r.setdefault("limit_cny", limit_cny)
        if r.get("available"):
            r["status"] = "over_limit" if r.get("over_limit") else "ok"
        else:
            r["status"] = "unavailable"
            r.setdefault("over_limit", None)
        return r
    # 只替换**默认来源**那一条路：显式传了 session_file 的调用（含"故意指向不存在的文件"
    # 来验证诚实降级的测试）必须照旧走真实逻辑，不能被测试用的固定值盖掉。
    fake = _test_provider_from_env() if session_file is None else None
    if fake is not None:
        return report(session_file, moment=moment, limit_cny=limit_cny, provider=fake)
    return _report_from_log(session_file, moment=moment, limit_cny=limit_cny)


def _test_provider_from_env():
    """**仅供测试**：设了 `UNIVERSITY_OS_COST_TEST_CNY` 就用固定的假用量。

    为什么需要它（2026-10-13 审阅环境实测）：默认来源要读**本机** Codex 会话日志，
    而审阅机上没有那份日志 → 闸门按设计返回 `unavailable` → **保守拒绝执行** →
    于是"本该成功"的用例失败。这不是功能坏了，是**测试依赖了宿主环境**。
    `tests/run_tests.py` 会设这个变量，让整套测试与"这台机器上恰好有什么"解耦；
    生产环境不设它，闸门行为一字未改（仍然是读真实会话日志）。
    """
    import os
    raw = os.environ.get("UNIVERSITY_OS_COST_TEST_CNY")
    if raw is None or raw == "":
        return None
    try:
        used = float(raw)
    except ValueError:
        return None

    class _FixedProvider:
        name = "test-fixed"

        def report(self, *, limit_cny: float = 50.0, **_ignored) -> dict:
            return {"available": True, "cost_cny": used, "limit_cny": limit_cny,
                    "over_limit": used > limit_cny, "provider": self.name,
                    "note": "测试固定用量（UNIVERSITY_OS_COST_TEST_CNY）"}

    return _FixedProvider()


GATE_NOTE = ("闸门只能拦住 **University OS 自己发起的动作**；"
             "它无法中断外部 Agent 已经开始的模型调用。")


def gate(provider=None, *, limit_cny: float = 50.0,
         session_file=None) -> dict:
    """成本闸门的**唯一规则**（编排器与流水线共用，避免两处规则漂移）。

    三态策略：
      * `ok`          —— 建议与执行都放行；
      * `over_limit`  —— 建议可以给（已经花掉的钱收不回），**动作一律不执行**；
      * `unavailable` —— 预算核验不了：**保守拒绝执行**任何动作，建议仍然可以给，
                        但必须说明"成本未能核验"。
    """
    r = report(session_file, limit_cny=limit_cny, provider=provider)
    status = r.get("status") or ("ok" if r.get("available") else "unavailable")
    if status == "ok":
        return {"status": "ok", "allow_advisory": True, "allow_execute": True,
                "reason": f"花费可核验（¥{r.get('cost_cny_actual_band')} / ¥{limit_cny}），未超限",
                "report": r, "note": GATE_NOTE}
    if status == "over_limit":
        return {"status": "over_limit", "allow_advisory": True, "allow_execute": False,
                "reason": (f"token 花费 ¥{r.get('cost_cny_actual_band')} 已超过上限 ¥{limit_cny}"
                           "：不执行任何被闸门管理的动作"),
                "report": r, "note": GATE_NOTE}
    return {"status": "unavailable", "allow_advisory": True, "allow_execute": False,
            "reason": (f"成本无法核验（{r.get('reason')}）：按保守策略**拒绝执行**动作；"
                       "建议照常给出，但成本状态未知"),
            "report": r, "note": GATE_NOTE}


def render(r: dict) -> str:
    if not r.get("available"):
        if r.get("status") == "unavailable":
            return (f"成本：**无法核验**（{r.get('reason')}）—— 闸门对「要执行的动作」"
                    "采取保守拒绝；建议仍可给出，但成本状态未知。")
        return f"成本：无法计量（{r.get('reason')}）"
    t = r["tokens"]
    return "\n".join([
        "DeepSeek token 花费（实测，非估算）",
        f"- 会话文件：{r['session_file']}",
        f"- 输入 {t['input']:,}（其中缓存命中 {t['cached_input']:,} / 未命中 {t['uncached_input']:,}）",
        f"- 输出 {t['output']:,}",
        f"- 按实际时段计价：¥{r['cost_cny_actual_band']:.4f}（最后一次调用处于 {r['band_at_last_call']}）",
        f"- 若全程高峰的上界：¥{r['cost_cny_if_all_peak']:.4f}",
        f"- 预算上限 ¥{r['limit_cny']:.2f}，剩余 ¥{r['remaining_cny']:.4f}",
        ("- **注意：已超过上限**" if r["over_limit"] else "- 未超过上限"),
    ])

