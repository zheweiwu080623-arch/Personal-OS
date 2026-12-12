"""三层记忆：Working / Episodic / Semantic。

原则（构建指令 §八）：
  * **不要保存所有对话** —— 只有"以后还有用"的信息才进长期记忆；
  * **推断与用户明说分开** —— confidence / source 一直在记录里，且推断拿不到 CONFIRMED；
  * **冲突不静默覆盖** —— 同 key 不同内容 → 两条都留，标 CONFLICTED；
  * 第一版**不用向量库** —— 检索 = 关键词 / 标签 / 时间 / 相关度打分，确定性、可解释。
"""
from __future__ import annotations

import json
import pathlib
import re

from . import config
from .store import Collection, now_iso, uid

TIERS = ["working", "episodic", "semantic"]


class MemoryStore:
    """一个文件一层，三个 Collection，互不干扰。"""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.cols = {t: Collection(base / "store" / f"memory_{t}.json") for t in TIERS}

    # ---- create ----
    def create(self, tier: str, content: str, *, mtype: str = "note", source: str = "user",
               confidence: float = 0.8, relevance: float = 0.5, key: str = "",
               tags: list[str] | None = None, meta: dict | None = None) -> dict:
        if tier not in TIERS:
            raise ValueError(f"未知记忆层：{tier}（允许：{', '.join(TIERS)}）")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("记忆内容必须是非空字符串")
        col = self.cols[tier]
        if key:
            for other in col.all():
                if other.get("key") == key and other.get("status") != "ARCHIVED":
                    if other["content"].strip() == content.strip():
                        return other                 # 幂等
                    # 冲突：不覆盖，标冲突并互相链接
                    other["status"] = "CONFLICTED"
                    other["updated_at"] = now_iso()
                    col.put(other)
                    rec = self._new(tier, content, mtype, source, confidence, relevance, key, tags, meta)
                    rec["status"] = "CONFLICTED"
                    rec["conflicts_with"] = other["id"]
                    col.put(rec)
                    return rec
        rec = self._new(tier, content, mtype, source, confidence, relevance, key, tags, meta)
        col.put(rec)
        return rec

    def _new(self, tier, content, mtype, source, confidence, relevance, key, tags, meta) -> dict:
        if source in ("agent-inference", "llm"):
            confidence = min(confidence, 0.6)
        return {
            "id": uid("mem"),
            "tier": tier,
            "content": content,
            "type": mtype,
            "source": source,
            "confidence": round(float(confidence), 2),
            "relevance": round(float(relevance), 2),
            "key": key,
            "tags": list(tags or []),
            "meta": dict(meta or {}),
            "status": "ACTIVE",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }

    # ---- read / update ----
    def read(self, memory_id: str) -> dict | None:
        for col in self.cols.values():
            rec = col.get(memory_id)
            if rec:
                return rec
        return None

    def update(self, memory_id: str, **changes) -> dict | None:
        for col in self.cols.values():
            rec = col.get(memory_id)
            if rec:
                rec.update(changes)
                rec["updated_at"] = now_iso()
                if "content" in changes and rec.get("status") == "CONFIRMED":
                    rec["status"] = "REVIEW"
                col.put(rec)
                return rec
        return None

    def confirm(self, memory_id: str) -> dict | None:
        return self.update(memory_id, status="CONFIRMED", confidence=0.95)

    def archive(self, memory_id: str) -> dict | None:
        return self.update(memory_id, status="ARCHIVED")

    def delete(self, memory_id: str) -> bool:
        for col in self.cols.values():
            if col.get(memory_id):
                return col.delete(memory_id)
        return False

    def all(self, tier: str | None = None) -> list[dict]:
        if tier:
            return self.cols[tier].all()
        out = []
        for t in TIERS:
            out.extend(self.cols[t].all())
        return out

    # ---- retrieve（确定性打分；没有向量库） ----
    def retrieve(self, query: str, tier: str | None = None, limit: int = 8,
                 min_overlap: int = 1) -> list[dict]:
        """确定性检索。`min_overlap` 用来收紧"算是相关"的门槛 ——
        中文按单字切分，1 个字的重合几乎不说明任何事，所以需要"证据"的地方要调高它。
        """
        terms = _tokens(query)
        scored = []
        for rec in self.all(tier):
            if rec.get("status") in ("ARCHIVED", "DELETED"):
                continue
            hay = _tokens(rec["content"] + " " + " ".join(rec.get("tags") or []) + " " + str(rec.get("key") or ""))
            overlap = len(terms & hay)
            if overlap < max(1, min_overlap):
                continue
            score = overlap / (len(terms) or 1)
            score += 0.3 * float(rec.get("relevance", 0.5))
            score += 0.2 * float(rec.get("confidence", 0.5))
            if rec.get("status") == "CONFLICTED":
                score -= 0.1
            scored.append((round(score, 4), rec))
        scored.sort(key=lambda p: -p[0])
        out = []
        for score, rec in scored[:limit]:
            hit = dict(rec)
            hit["score"] = score
            out.append(hit)
        return out

    # ---- 冲突 / 可迁移性 ----
    def conflicts(self) -> list[dict]:
        return [r for r in self.all() if r.get("status") == "CONFLICTED"]

    def export(self, path) -> int:
        p = pathlib.Path(path)
        p.write_text(json.dumps({
            "schema": "university-os.memory.v1",
            "exported_at": now_iso(),
            "tiers": {t: self.cols[t].all() for t in TIERS},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(self.all())

    def purge(self) -> int:
        n = 0
        for col in self.cols.values():
            n += len(col.all())
            col.clear()
        return n


_ASCII = re.compile(r"[0-9a-z_]+")
_CJK = re.compile(r"[\u4e00-\u9fff]+")

# 中文虚词：出现的频率高、几乎不携带信息。去掉它们（也顺便打断错误的相邻关系），
# 只靠虚词撞上的两条内容不该被当成"相关"。
CJK_STOPWORDS = set("的了是在和与及或我你他她它也都就不有这那个们把被会要能可以为对从而上下中一之其此"
                    "还又很太更最但因所以如果虽然然后应该可能已经没过只")


def _tokens(text: str) -> set[str]:
    """英文按词、中文按**双字组**的极简分词 —— 确定、无依赖、比"单字撞车"准得多。

    为什么是双字组：中文里"据"和"标"这种单字偶然重合的情况极多
    （"数据标注" 与 "证据的目标" 就能撞上），只按单字检索会把无关内容判成相关。
    """
    out: set[str] = set()
    text = text or ""
    for word in _ASCII.findall(text.lower()):
        out.add(word)
    for run in _CJK.findall(text):
        cleaned = "".join(ch for ch in run if ch not in CJK_STOPWORDS)
        if len(cleaned) == 1:
            out.add(cleaned)
        for i in range(len(cleaned) - 1):
            out.add(cleaned[i:i + 2])
    return out

