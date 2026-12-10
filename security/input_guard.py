"""InputGuard：五道关。转义 → 校验 → PII脱敏 → 注入检测 → 敏感词过滤。"""
import re

from config import settings


# PII 正则：手机 / 身份证 / 邮箱
_PII_PATTERNS = {
    "phone": re.compile(r"(?<!\d)(1\d{10})(?!\d)"),
    "id_card": re.compile(r"(?<!\d)(\d{17}[\dXx])(?!\d)"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
}

# 注入攻击特征
_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"system\s*:\s*prompt",
    r"<\|.*\|>",
    r"__import__\s*\(",
    r"eval\s*\(",
]


def _escape(text: str) -> str:
    """转义：防止特殊字符注入。"""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _validate(text: str, max_len: int) -> tuple[bool, str]:
    if len(text) > max_len:
        return False, f"输入超过 {max_len} 字符"
    if not text.strip():
        return False, "输入为空"
    return True, ""


def _mask_pii(text: str) -> str:
    """PII 脱敏：手机/身份证/邮箱 → ***"""
    def _mask(m: re.Match) -> str:
        s = m.group(0)
        return s[0] + "***" + s[-1] if len(s) > 2 else "***"
    for pat in _PII_PATTERNS.values():
        text = pat.sub(_mask, text)
    return text


def _detect_injection(text: str) -> bool:
    low = text.lower()
    return any(re.search(p, low) for p in _INJECTION_PATTERNS)


def _filter_sensitive(text: str, words: list[str]) -> tuple[str, list[str]]:
    """返回 (原文, 命中的敏感词列表)。"""
    hits = [w for w in words if w in text]
    return text, hits


class InputGuard:
    """使用：result = await guard.check(raw_text)；result.ok 为 True 时取 result.text。"""

    def __init__(self, max_len: int = 2000, sensitive_words: list[str] | None = None):
        self.max_len = max_len
        # 优先用传入的，否则 fallback 到 settings（从 .env 读取）
        self._sensitive = sensitive_words if sensitive_words is not None else list(settings.sensitive_words)

    async def check(self, text: str) -> "InputResult":
        text = _escape(text)
        ok, err = _validate(text, self.max_len)
        if not ok:
            return InputResult(ok=False, text="", reason=err)
        text = _mask_pii(text)
        if _detect_injection(text):
            return InputResult(ok=False, text="", reason="疑似注入攻击")
        _, hits = _filter_sensitive(text, self._sensitive)
        if hits:
            return InputResult(ok=False, text="", reason=f"含敏感词: {hits}")
        return InputResult(ok=True, text=text, reason="")


from dataclasses import dataclass


@dataclass
class InputResult:
    ok: bool
    text: str
    reason: str
