"""全局配置：从环境变量加载。"""
from dotenv import load_dotenv
load_dotenv()
import os
from dataclasses import dataclass, field


def _load_sensitive_words() -> tuple[str, ...]:
    raw = os.getenv("SENSITIVE_WORDS", "")
    return tuple(w.strip() for w in raw.split(",") if w.strip())


@dataclass
class Settings:
    # Redis
    redis_url: str = os.getenv("REDIS_URL", "")
    redis_tenant_prefix: str = "tenant"

    # LLM
    llm_model: str = os.getenv("LLM_MODEL", "deepseek-chat")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "")
    llm_timeout_s: float = 3.0

    # Embedding（OpenAI 兼容，空字符串表示未配置，build_embedding() 返回 None）
    embed_model: str = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    embed_api_key: str = os.getenv("EMBEDDING_API_KEY", "")
    embed_base_url: str = os.getenv("EMBEDDING_BASE_URL", "")

    # 向量库：留空 = 自动（有 QDRANT_URL 走 qdrant，否则 fake）；也可显式 qdrant / fake
    vector_backend: str = os.getenv("VECTOR_BACKEND", "")
    qdrant_url: str = os.getenv("QDRANT_URL", "")
    qdrant_api_key: str = os.getenv("QDRANT_API_KEY", "")
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "knowledge_embeddings")
    qdrant_vector_size: int = int(os.getenv("QDRANT_VECTOR_SIZE", "1024"))
    qdrant_distance: str = os.getenv("QDRANT_DISTANCE", "cosine")
    qdrant_timeout_s: float = float(os.getenv("QDRANT_TIMEOUT_S", "5"))
    # 多租户鉴权：HMAC 凭证签名密钥（留空 = 禁用鉴权，路由将拒绝认证请求）
    auth_secret: str = os.getenv("AUTH_SECRET", "")
    # dev/内网：允许 /dev/refresh-token 用"校验 secret"方式签发新凭证。
    # 生产默认关（False）；开了也只在校验调用方 secret 与 auth_secret 一致时才签，防外人白嫖。
    allow_dev_token: bool = os.getenv("ALLOW_DEV_TOKEN", "false").lower() in ("1", "true", "yes")

    # 置信度阈值
    confidence_high: float = 0.7
    confidence_low: float = 0.4

    # 限流
    rate_limit_capacity: float = 10.0
    rate_limit_refill: float = 2.0

    # 重试
    max_retries: int = 5
    retry_delay_s: float = 5.0

    # 敏感词（从 .env 的 SENSITIVE_WORDS 读取，逗号分隔）
    sensitive_words: tuple[str, ...] = _load_sensitive_words()

    # 可观测
    langfuse_public_key: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    langfuse_secret_key: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    prometheus_port: int = 9090
    prometheus_enabled: bool = os.getenv("PROMETHEUS_ENABLED", "true").lower() in ("1", "true", "yes")

    # 多级兜底（追加字段：webhook 通知地址留空 = 不推送，badcase 沉淀文件路径）
    fallback_webhook_url: str = os.getenv("FALLBACK_WEBHOOK_URL", "")
    fallback_badcase_path: str = os.getenv("FALLBACK_BADCASE_PATH", "eval/badcase.jsonl")

    # 热答案缓存
    cache_enabled: bool = os.getenv("ANSWER_CACHE_ENABLED", "true").lower() in ("1", "true", "yes")
    tenants: tuple[str, ...] = tuple(t.strip() for t in os.getenv("TENANTS", "default").split(",") if t.strip())

    # Agent tool routing（ReAct 工具调用路径）：默认关，开启后 classify_intent 之后插入
    # plan_action 节点，让 LLM 通过 tools 参数显式选择 search_order / lookup_policy /
    # create_ticket 工具，而非固定 RAG pipeline。生产可灰度。
    agent_tool_routing: bool = os.getenv("AGENT_TOOL_ROUTING", "false").lower() in ("1", "true", "yes")


settings = Settings()
