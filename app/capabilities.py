"""能力体检：判断"这条回答链路"所需的模型/配置是否齐备。

设计目标：缺什么就明确说缺什么，而不是静默降级成"转人工"或空答案。
两类问题分开报告：
  * blocker —— 链路根本跑不起来（如没配 LLM），必须阻断输出并提示补配置；
  * warning —— 能跑但能力打折（如没配 embedding，语义向量检索退化为关键词召回）。

前端用 GET /capabilities 在对话页顶部做一次体检提示；/chat/sse 返回前也会
再查一次，确保"配置缺失"以结构化事件回给前端，而不是让用户看到空消息。
"""
from __future__ import annotations

from config import settings


def _llm_blockers(state) -> list[dict]:
    llm = getattr(state, "llm", None)
    configured = bool(llm is not None and getattr(llm, "is_configured", False))
    if configured:
        return []
    missing = [k for k in ("LLM_BASE_URL", "LLM_API_KEY") if not getattr(settings, k.lower(), "")]
    return [{
        "key": "llm",
        "label": "对话模型（LLM）",
        "severity": "blocker",
        "missing_env": missing or ["LLM_BASE_URL", "LLM_API_KEY"],
        "hint": "未配置对话模型，无法生成回答。请在 .env 填 LLM_BASE_URL / LLM_API_KEY（可选 LLM_MODEL）后重启后端。",
    }]


def _embedding_issues(state) -> list[dict]:
    embed = getattr(state, "embed", None)
    store = getattr(state, "vector_store", None)
    store_name = type(store).__name__ if store is not None else "None"
    if embed is not None:
        return []
    # 内存 FakeVectorStore 支持关键词兜底，只是拿不到语义向量
    return [{
        "key": "embedding",
        "label": "向量模型（Embedding）",
        "severity": "warning",
        "missing_env": ["EMBEDDING_BASE_URL", "EMBEDDING_API_KEY"],
        "hint": (
            f"未配置 embedding，当前向量库为 {store_name}，语义检索退化为关键词召回；"
            "需要向量检索时请配置 EMBEDDING_BASE_URL / EMBEDDING_API_KEY（可选 EMBEDDING_MODEL）。"
        ),
    }]


def _vector_notice(state) -> list[dict]:
    store = getattr(state, "vector_store", None)
    if store is None:
        return [{
            "key": "vector_store",
            "label": "向量存储",
            "severity": "warning",
            "missing_env": ["VECTOR_BACKEND", "QDRANT_URL"],
            "hint": "未接入持久化向量库，当前知识库仅存于进程内存，后端重启后会丢失。",
        }]
    return []


def check(state) -> dict:
    """返回 {ready, blockers, warnings, notes}。ready=False 时不应输出答案。"""
    issues = _llm_blockers(state) + _embedding_issues(state) + _vector_notice(state)
    blockers = [i for i in issues if i["severity"] == "blocker"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    return {
        "ready": not blockers,
        "blockers": blockers,
        "warnings": warnings,
    }


def blocking_message(blockers: list[dict]) -> str:
    """把 blocker 列表拼成一条用户能直接读懂、能照做的提示。"""
    parts = []
    for b in blockers:
        env = " / ".join(b.get("missing_env") or [])
        parts.append(f"缺少{b['label']}（{env}）")
    if not parts:
        return ""
    return "当前无法生成回答：" + "；".join(parts) + "。请在「设置与诊断」或 .env 中补齐后重启后端。"
