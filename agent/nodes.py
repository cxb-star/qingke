"""LangGraph 节点：每个节点只做一件事，失败统一走 fallback 兜底。"""
import json
from agent.state import AgentState
from content_versions import content_version
from agent.prompts import GENERATE_ANSWER, INTENT_CLASSIFY

TICKET_SIGNALS = ("转人工", "投诉", "找客服", "找管理员", "升级", "找负责人")

INTENTS = ("refund", "return", "reship", "compensate", "promo", "ticket", "clarify")
_INTENT_TEAM = {
    "refund": "aftersales", "return": "aftersales", "reship": "aftersales",
    "compensate": "quality", "promo": "ops", "ticket": "general", "clarify": "general",
}
_VALID_INTENTS = set(INTENTS)


def _route_key(state: AgentState) -> str:
    if state.get("confidence", 0.0) >= 0.7:
        return "generate"
    return "retrieve"


async def _fetch_doc_texts(retriever, doc_refs: list[dict], tenant_id: str) -> list[dict]:
    out = []
    if retriever.vector_store is None:
        return doc_refs
    ids = [d.get("doc_id", "") for d in doc_refs if d.get("doc_id")]
    texts = await retriever.vector_store.get_text(tenant_id, ids)
    for d in doc_refs:
        did = d.get("doc_id", "")
        item = {k: v for k, v in d.items()}
        if did in texts:
            item["text"] = texts[did]
            item["content_version"] = item.get("content_version") or content_version(texts[did])
        out.append(item)
    return out



# ── 节点 ─────────────────────────────────────────────

async def classify_intent(state: AgentState) -> dict:
    question = state["question"]
    tenant_id = state.get("tenant_id", "default")

    if any(s in question.lower() for s in TICKET_SIGNALS):
        return {"intent": "ticket", "tier": "rule", "confidence": 1.0,
                "trace": [{"node": "classify_intent", "tier": "rule", "result": "ticket"}]}

    retriever = state.get("retriever")
    if retriever is not None:
        rule_docs = await retriever._recall_rule(question, tenant_id)
        if rule_docs:
            filled = await _fetch_doc_texts(retriever, rule_docs, tenant_id)
            return {"intent": "auto", "tier": "rule", "confidence": 1.0,
                    "retrieved_docs": filled,
                    "sources": [f"[来源{i+1}]" for i in range(len(filled))],
                    "trace": [{"node": "classify_intent", "tier": "rule",
                                "hits": len(rule_docs)}]}

    # LLM 兜底层：规则层 miss 且注入了 llm 时走语义分类
    llm = state.get("llm")
    if llm is not None:
        llm_result = await _classify_intent_by_llm_async(llm, question, tenant_id)
        if llm_result is not None:
            return llm_result

    return {"intent": "auto", "tier": "rule", "confidence": 0.0,
            "trace": [{"node": "classify_intent", "tier": "rule", "result": "miss"}]}


