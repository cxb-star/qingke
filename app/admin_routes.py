"""知识库管理 API：管理面板后端（列表 / 详情 / 入库 / 归档 / 重建关键词索引）。

设计原则沿用项目既有约定：
  * 租户唯一可信来源 = HMAC 凭证（require_tenant），body 里的 tenant_id 只做一致性校验；
  * 降级优于崩溃：未配置 embedding / 向量库时返回明确错误码，不是 500；
  * 全部走 app.state 已注入的组件，不新建连接、不重复造轮子；
  * 写操作受 ALLOW_LOCAL_ADMIN_OPS 闸门保护（与 scripts/* 一致），
    生产可关；读操作只要求租户鉴权。

路由前缀 /admin/knowledge，挂载见 app/main.py。
"""
from __future__ import annotations

import os
import time

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from app.auth import require_tenant

router = APIRouter(prefix="/admin/knowledge")


def _admin_ops_enabled() -> bool:
    return os.getenv("ALLOW_LOCAL_ADMIN_OPS", "").lower() in ("1", "true", "yes")


def _require_admin_ops():
    if not _admin_ops_enabled():
        raise HTTPException(status_code=403, detail="admin ops disabled (set ALLOW_LOCAL_ADMIN_OPS=true)")


def _store(request: Request):
    store = getattr(request.app.state, "vector_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="vector store not configured")
    return store


class IngestRequest(BaseModel):
    content: str
    doc_type: str = "policy"
    keyword: str = ""
    title: str = ""
    tenant_id: str | None = None


class ArchiveRequest(BaseModel):
    doc_ids: list[str]
    reason: str = "manual"
    tenant_id: str | None = None


@router.get("/docs")
async def list_docs(request: Request, q: str = "", limit: int = 50, offset: int = 0):
    """分页列出当前租户的知识库文档（支持按正文/关键词过滤）。"""
    tenant_id = await require_tenant(request, None)
    store = _store(request)
    if not hasattr(store, "list_all"):
        raise HTTPException(status_code=501, detail="store does not support listing")
    docs = await store.list_all(tenant_id)

    rows = []
    needle = (q or "").strip().lower()
    for doc_id, info in docs.items():
        text = info.get("text", "") or ""
        meta = info.get("metadata", {}) or {}
        keyword = str(meta.get("keyword", "") or "")
        archived = bool(info.get("archived", False))
        if needle and needle not in text.lower() and needle not in keyword.lower() and needle not in doc_id.lower():
            continue
        rows.append({
            "doc_id": doc_id,
            "doc_type": meta.get("doc_type", "policy"),
            "keyword": keyword,
            "archived": archived,
            "content_version": info.get("content_version", 0),
            "preview": text[:120],
            "length": len(text),
        })

    total = len(rows)
    rows.sort(key=lambda r: r["doc_id"])
    page = rows[max(0, offset): max(0, offset) + max(0, min(limit, 200))]
    return {"total": total, "offset": offset, "limit": limit, "docs": page}


@router.get("/docs/{doc_id}")
async def get_doc(doc_id: str, request: Request, max_chars: int = 4000):
    """单篇文档详情（截断到 max_chars，避免大文档把响应撑爆）。"""
    tenant_id = await require_tenant(request, None)
    store = _store(request)
    texts = await store.get_text(tenant_id, [doc_id])
    if doc_id not in texts:
        raise HTTPException(status_code=404, detail="document not found")
    full = texts[doc_id]
    meta = {}
    if hasattr(store, "list_all"):
        all_docs = await store.list_all(tenant_id)
        meta = (all_docs.get(doc_id) or {}).get("metadata", {}) or {}
    return {
        "doc_id": doc_id,
        "text": full[:max_chars],
        "truncated": len(full) > max_chars,
        "length": len(full),
        "metadata": meta,
    }


@router.post("/ingest")
async def ingest(req: IngestRequest, request: Request):
    """入库一篇文档：切块 → embedding → upsert，并刷新内存规则索引。"""
    tenant_id = await require_tenant(request, req.tenant_id)
    _require_admin_ops()
    store = _store(request)
    embed = getattr(request.app.state, "embed", None)
    if embed is None:
        raise HTTPException(status_code=503, detail="embedding not configured; cannot ingest into vector store")
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="content is empty")

    answered_cache = getattr(request.app.state, "answer_cache", None)
    metadata_extra = {"keyword": req.keyword.strip(), "title": req.title.strip()}
    try:
        from knowledge.ingestion import ingest_document
        # keyword 写进 metadata 供启动时重建规则索引
        chunks = await ingest_document(
            store, tenant_id, req.content, doc_type=req.doc_type,
            embedding_model=embed.embed, answer_cache=answered_cache,
            metadata_extra=metadata_extra,
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"ingest failed: {e}")

    # 入审计（若可用）
    audit = getattr(request.app.state, "audit_log", None)
    if audit is not None and hasattr(audit, "record_review"):
        try:
            await audit.record_review(tenant_id, req.title or "(inline)", req.doc_type, "approved", chunks)
        except Exception:
            pass

    # 刷新规则索引：ingestion 的 doc_id 由内容指纹生成，按同一公式重建 chunk id，
    # 保证规则层（关键词快路径）与向量层看到同一批文档。
    retriever = getattr(request.app.state, "retriever", None)
    keyword = req.keyword.strip()
    if retriever is not None and keyword:
        try:
            import hashlib
            digest = hashlib.sha1(req.content.encode("utf-8")).hexdigest()[:12]
            ids = [f"doc_{digest}_chunk_{i}" for i in range(len(chunks))]
            retriever.rule_index.setdefault(f"{tenant_id}:{keyword}", []).extend(ids)
        except Exception:
            pass

    return {
        "ok": True,
        "tenant_id": tenant_id,
        "chunks": len(chunks),
        "doc_type": req.doc_type,
        "keyword": req.keyword.strip(),
    }


