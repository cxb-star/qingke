"""Re-index: read existing docs from VectorStore, fill in embeddings via EmbeddingClient."""
import argparse
import asyncio
import os
from knowledge.vector_store import get_vector_store
from llm import build_embedding
from config import settings


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", help="Target tenant, process all if omitted")
    args = parser.parse_args()

    vs = get_vector_store(settings)
    embed = build_embedding()
    if not os.getenv("ALLOW_LOCAL_ADMIN_OPS", "").lower() in ("1", "true", "yes"):
        print("[reindex] 拒绝执行：未启用本地管理员模式或未提供有效服务凭证")
        return

    if embed is None:
        print("[reindex] EMBEDDING_API_KEY or EMBEDDING_BASE_URL not set, skipping")
        return

    if hasattr(vs, "_data"):
        tenant_ids = {args.tenant} if args.tenant else vs._tenant_collections
    else:
        tenant_ids = {args.tenant} if args.tenant else {"default"}

    for tid in tenant_ids:
        all_docs = await vs.list_all(tid) if hasattr(vs, "list_all") else {}
        pending = []
        for did, info in all_docs.items():
            if info.get("embedding") is None:
                pending.append((did, info.get("text", ""), info.get("metadata", {})))
        if not pending:
            print(f"  [{tid}] no pending docs")
            continue
        print(f"  [{tid}] embedding {len(pending)} docs...")
        docs_list = [d[1] for d in pending]
        metas = [d[2] for d in pending]
        ids = [d[0] for d in pending]
        embeddings = await asyncio.gather(*[embed.embed(d) for d in docs_list])
        valid = [(ids[i], docs_list[i], metas[i], embeddings[i])
                 for i in range(len(ids)) if embeddings[i] is not None]
        if valid:
            await vs.add(tid, [v[0] for v in valid], [v[1] for v in valid],
                         [v[2] for v in valid], [v[3] for v in valid])
            print(f"    upserted {len(valid)} docs")
        else:
            print("    all embeddings failed, skipping")
    await embed.aclose()
    print("done")


if __name__ == "__main__":
    asyncio.run(main())