def _parse_llm_json(raw: str) -> dict | None:
    """Extract JSON object from raw LLM output, tolerating markdown code-block wrapping."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        import json as _json
        return _json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None

async def _classify_intent_by_llm_async(llm, question: str, tenant_id: str) -> dict | None:
    """async 入口：调 complete_with_retry，失败回退 None。"""
    from guardrails.timeout import complete_with_retry, LLMUnavailable
    prompt = INTENT_CLASSIFY.format(question=question)
    try:
        raw = await complete_with_retry(llm, prompt, tenant_id=tenant_id)
    except LLMUnavailable:
        return None

    data = _parse_llm_json(raw)
    if data is None:
        return None
    intent = str(data.get("intent", "")).strip().lower()
    if intent not in _VALID_INTENTS:
        return None
    try:
        confidence = min(1.0, max(0.0, float(data.get("confidence", 0.0) or 0.0)))
    except (TypeError, ValueError):
        confidence = 0.0

    if intent != "ticket" and any(s in question.lower() for s in TICKET_SIGNALS):
        intent = "ticket"
        confidence = 1.0

    return {
        "intent": intent,
        "confidence": confidence,
        "tier": "llm",
        "trace": [{"node": "classify_intent", "tier": "llm",
                   "result": intent, "confidence": confidence}],
    }

_INTENT_TEAM = {
    "refund": "aftersales", "return": "aftersales", "reship": "aftersales",
    "compensate": "quality", "promo": "ops", "ticket": "general", "clarify": "general", "auto": "general",
}


async def retrieve_docs(state: AgentState) -> dict:
    retriever = state.get("retriever")
    tenant_id = state.get("tenant_id", "default")
    question = state["question"]

    if retriever is None:
        return {"confidence": 0.0,
                "trace": [{"node": "retrieve_docs", "status": "skipped"}]}

    result = await retriever.recall(question, tenant_id)
    filled = await _fetch_doc_texts(retriever, result.docs, tenant_id)
    return {
        "retrieved_docs": filled,
        "confidence": result.confidence,
        "sources": result.source_refs,
        "tier": result.tier,
        "trace": [{"node": "retrieve_docs", "tier": result.tier,
                   "doc_count": len(result.docs), "confidence": result.confidence}],
    }


async def route_after_retrieve(state: AgentState) -> str:
    c = state.get("confidence", 0.0)
    if c >= 0.7:
        return "generate"
    elif c >= 0.4:
        return "generate_reference"
    else:
        return "clarify"


async def generate_answer(state: AgentState) -> dict:
    from guardrails.timeout import complete_with_retry, LLMUnavailable

    llm = state.get("llm")
    if llm is None:
        return {"answer": "LLM 未配置，请设置 LLM_API_KEY", "need_human": True}

    docs = state.get("retrieved_docs", [])
    confidence = state.get("confidence", 0.0)
    marked = 0.4 <= confidence < 0.7

    prompt = GENERATE_ANSWER.format(
        history="\n".join(f"Q: {h.get('q','')}\nA: {h.get('a','')}" for h in state.get("history", [])),
        docs="\n".join(d.get("text", d.get("doc_id", "")) for d in docs) or "（无候选文档）",
        question=state["question"],
    )
    try:
        answer = await complete_with_retry(llm, prompt, tenant_id=state.get("tenant_id", "default"))
        return {
            "answer": answer,
            "confidence": confidence,
            "marked_reference": marked,
            "sources": state.get("sources", []),
            "trace": [{"node": "generate_answer", "status": "success",
                       "marked_reference": marked}],
        }
    except LLMUnavailable:
        return {"answer": "", "need_human": True,
                "trace": [{"node": "generate_answer", "status": "failed",
                           "reason": "LLMUnavailable"}]}


async def clarify_loop(state: AgentState) -> dict:
    """低置信度兜底：统一交给 MultiLevelFallback（追问≤2轮 → 转人工建单 + webhook/badcase）。

    state 未注入 fallback 时保持旧的内置行为（追问 2 轮后 need_human），
    保证 graph 级测试（ticket_store/fallback 均为 None）的既有断言不被破坏。
    """
    fallback = state.get("fallback")
    if fallback is None:
        round_no = state.get("clarify_round", 0) + 1
        if round_no > 2:
            return {"clarify_round": round_no, "need_human": True}
        return {"clarify_round": round_no}

    result = await fallback.handle_low_confidence(
        tenant_id=state.get("tenant_id", "default"),
        user_id=state.get("user_id", "unknown"),
        question=state["question"],
        history=state.get("history", []),
        confidence=state.get("confidence", 0.0),
        clarify_round=state.get("clarify_round", 0),
    )
    if result["action"] == "clarify":
        # fallback 的 clarify_round 返回值为"下次该传的值"，直接写回 state
        return {"clarify_round": result["clarify_round"],
                "answer": result.get("message", ""),
                "trace": [{"node": "clarify_loop", "status": "clarify",
                           "round": result["clarify_round"]}]}
    # action == "ticket"：工单已由 fallback._create_ticket 建好（含 webhook/badcase），
    # 本节点只透传结果，ticket 节点因 created_ticket 已是 True 而跳过（去重）
    return {"need_human": True, "created_ticket": True,
            "ticket_no": result["ticket_no"],
            "answer": result.get("message", ""),
            "trace": [{"node": "clarify_loop", "status": "ticket",
                       "ticket_no": result["ticket_no"], "via": "fallback"}]}


async def ticket_if_needed(state: AgentState) -> dict:
    """建工单：优先经 MultiLevelFallback（webhook + badcase），未注入时回退直连 TicketStore。"""
    ticket_store = state.get("ticket_store")
    tenant_id = state.get("tenant_id", "default")
    user_id = state.get("user_id", "unknown")
    question = state.get("question", "")

    if state.get("created_ticket") and state.get("ticket_no"):
        # 低置信度路径已在 clarify_loop 内经 fallback 建单 → 幂等跳过，防止重复建单
        return {"created_ticket": True, "ticket_no": state["ticket_no"],
                "trace": [{"node": "ticket", "status": "skipped_already_created",
                            "ticket_no": state["ticket_no"]}]}

    fallback = state.get("fallback")
    if fallback is not None:
        # 强信号"转人工"与低置信度转人工统一走 fallback 建单入口
        result = await fallback.handle_user_request_human(
            tenant_id=tenant_id, user_id=user_id, question=question,
            history=state.get("history", []),
        )
        return {
            "ticket_no": result.get("ticket_no", ""),
            "created_ticket": True,
            "need_human": True,
            "trace": [{"node": "ticket", "status": "created",
                       "ticket_no": result.get("ticket_no", ""), "via": "fallback"}],
        }

    context = {
        "history": state.get("history", []),
        "confidence": state.get("confidence", 0.0),
        "clarify_rounds": state.get("clarify_round", 0),
        "suggested_team": _INTENT_TEAM.get(state.get("intent", ""), "general"),
        "suggested_priority": "urgent" if state.get("need_human") else "normal",
    }

    if ticket_store is None:
        # 未注入 store：降级返回，不写工单
        return {"created_ticket": False, "ticket_no": None,
                "trace": [{"node": "ticket", "status": "skipped_no_store"}]}

    no = await ticket_store.create(
        tenant_id=tenant_id, user_id=user_id, question=question,
        team=context["suggested_team"], priority=context["suggested_priority"],
        context=context,
    )
    return {
        "ticket_no": no,
        "created_ticket": True,
        "need_human": True,
        "trace": [{"node": "ticket", "status": "created", "ticket_no": no}],
    }