@router.post("/archive")
async def archive(req: ArchiveRequest, request: Request):
    """下架文档（归档后立即从检索结果中消失，并失效相关答案缓存）。"""
    tenant_id = await require_tenant(request, req.tenant_id)
    _require_admin_ops()
    if not req.doc_ids:
        raise HTTPException(status_code=400, detail="doc_ids is empty")
    store = _store(request)
    cache = getattr(request.app.state, "answer_cache", None)
    try:
        await store.archive(tenant_id, req.doc_ids, archived=True, answer_cache=cache)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"archive failed: {e}")
    return {"ok": True, "archived": req.doc_ids, "reason": req.reason}


@router.get("/stats")
async def stats(request: Request):
    """知识库概览：文档数 / 已归档数 / 各 doc_type 计数（管理面板首页用）。"""
    tenant_id = await require_tenant(request, None)
    store = _store(request)
    if not hasattr(store, "list_all"):
        raise HTTPException(status_code=501, detail="store does not support listing")
    docs = await store.list_all(tenant_id)
    by_type: dict[str, int] = {}
    archived = 0
    for info in docs.values():
        meta = info.get("metadata", {}) or {}
        t = str(meta.get("doc_type", "policy"))
        by_type[t] = by_type.get(t, 0) + 1
        if info.get("archived"):
            archived += 1
    return {
        "total": len(docs),
        "archived": archived,
        "active": len(docs) - archived,
        "by_type": by_type,
    }


# ── 多格式文件上传（控制面板"上传并入库"）──────────────────────────────


class UploadResult(BaseModel):
    accepted: list[dict]
    rejected: list[dict]
    store_target: str
    warnings: list[dict] = []


