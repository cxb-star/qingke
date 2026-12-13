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
        # 必须带 [来源N] 标记：输出守卫要求答案引用来源，否则整段会被清空。
        docs="\n".join(
            f"[来源{i + 1}] {d.get('text', d.get('doc_id', ''))}"
            for i, d in enumerate(docs)
        ) or "（无候选文档）",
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
        # 生成模型不可用（限流/超时）时不要丢空答案：检索已命中就把原始条款摘出来，
        # 并标注"需人工确认"，让用户至少拿到可执行的信息，而不是一句"转人工"。
        excerpt = _fallback_excerpt(docs)
        if excerpt:
            return {
                "answer": (
                    "（生成模型繁忙，以下为知识库原文摘录，请以客服确认为准）\n\n"
                    f"{excerpt}\n\n{_source_list(len(docs))}"
                ),
                "confidence": confidence,
                "sources": state.get("sources", []),
                "marked_reference": True,
                "need_human": True,
                "trace": [{"node": "generate_answer", "status": "fallback_excerpt",
                           "reason": "LLMUnavailable"}],
            }
        return {"answer": "", "need_human": True,
                "trace": [{"node": "generate_answer", "status": "failed",
                           "reason": "LLMUnavailable"}]}


def _fallback_excerpt(docs: list[dict], max_chars: int = 320) -> str:
    """把检索到的文档拼成一段可读摘录（去重、截断）。"""
    seen: set[str] = set()
    parts: list[str] = []
    total = 0
    for i, d in enumerate(docs, start=1):
        text = (d.get("text") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        room = max_chars - total
        if room <= 0:
            break
        parts.append(f"[来源{i}] {text[:room]}")
        total += len(parts[-1])
    return "\n\n".join(parts).strip()


def _source_list(n: int) -> str:
    """输出守卫要求的来源引用标记，如 [来源1] [来源2]。"""
    return " ".join(f"[来源{i}]" for i in range(1, n + 1))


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

# ── Agent 工具路由（ReAct 升级，AGENT_TOOL_ROUTING=true 时启用）─────────────

_PLAN_PROMPT = """你是客服 Agent 的决策器。根据用户问题，决定下一步动作。

可用动作（工具）：
- search_order(order_id)：查询订单/物流，需要订单号
- lookup_policy(query)：检索知识库文档（政策/规则/FAQ）
- create_ticket(summary)：用户明确要转人工/投诉/需要人工处理时建工单
- direct_answer：问题简单且你能直接回答（如问候、闲聊）时选它

规则：
1. 问题涉及具体订单/物流 → search_order（从问题中提取订单号；没有订单号就先追问）
2. 政策/规则/售后流程类 → lookup_policy
3. 明确转人工/投诉/情绪激烈 → create_ticket
4. 只有寒暄或你能确定回答 → direct_answer
5. 不确定时优先 lookup_policy

只输出 JSON：{{"tool": "工具名", "args": {{...}}, "reason": "一句话"}}
用户问题：{question}
"""


async def plan_action(state: AgentState) -> dict:
    """ReAct 规划节点：让 LLM 通过 tools 参数选择工具；端点不支持 tools 时降级 direct_answer。"""
    from agent.tools import TOOL_SCHEMAS

    llm = state.get("llm")
    question = state["question"]

    # 无 LLM：不规划，交回 retrieve 维持旧行为
    if llm is None:
        return {"plan": {"tool": "lookup_policy", "args": {"query": question}, "reason": "no_llm_fallback"},
                "trace": [{"node": "plan_action", "status": "fallback_no_llm"}]}

    prompt = _PLAN_PROMPT.format(question=question)
    try:
        message = await llm.ainvoke_with_tools(prompt, TOOL_SCHEMAS)
    except NotImplementedError:
        # 端点无工具能力：降级为"总是先查知识库"，等价于旧 RAG 路径
        return {"plan": {"tool": "lookup_policy", "args": {"query": question}, "reason": "tools_unsupported"},
                "trace": [{"node": "plan_action", "status": "tools_unsupported"}]}
    except Exception:
        return {"plan": {"tool": "lookup_policy", "args": {"query": question}, "reason": "plan_error"},
                "trace": [{"node": "plan_action", "status": "error"}]}

    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        fn = tool_calls[0].get("function", {})
        name = fn.get("name", "")
        raw_args = fn.get("arguments", "{}")
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
        except (json.JSONDecodeError, ValueError):
            args = {}
        if name in ("search_order", "lookup_policy", "create_ticket"):
            default_args = {"search_order": {"order_id": ""}, "lookup_policy": {"query": question},
                            "create_ticket": {"summary": question}}[name]
            merged = {**default_args, **(args or {})}
            return {"plan": {"tool": name, "args": merged, "reason": "llm_tool_call"},
                    "trace": [{"node": "plan_action", "status": "tool", "tool": name}]}

    # LLM 选择直接回答
    return {"plan": {"tool": "direct_answer", "args": {}, "reason": "llm_direct"},
            "content_hint": message.get("content", ""),
            "trace": [{"node": "plan_action", "status": "direct"}]}


async def call_tool(state: AgentState) -> dict:
    """执行 plan 选中的工具，结果写入 state.tool_result；建单类工具顺带落工单号。"""
    from agent.tools import ToolContext, run_tool

    plan = state.get("plan") or {}
    name = plan.get("tool", "")
    args = plan.get("args", {}) or {}

    ctx = ToolContext(
        tenant_id=state.get("tenant_id", "default"),
        user_id=state.get("user_id", "unknown"),
        history=state.get("history", []),
        retriever=state.get("retriever"),
        fallback=state.get("fallback"),
        order_service=state.get("order_service"),
    )
    result = await run_tool(name, args, ctx)

    update = {"tool_result": result,
              "trace": [{"node": "call_tool", "tool": name, "ok": bool(result.get("ok"))}]}
    if name == "lookup_policy" and result.get("ok"):
        # 回填检索结果，复用既有置信度三段路由（≥0.7 直出 / 0.4~0.7 标参考 / <0.4 追问）
        docs = result.get("result") or []
        update["retrieved_docs"] = docs
        update["confidence"] = float(result.get("confidence", 0.0))
        update["sources"] = [f"[来源{i + 1}]" for i in range(len(docs))]
    if name == "create_ticket" and result.get("ok") and result.get("ticket_no"):
        update["ticket_no"] = result["ticket_no"]
        update["created_ticket"] = True
        update["need_human"] = True
    return update


async def generate_from_tool(state: AgentState) -> dict:
    """基于工具结果生成回答：知识库结果走既有生成；订单/直接回答走 LLM 或有据应答。"""
    from guardrails.timeout import complete_with_retry, LLMUnavailable

    plan = state.get("plan") or {}
    tool = plan.get("tool", "")
    tool_result = state.get("tool_result") or {}

    # 建单：直接把 fallback 返回的 message 作为回答（含工单号）
    if tool == "create_ticket":
        return {"answer": tool_result.get("message", ""),
                "need_human": True,
                "ticket_no": tool_result.get("ticket_no") or state.get("ticket_no"),
                "trace": [{"node": "generate_answer", "status": "ticket_via_tool"}]}

    llm = state.get("llm")
    if llm is None:
        return {"answer": tool_result.get("message", "") or "LLM 未配置", "need_human": True}

    # search_order：把工具消息作为事实交给 LLM 组织语言，禁止编造
    if tool == "search_order":
        facts = tool_result.get("message", "") if tool_result.get("ok") else f"订单查询失败：{tool_result.get('error','')}"
        prompt = (
            "你是客服。只能依据下列订单系统返回的事实回答，不要编造订单状态。\n"
            f"事实：{facts}\n用户问题：{state['question']}"
        )
        try:
            answer = await complete_with_retry(llm, prompt, tenant_id=state.get("tenant_id", "default"))
        except LLMUnavailable:
            return {"answer": facts, "need_human": True}
        return {"answer": answer, "trace": [{"node": "generate_answer", "status": "order_from_tool"}]}

    # direct_answer：无检索依据的直接回答（仅用于寒暄/明确无需查库的场景）
    hint = state.get("content_hint", "")
    if hint:
        return {"answer": hint, "trace": [{"node": "generate_answer", "status": "direct_answer"}]}
    try:
        answer = await complete_with_retry(llm, state["question"], tenant_id=state.get("tenant_id", "default"))
    except LLMUnavailable:
        return {"answer": "", "need_human": True}
    return {"answer": answer, "trace": [{"node": "generate_answer", "status": "direct_answer"}]}


def route_after_plan(state: AgentState) -> str:
    """plan_action 之后的分流：direct_answer / call_tool(执行后生成)。"""
    plan = state.get("plan") or {}
    tool = plan.get("tool", "")
    if tool == "direct_answer":
        return "direct"
    return "tool"
