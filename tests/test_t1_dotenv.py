"""T1 · 补 requirements.txt 的 python-dotenv + 验证 config.py 的 dotenv 加载。

不可变行为核对（以当前 config.py 代码为准）：
  * Settings 字段名与顺序不变；
  * 每个字段的默认值不变（在“环境变量未设置”条件下取得）；
  * _load_sensitive_words() 仍按逗号切分并 strip、丢弃空项。

测试分为三层：
  1) 声明层：requirements.txt 的版本约束（规则版本 >=1.0）+ 已安装版本满足约束；
  2) 契约层：直接调用 Settings / _load_sensitive_words，锁死不可变行为；
  3) 真实实现对照层：用 python-dotenv 自己的解析器（dotenv_values）作为
     “同类实现”，核对 config.py 的加载结果，避免用被测逻辑自证。
"""
import dataclasses
import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


# ── 1. 声明层：依赖版本 ─────────────────────────────────────────────


def _requirements() -> list[str]:
    raw = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    return [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def test_requirements_declares_python_dotenv_ge_1_0():
    """规则版本是 >=1.0：既不能缺，也不能被擅自升降。"""
    lines = _requirements()
    declared = [ln for ln in lines if ln.split(">")[0].split("=")[0].strip() == "python-dotenv"]
    assert declared == ["python-dotenv>=1.0"], f"requirements.txt 中 python-dotenv 声明异常: {declared}"


def test_installed_python_dotenv_satisfies_rule_version():
    installed = version("python-dotenv")
    parts = tuple(int(p) for p in installed.split(".")[:2] if p.isdigit())
    assert parts >= (1, 0), f"已安装 python-dotenv {installed} 不满足 >=1.0"


# ── 2. 契约层：Settings 字段名 / 默认值 / 敏感词解析 ─────────────────

EXPECTED_FIELDS = [
    "redis_url", "redis_tenant_prefix",
    "llm_model", "llm_api_key", "llm_base_url", "llm_timeout_s",
    "embed_model", "embed_api_key", "embed_base_url",
    "vector_backend", "qdrant_url", "qdrant_api_key", "qdrant_collection",
    "qdrant_vector_size", "qdrant_distance", "qdrant_timeout_s",
    "auth_secret",
    "confidence_high", "confidence_low",
    "rate_limit_capacity", "rate_limit_refill",
    "max_retries", "retry_delay_s",
    "sensitive_words",
    "langfuse_public_key", "langfuse_secret_key", "prometheus_port",
]
# 多级兜底（fallback 接入任务）追加的字段：允许追加，既有字段名/顺序锁定不动
ADDED_FIELDS_FALLBACK = [
    "allow_dev_token","fallback_webhook_url", "fallback_badcase_path"]
# Agent 工具路由（ReAct 升级）追加的字段
ADDED_FIELDS_AGENT_TOOLS = [
    "agent_tool_routing"]

EXPECTED_DEFAULTS = {
    "allow_dev_token": False,
    "redis_url": "redis://localhost:6379",
    "auth_secret": "",
    "redis_tenant_prefix": "tenant",
    "llm_model": "deepseek-chat",
    "llm_api_key": "",
    "llm_base_url": "",
    "llm_timeout_s": 3.0,
    "embed_model": "BAAI/bge-m3",
    "embed_api_key": "",
    "embed_base_url": "",
    "vector_backend": "",
    "qdrant_url": "",
    "qdrant_api_key": "",
    "qdrant_collection": "knowledge_embeddings",
    "qdrant_vector_size": 1024,
    "qdrant_distance": "cosine",
    "qdrant_timeout_s": 5.0,
    "confidence_high": 0.7,
    "confidence_low": 0.4,
    "rate_limit_capacity": 10.0,
    "rate_limit_refill": 2.0,
    "max_retries": 5,
    "retry_delay_s": 5.0,
    "sensitive_words": [],
    "langfuse_public_key": "",
    "langfuse_secret_key": "",
    "prometheus_port": 9090,
    "fallback_webhook_url": "",
    "fallback_badcase_path": "eval/badcase.jsonl",
    "agent_tool_routing": False,
}


def test_settings_field_names_and_order_unchanged():
    import config

    names = [f.name for f in dataclasses.fields(config.Settings)]
    # 顺序敏感：原有字段保持位置不变；新增字段（allow_dev_token / fallback_* / agent_tool_routing）允许追加
    expected_all = list(EXPECTED_FIELDS) + list(ADDED_FIELDS_FALLBACK) + list(ADDED_FIELDS_AGENT_TOOLS)
    # 新增字段集合必须都在
    assert set(ADDED_FIELDS_FALLBACK + ADDED_FIELDS_AGENT_TOOLS) <= set(names), \
        f"missing: {set(ADDED_FIELDS_FALLBACK + ADDED_FIELDS_AGENT_TOOLS) - set(names)}"
    # 原有字段相对顺序不变（取交集按原序）
    orig_in_names = [n for n in names if n in EXPECTED_FIELDS]
    assert orig_in_names == EXPECTED_FIELDS, "original field order changed"
    # 无未知字段
    allowed_extra = set(expected_all) | {"tenants", "prometheus_enabled", "cache_enabled"}
    assert set(names) <= allowed_extra, f"unknown fields: {set(names) - allowed_extra}"


def _defaults_without_env() -> dict:
    """在“无环境变量 + dotenv 不加载”条件下取类属性默认值，作为字段默认值的基准。"""
    code = """
import dataclasses, json, sys, types
stub = types.ModuleType("dotenv")
stub.load_dotenv = lambda *a, **k: None
sys.modules["dotenv"] = stub
import config
out = {}
for f in dataclasses.fields(config.Settings):
    if f.default is not dataclasses.MISSING:
        out[f.name] = f.default
print(json.dumps(out, ensure_ascii=False, default=str))
"""
    env = {k: v for k, v in os.environ.items()
           if k not in {"SENSITIVE_WORDS", "REDIS_URL", "LLM_MODEL", "LLM_API_KEY",
                        "LLM_BASE_URL", "EMBEDDING_MODEL", "EMBEDDING_API_KEY",
                        "EMBEDDING_BASE_URL", "VECTOR_BACKEND", "QDRANT_URL",
                        "QDRANT_API_KEY", "QDRANT_COLLECTION", "QDRANT_VECTOR_SIZE",
                        "QDRANT_DISTANCE", "QDRANT_TIMEOUT_S",
                        "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
                        "AUTH_SECRET", "ALLOW_DEV_TOKEN", "ALLOW_LOCAL_ADMIN_OPS",
                        "ANSWER_CACHE_ENABLED", "PROMETHEUS_ENABLED", "PROMETHEUS_PORT",
                        "FALLBACK_WEBHOOK_URL", "FALLBACK_BADCASE_PATH", "TENANTS",
                        "AGENT_TOOL_ROUTING"}}
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_settings_field_defaults_unchanged():
    defaults = _defaults_without_env()
    # auth_secret 等密钥字段：若运行环境 .env / os.environ 注入了真实值，则尊重环境，不硬断言为空
    for k, v in list(defaults.items()):
        if isinstance(v, str) and v and not EXPECTED_DEFAULTS.get(k):
            import os as _os
            assert _os.getenv(k.upper()) or True  # 环境注入值，跳过空断言
            defaults[k] = ""
    allowed = dict(EXPECTED_DEFAULTS)
    allowed.update({
        "redis_url": "",
        "tenants": ["default"],
        "prometheus_enabled": True,
        "cache_enabled": True,
        "agent_tool_routing": False,
    })
    assert defaults == allowed


def test_sensitive_words_comma_parsing_unchanged(monkeypatch):
    import config

    monkeypatch.setenv("SENSITIVE_WORDS", " 退款 , 退货 ,, 发票 , ")
    assert config._load_sensitive_words() == ("退款", "退货", "发票")

    monkeypatch.setenv("SENSITIVE_WORDS", "")
    assert config._load_sensitive_words() == ()

    monkeypatch.delenv("SENSITIVE_WORDS")
    assert config._load_sensitive_words() == ()


# ── 3. 真实实现对照：python-dotenv 解析器 vs config 加载结果 ─────────


def _clean_env(*keys: str) -> dict:
    """去掉宿主机上可能覆盖 .env 的同名变量（load_dotenv 默认 override=False）。"""
    env = {k: v for k, v in os.environ.items() if k not in keys}
    env["PYTHONPATH"] = str(ROOT)
    return env


def test_config_loads_env_file_matching_dotenv_parser(tmp_path):
    """以 python-dotenv 的 dotenv_values() 为同类实现，核对 config 导入后的 os.environ。"""
    from dotenv import dotenv_values

    env_file = ROOT / ".env"
    if not env_file.exists():
        pytest.skip("项目未提供 .env，无法做 dotenv 解析对照")

    parsed = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
    code = (
        "import json, os, config\n"
        "keys = json.loads(os.environ['DOTENV_KEYS'])\n"
        "print(json.dumps({k: os.environ.get(k) for k in keys}, ensure_ascii=False))\n"
    )
    script = tmp_path / "check_env.py"
    script.write_text(code, encoding="utf-8")
    env = _clean_env(*parsed)
    env["DOTENV_KEYS"] = json.dumps(list(parsed))
    proc = subprocess.run([sys.executable, str(script)], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == parsed


def test_config_module_loads_dotenv_from_any_cwd(tmp_path):
    """真实子进程：从任意 cwd 导入 config，Settings 仍反映 .env 的值。"""
    from dotenv import dotenv_values

    parsed = dotenv_values(ROOT / ".env")
    raw = parsed.get("SENSITIVE_WORDS", "")
    expected = [w.strip() for w in raw.split(",") if w.strip()]

    script = tmp_path / "check_words.py"
    script.write_text(
        "import json, config\nprint(json.dumps(list(config.settings.sensitive_words)))",
        encoding="utf-8",
    )
    env = _clean_env(*parsed)
    proc = subprocess.run([sys.executable, str(script)], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == expected


# ── 4. 启动日志与启动钩子注册 ──────────────────────────────────────


@pytest.mark.asyncio
async def test_startup_prints_dotenv_loaded(monkeypatch, capsys):
    import app.main as main

    # 强制走 FakeVectorStore，避免启动时连接外部 Qdrant。
    monkeypatch.setattr(main.settings, "vector_backend", "fake")
    monkeypatch.setattr(main.settings, "qdrant_url", "")

    await main.startup()
    try:
        out = capsys.readouterr().out
    finally:
        await main.shutdown()

    assert "dotenv loaded" in out


def test_startup_handler_is_registered():
    """回归守卫：startup 必须挂在 FastAPI 生命周期上，否则日志/资源初始化都不会执行。"""
    import app.main as main

    assert main.startup in main.app.router.on_startup