@router.post("/upload", response_model=UploadResult)
async def upload_files(
    files: list[UploadFile] = File(...),
    store_target: str = "local",
    keyword: str = "",
    request: Request = None,
):
    """上传多格式文件 → 解析 → 切块入库 → 原文落存储目标。

    支持 .txt .md .csv .tsv .json .html .xlsx .pdf；单文件失败只记入 rejected，
    不影响其它文件。原文按内容指纹命名（kb_{digest}），重复上传幂等。
    """
    tenant_id = await require_tenant(request, None)
    _require_admin_ops()
    from knowledge.parsers import extract_text
    from knowledge.ingestion import ingest_document
    from knowledge.cloud_store import KnowledgeFileStore
    import hashlib

    store = _store(request)
    embed = getattr(request.app.state, "embed", None)
    # 未配置 embedding 时仍允许入库：FakeVectorStore 会存文本，关键词/直觉层照常可用；
    # 真正需要向量的后端（Qdrant）会在 ingest 里抛错，下面统一转成明确的 503。
    embed_fn = embed.embed if embed is not None else None
    embedding_missing = embed is None
    store_name = type(store).__name__
    # 需要真实向量检索的后端若缺 embedding，宁可提前拒绝并说清缺什么，
    # 也不要存进去之后在检索阶段悄悄退化。
    if embedding_missing and "fake" not in store_name.lower():
        raise HTTPException(
            status_code=503,
            detail=f"当前向量库（{store_name}）需要 embedding：请配置 EMBEDDING_BASE_URL / EMBEDDING_API_KEY 后重试",
        )

    target = (store_target or getattr(request.app.state, "kb_store_target", "local") or "local").strip().lower()
    if target not in ("local", "s3"):
        target = "local"
    fs = KnowledgeFileStore(target=target)
    cache = getattr(request.app.state, "answer_cache", None)
    meta_extra = {"keyword": keyword.strip(), "source": "upload"}

    accepted, rejected = [], []
    for uf in files:
        name = uf.filename or "unnamed"
        data = await uf.read()
        text, err = extract_text(data, name)
        if text is None:
            rejected.append({"file": name, "reason": err})
            continue
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        try:
            chunks = await ingest_document(
                store, tenant_id, text, doc_type="kb",
                embedding_model=embed_fn, answer_cache=cache,
                metadata_extra=meta_extra,
            )
            put = fs.put(tenant_id, f"kb_{digest}", data)
            accepted.append({
                "file": name, "doc_id": f"kb_{digest}", "chunks": len(chunks),
                "chars": len(text), "store_target": put.target,
            })
        except ValueError as e:
            if "embedding" in str(e).lower():
                raise HTTPException(
                    status_code=503,
                    detail="当前向量库需要 embedding：请配置 EMBEDDING_API_KEY / EMBEDDING_BASE_URL",
                )
            rejected.append({"file": name, "reason": f"ValueError: {e}"})
        except Exception as e:  # noqa: BLE001
            rejected.append({"file": name, "reason": f"{e.__class__.__name__}: {e}"})
    return UploadResult(
        accepted=accepted,
        rejected=rejected,
        store_target=fs.target,
        warnings=(
            [{
                "key": "embedding",
                "severity": "warning",
                "missing_env": ["EMBEDDING_BASE_URL", "EMBEDDING_API_KEY"],
                "hint": "未配置 embedding：本次入库只用关键词召回，语义检索不可用；补齐后需重新入库。",
            }]
            if embedding_missing and accepted else []
        ),
    )


@router.get("/files")
async def list_files(request: Request):
    """列出原文存储目标里的文件（与向量库 doc_id 分开看）。"""
    tenant_id = await require_tenant(request, None)
    from knowledge.cloud_store import KnowledgeFileStore
    target = getattr(request.app.state, "kb_store_target", "local") or "local"
    fs = KnowledgeFileStore(target=target)
    return {"store_target": fs.target, "files": fs.list_files(tenant_id)}


# ── 混合检索（语义 ∥ 直觉小模型 ∥ 提示词优化）──────────────────────────


