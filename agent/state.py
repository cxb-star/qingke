"""AgentState 定义：全链路共享状态。"""
from typing import TypedDict, Annotated
from operator import add


class AgentState(TypedDict, total=False):
    # 基础
    user_id: str
    tenant_id: str
    session_id: str
    question: str
    trace_id: str

    # 意图识别
    intent: str
    tier: str  # "rule" | "vector" | "llm"
    confidence: float

    # 检索
    # 注意：这两个字段是「本轮检索快照」，必须整轮覆盖而不是累加——
    # 用 add reducer 时，clarify 循环会重跑 retrieve_docs，来源会成倍堆叠
    # （曾出现 sources 返回 12 条、同一文档重复 3 次）。
    retrieved_docs: list[dict]
    rerank_score: float
    sources: list[str]

    # 生成
    answer: str
    marked_reference: bool  # 0.4<=c<0.7 时标注"仅供参考"

    # 兜底
    clarify_round: int
    need_human: bool

    # 工单
    ticket_no: str | None
    created_ticket: bool

    # Agent 工具路由（ReAct 升级）：plan 是 plan_action 选出的动作
    #   {"tool": "search_order"|"lookup_policy"|"create_ticket", "args": {...}}
    # tool_result 是工具执行结果（成功/失败都记录，供生成节点引用）
    plan: dict
    tool_result: dict
    direct_answer: bool

    # 运行时注入（不进 LangGraph 序列化）
    llm: object
    retriever: object
    ticket_store: object
    fallback: object

    # 追踪
    trace: Annotated[list[dict], add]
    latency_ms: float
