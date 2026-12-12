"""Conservative classification of free-text check-ins.

Check-in text is a *user declaration*, not machine verification. This module only
decides what the user appears to have said; completion policy is enforced later
against task-linked evidence.

The classifier is deliberately small and deterministic:

* explicit negative statements win over positive words;
* partial and blocked statements remain non-completion states;
* questions and uncertain wording fail closed to UNKNOWN;
* anything not recognised is UNKNOWN, never COMPLETION.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

COMPLETION = "COMPLETION"
NOT_COMPLETED = "NOT_COMPLETED"
PARTIAL = "PARTIAL"
BLOCKED = "BLOCKED"
UNKNOWN = "UNKNOWN"

INTENTS = (COMPLETION, NOT_COMPLETED, PARTIAL, BLOCKED, UNKNOWN)


@dataclass(frozen=True)
class CheckInClassification:
    """Result of classifying one check-in message."""

    intent: str
    reason: str
    text: str

    @property
    def affirmative(self) -> bool:
        return self.intent == COMPLETION

    def as_dict(self) -> dict:
        return {"intent": self.intent, "reason": self.reason, "text": self.text,
                "affirmative": self.affirmative}


_BLOCKED_RE = re.compile(
    r"(?:卡住|卡死|阻塞|做不下去|无法继续|推进不了|"
    r"\bblocked\b|\bstuck\b|\bcan't\s+continue\b|\bcannot\s+continue\b)"
)

# Partial markers are checked before negation so "只做了一半" and
# "没做完，只做了一半" remain partial rather than being flattened to "not done".
_PARTIAL_RE = re.compile(
    r"(?:只做了一半|一半|一部分|大部分|部分完成|做了一点|写了一?点|"
    r"推进了一?部分|第[一二三四五六七八九十两0-9]+部分|基本完成|大体完成|"
    r"第[一二三四五六七八九十两0-9]+(?:步|章|节|题|项|阶段)|"
    r"前[一二三四五六七八九十两0-9]+(?:步|章|节|题|项)|"
    r"阶段[一二三四五六七八九十两0-9]|"
    r"\d{1,3}\s*(?:%|percent\b)|"
    r"\bpartial(?:ly)?\b|\bhalfway\b|\bhalf\s+done\b|\bsome\s+progress\b|"
    r"\bpart\s+of\b|\b(?:first|second|third|one|two|three)\s+"
    r"(?:part|step|section|chapter)\b|"
    r"\b(?:part|step|section|chapter)\s+(?:\d+|one|two|three|first|second|third)\b|"
    r"\b(?:part|step|section|chapter)\s+(?:is\s+)?(?:done|finished|complete)\b)"
)

_QUESTION_RE = re.compile(
    r"(?:[?？]|吗|呢|是不是|是否|有没有|能不能|可不可以|难道|"
    r"(?:做完|完成|写完|搞定)(?:了)?(?:没有|没)|做没做|对不对|不是吗|对吧|"
    r"\b(?:are|is|was|were)\s+(?:you|we|they|it|this|that|the\s+task)\b|"
    r"\b(?:do|does|did|have|has|had)\s+(?:you|we|they|it)\b|"
    r"\b(?:aren't|isn't|wasn't|weren't)\s+(?:i|you|we|they|it|this|that)\b|"
    r"\b(?:right|correct)\s*$)"
)

_UNCERTAIN_RE = re.compile(
    r"(?:可能|也许|或许|大概|好像|似乎|应该|应当|估计|"
    r"不确定|不一定|说不准|不好说|没法说|无法确定|不知道|没准|兴许|恐怕|吧|"
    r"\bmaybe\b|\bperhaps\b|\bprobably\b|\bpossibly\b|\blikely\b|"
    r"\bunsure\b|\buncertain\b|\bnot\s+sure\b|\bnot\s+certain\b|"
    r"\bi\s+think\b|\bi\s+believe\b|\bi\s+guess\b|\bkind\s+of\b|\bsort\s+of\b|"
    r"\bcan't\s+say\b|\bcannot\s+say\b|\bhard\s+to\s+say\b|"
    r"\bmight\s+be\b|\bmay\s+be\b|\bcould\s+be\b|"
    r"\bshould\s+be\b|\bought\s+to\s+be\b|\bcan't\s+tell\b|"
    r"\bdifficult\s+to\s+say\b|\bwho\s+knows\b)"
)

_NEAR_COMPLETION_RE = re.compile(
    r"(?:差不多|快(?:要)?(?:做完|完成|写完|搞定|弄完|做好)|"
    r"接近(?:完成|做完)|即将(?:完成|做完)|几乎(?:完成|做完)|"
    r"基本(?:上)?(?:做完|完成|写完|搞定|弄完|做好)|"
    r"大体(?:上)?(?:做完|完成|写完)|大致(?:做完|完成|写完)|"
    r"还差(?:一点|一点点|最后)|只差|就差|差一点|差点|就剩最后|"
    r"八九不离十|八成(?:做完|完成)|"
    r"\balmost\b|\bnearly\b|\bclose\s+to\b|\babout\s+to\b|"
    r"\bon\s+the\s+verge\b|\ball\s+but\b|\bpractically\b|\bpretty\s+much\b|"
    r"\bjust\s+about\b|\bnot\s+far\s+from\b|\bmostly\b)"
)

_NEGATIVE_RE = re.compile(
    r"(?:还没(?:有)?|尚未|"
    r"未(?:完成|做完|写完)|"
    r"没(?:有)?(?:做完|写完|完成|搞定|弄完|提交|交|上传|发送|发|开始|处理)|"
    r"\bnot\s+(?:(?:quite|really|fully|completely|entirely|actually|even|yet)\s+)?"
    r"(?:done|finished|complete|completed)\b|"
    r"\b(?:won't|will\s+not)\s+be\s+(?:done|finished|complete|completed)\b|"
    r"\bnot\s+quite\b|\bnever\s+(?:done|finished|complete|completed)\b|"
    r"\bnot\s+yet\b|"
    r"\b(?:isn't|aren't|wasn't|weren't)\s+(?:done|finished|complete|completed)\b|"
    r"\bnot\s+(?:fully|completely|entirely)\b|\b(?:still|yet)\s+to\b|"
    r"\bnot\s+(?:yet\s+)?(?:submitted|sent|uploaded|filed|turned\s+in)\b|"
    r"\b(?:haven't|hasn't|hadn't|didn't|doesn't|don't|"
    r"did\s+not|have\s+not|has\s+not|had\s+not|do\s+not|does\s+not)\b|"
    r"\bun(?:done|finished|completed)\b|"
    r"\bincomplete\b|\bstill\s+(?:not\s+)?(?:done|working|in\s+progress)\b|"
    r"\bfar\s+from\s+(?:done|finished|complete)\b|"
    r"\bnot\s+even\s+close\b|\b(?:barely|hardly)\s+(?:started|done)\b|"
    r"\bnothing\s+(?:is\s+)?done\b)"
)

_CAVEAT_RE = re.compile(
    r"(?:但是|不过|但|待(?:提交|审核|确认|处理)|还需|还需要|"
    r"仍需|还要|"
    r"\bbut\b|\bhowever\b|\bpending\b|\bawaiting\b|\bexcept\b|"
    r"\bstill\s+need\b|\bneed\s+to\b)"
)

_TEMPORARY_RE = re.compile(
    r"(?:暂时|先这样|先到这|到此为止|今天先|临时|"
    r"目前(?:只)?完成|到目前为止|阶段(?:性)?(?:完成|收尾)|"
    r"\bfor\s+(?:now|today|tonight)\b|\bfor\s+the\s+(?:day|night|moment)\b|"
    r"\bfor\s+the\s+time\s+being\b|\bfor\s+this\s+round\b|"
    r"\btemporarily\b|\bso\s+far\b|"
    r"\bup\s+to\s+now\b)"
)

_AFFIRMATIVE_RE = re.compile(
    r"(?:(?:已经|已|全部|都|终于)(?:完成|做完|写完|搞定|弄完|做好)(?:了|啦)?|"
    r"做完了|做完啦|完成了|搞定(?:了|啦)|弄完了|写完了|做好了|"
    r"\b(?:i\s+am|i'm|it\s+is|it's|all|already|finally|just)"
    r"\s+(?:done|finished|completed|complete)\b|"
    r"\bi\s+(?:have\s+)?(?:finished|completed)\b|"
    r"\bi(?:'ve|\s+have)\s+(?:finished|completed)\b|"
    r"\b(?:the\s+)?task\s+(?:is\s+)?(?:complete|completed|done|finished)\b|"
    r"\b(?:work|everything)\s+is\s+(?:done|finished|complete)\b)"
)


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.replace("’", "'").replace("‘", "'")
    return " ".join(value.split())


def classify_checkin(text: str) -> CheckInClassification:
    """Classify a check-in without guessing.

    The return value is an intent, not a task verdict. In particular, a
    COMPLETION intent is still only a user declaration and must not be treated
    as `machine_verified`.
    """
    original = " ".join(str(text or "").split())
    normalized = _normalize(text)
    folded = normalized.casefold()

    if not folded:
        return CheckInClassification(UNKNOWN, "空文本不能判断为完成", original)

    if _BLOCKED_RE.search(folded):
        return CheckInClassification(BLOCKED, "文本明确说被卡住或无法继续", original)

    if _PARTIAL_RE.search(folded):
        return CheckInClassification(PARTIAL, "文本明确说只完成了一部分", original)

    if _UNCERTAIN_RE.search(folded):
        return CheckInClassification(UNKNOWN, "文本不确定，不能当作完成声明", original)

    if _QUESTION_RE.search(folded):
        return CheckInClassification(UNKNOWN, "疑问句不是完成声明", original)

    if _NEGATIVE_RE.search(folded):
        return CheckInClassification(NOT_COMPLETED, "否定词优先于完成关键词", original)

    if _NEAR_COMPLETION_RE.search(folded):
        return CheckInClassification(
            UNKNOWN, "文本只表达接近完成，不能当作完成声明", original)

    if _CAVEAT_RE.search(folded):
        return CheckInClassification(UNKNOWN, "文本带有保留或未完成事项，不能当作明确完成", original)

    if _TEMPORARY_RE.search(folded):
        return CheckInClassification(UNKNOWN, "临时或阶段性说法不能当作完成声明", original)

    if _AFFIRMATIVE_RE.search(folded):
        return CheckInClassification(COMPLETION, "文本包含明确的完成声明", original)

    return CheckInClassification(UNKNOWN, "无法可靠判断，按未确认处理", original)