class SearchRequest(BaseModel):
    question: str
    use_llm_opt: bool = True
    top_k: int = 4
    tenant_id: str | None = None


@router.post("/search")
async def search(req: SearchRequest, request: Request):
    """三层混合检索：返回命中片段及其所属层，供控制面板验证"选到合适数据"。"""
    tenant_id = await require_tenant(request, req.tenant_id)
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="question is empty")

    from knowledge.retrieval import HybridRetriever
    from knowledge.retriever import Retriever

    store = _store(request)
    base = getattr(request.app.state, "retriever", None)
    if tenant_id != "default" and base is not None:
        # 非默认租户：过滤出该租户的关键词索引，复制一份 Retriever（与 /chat 同策略）
        rule_index = {k: v for k, v in base.rule_index.items() if k.startswith(f"{tenant_id}:")}
        base = Retriever(store, base.embed, rule_index=rule_index, top_k=base.top_k)
    if base is None:
        raise HTTPException(status_code=503, detail="retriever not configured")

    llm_client = getattr(request.app.state, "llm", None)
    llm_ready = llm_client is not None and getattr(llm_client, "is_configured", True)

    async def _llm_call(prompt: str) -> str:
        return await llm_client.ainvoke(prompt)

    hr = HybridRetriever(
        retriever=base, vector_store=store, corpus_loader=store.list_all,
        llm=_llm_call if llm_ready else None, top_k=base.top_k,
    )
    hr.enable_llm_opt = req.use_llm_opt
    hr.top_k = max(1, min(req.top_k, 10))
    result = await hr.retrieve(req.question, tenant_id)
    return {
        "hits": [
            {"doc_id": h.doc_id, "text": h.text, "score": h.score,
             "via": h.via, "content_version": h.content_version}
            for h in result.hits
        ],
        "confidence": result.confidence,
        "tiers_used": result.tiers_used,
        "llm_opt_applied": result.llm_opt_applied,
        "optimized_query": result.optimized_query,
    }


# ── 工单管理（面板工单时间线）──────────────────────────────────────────


@router.get("/tickets")
async def admin_tickets(request: Request, status: str = "open", limit: int = 100):
    """当前租户工单列表（默认 open），含状态流转时间线。"""
    tenant_id = await require_tenant(request, None)
    store = getattr(request.app.state, "ticket_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="ticket store not configured")

    if status == "open":
        ids = await store.list_open(tenant_id)
    else:
        # 非 open：扫描该租户全部工单 hash 主键（list_ids 已过滤 :history 子键），
        # 再按状态过滤。数据量大时应改为索引
        ids = await store.list_ids(tenant_id)

    rows = []
    for no in ids[:max(0, min(limit, 500))]:
        data = await store.get(tenant_id, no)
        if not data:
            continue
        if status != "open" and data.get("status") != status:
            continue
        history = await store.history(tenant_id, no) if hasattr(store, "history") else []
        rows.append({
            "ticket_no": no,
            "user_id": data.get("user_id", ""),
            "question": data.get("question", ""),
            "team": data.get("team", "general"),
            "priority": data.get("priority", "normal"),
            "status": data.get("status", ""),
            "created_at": data.get("created_at", ""),
            "updated_at": data.get("updated_at", ""),
            "history": history,
        })
    return {"total": len(rows), "tickets": rows}


@router.get("/tickets/{ticket_no}")
async def admin_ticket_detail(ticket_no: str, request: Request):
    """单工单详情 + 全量状态流转时间线。"""
    tenant_id = await require_tenant(request, None)
    store = getattr(request.app.state, "ticket_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="ticket store not configured")
    data = await store.get(tenant_id, ticket_no)
    if not data:
        raise HTTPException(status_code=404, detail="ticket not found")
    history = await store.history(tenant_id, ticket_no) if hasattr(store, "history") else []
    return {**data, "history": history}
