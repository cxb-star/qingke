"""OutputGuard：三道关。来源引用 → 合规检查 → 敏感词二次过滤。"""
import re

from config import settings

# 来源引用格式：[来源N]
_SOURCE_RE = re.compile(r"\[来源\d+\]")

# 合规：禁止承诺做不到的事（示例关键词）
_COMPLIANCE_FORBIDDEN = ["保证100%", "绝对没问题", "立即到账", "马上退款到账"]


class OutputGuard:
    def __init__(self, sensitive_words: list[str] | None = None):
        # 优先用传入的，否则 fallback 到 settings（从 .env 读取）
        self._sensitive = sensitive_words if sensitive_words is not None else list(settings.sensitive_words)

    def check(self, answer: str, has_docs: bool = True) -> "OutputResult":
        issues: list[str] = []
        text = answer

        # 关1：有来源文档但答案里没有 [来源N] → 强制清空，不让 LLM 编造内容流出
        if has_docs and not _SOURCE_RE.search(text):
            issues.append("缺少来源引用 [来源N]")
            text = ""  # 无来源就拒绝返回

        # 关2：合规检查
        for w in _COMPLIANCE_FORBIDDEN:
            if w in text:
                issues.append(f"合规违规: {w}")
                text = text.replace(w, "（已按政策核实）")

        # 关3：敏感词二次过滤
        for w in self._sensitive:
            if w in text:
                issues.append(f"敏感词: {w}")
                text = text.replace(w, "*")

        return OutputResult(ok=not issues, text=text, issues=issues)


from dataclasses import dataclass, field


@dataclass
class OutputResult:
    ok: bool
    text: str
    issues: list[str] = field(default_factory=list)
