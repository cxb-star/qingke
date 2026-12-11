// 职责：知识库控制面板。三大区块——上传区（多格式 + 本地/云端目标选择）、
// 文档列表（下架/删除）、混合检索（语义 ∥ 直觉小模型 ∥ LLM 提示词优化）结果展示。
// live 模式走真实 /kb/* 端点；mock 模式无后端时提示切换到 live（面板强依赖真实数据）。
import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { GlobalShell } from "../../components/GlobalShell";
import { toast } from "../../components/ui/Toast";
import { kbClient } from "../chat/client";
import { useSettings } from "../settings/settingsStore";
import { isReducedMotion } from "../../motion/tokens";
import type { KbDoc, KbSearchHit, KbStoreTarget } from "../../api/types";

const ACCEPT = ".txt,.md,.csv,.tsv,.json,.html,.htm,.xlsx,.pdf";

const TIER_LABELS: Record<string, string> = {
  semantic: "语义向量",
  intuition: "直觉小模型",
  llm_opt: "提示词优化",
};

export function KnowledgePage() {
  const backendMode = useSettings((s) => s.backendMode);

  // 上传
  const [files, setFiles] = useState<File[]>([]);
  const [storeTarget, setStoreTarget] = useState<KbStoreTarget>("local");
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<{ accepted: string[]; rejected: { file: string; reason: string }[] } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // 列表
  const [docs, setDocs] = useState<KbDoc[]>([]);
  const [listTarget, setListTarget] = useState("");
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  // 检索
  const [query, setQuery] = useState("");
  const [useLlmOpt, setUseLlmOpt] = useState(true);
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<KbSearchHit[]>([]);
  const [tiersUsed, setTiersUsed] = useState<string[]>([]);
  const [llmApplied, setLlmApplied] = useState(false);
  const [optimizedQuery, setOptimizedQuery] = useState<string | null>(null);
  const [searchDone, setSearchDone] = useState(false);

  const refresh = useCallback(async () => {
    setLoadingDocs(true);
    try {
      const r = await kbClient.list();
      setDocs(r.docs);
      setListTarget(r.store_target);
    } catch (e) {
      toast(`加载知识库列表失败：${e instanceof Error ? e.message : String(e)}`, "error");
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  // 控制面板依赖真实后端数据，mock 模式下不自动拉取，避免无意义的失败提示
  useEffect(() => {
    if (backendMode === "live") void refresh();
  }, [refresh, backendMode]);

  const onFiles = (list: FileList | null) => {
    if (!list) return;
    setFiles(Array.from(list));
    setUploadResult(null);
  };

  const doUpload = async () => {
    if (files.length === 0) return;
    setUploading(true);
    try {
      const r = await kbClient.upload(files, storeTarget);
      setUploadResult({
        accepted: r.accepted.map((a) => `${a.file} → ${a.doc_id}（${a.chunks} 块）`),
        rejected: r.rejected,
      });
      toast(`上传完成：${r.accepted.length} 成功 / ${r.rejected.length} 失败`, r.rejected.length ? "warn" : "success");
      setFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = "";
      await refresh();
    } catch (e) {
      toast(`上传失败：${e instanceof Error ? e.message : String(e)}`, "error");
    } finally {
      setUploading(false);
    }
  };

  const toggleDoc = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const doDelete = async () => {
    const ids = Array.from(selected);
    if (ids.length === 0) return;
    try {
      const r = await kbClient.remove(ids);
      toast(`已下架 ${r.archived} 篇文档`, "success");
      setSelected(new Set());
      await refresh();
    } catch (e) {
      toast(`下架失败：${e instanceof Error ? e.message : String(e)}`, "error");
    }
  };

  const doSearch = async () => {
    if (!query.trim()) return;
    setSearching(true);
    setSearchDone(false);
    try {
      const r = await kbClient.search(query, useLlmOpt, 4);
      setHits(r.hits);
      setTiersUsed(r.tiers_used);
      setLlmApplied(r.llm_opt_applied);
      setOptimizedQuery(r.optimized_query ?? null);
      setSearchDone(true);
    } catch (e) {
      toast(`检索失败：${e instanceof Error ? e.message : String(e)}`, "error");
    } finally {
      setSearching(false);
    }
  };

  const reduced = isReducedMotion();

  return (
    <GlobalShell
      title="倾客 · 知识库管理"
      activeTab="kb"
      onTab={(t) => { location.hash = "#" + t; }}
    >
      <div className="h-full overflow-y-auto bg-[var(--bg)]">
        <div className="mx-auto max-w-3xl space-y-5 p-4 pb-24 md:pb-6">
          {backendMode !== "live" && (
            <div className="flex items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-[var(--text)]">
              <span>控制面板需要真实后端。当前是 mock 演示模式。</span>
              <button
                type="button"
                onClick={() => useSettings.getState().setBackendMode("live")}
                className="shrink-0 rounded-md bg-[var(--c-primary)] px-2.5 py-1 font-semibold text-white"
              >
                切换到 live
              </button>
            </div>
          )}

          {/* 上传区 */}
          <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
            <h2 className="mb-3 text-sm font-semibold text-[var(--text)]">上传文档</h2>
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              {(["local", "s3"] as KbStoreTarget[]).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setStoreTarget(t)}
                  className={`rounded-full px-3 py-1 font-medium ring-1 transition-colors
                    ${storeTarget === t
                      ? "bg-[var(--c-primary)] text-white ring-transparent"
                      : "text-[var(--text-2)] ring-[var(--border)] hover:bg-[var(--surface-2)]"}`}
                >
                  {t === "local" ? "本地存储" : "云端数据库"}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="w-full rounded-lg border border-dashed border-[var(--border)] bg-[var(--surface-2)] p-6 text-center text-xs text-[var(--text-2)] transition-colors hover:border-[var(--c-primary)]"
            >
              <div className="mb-1 text-lg">📄</div>
              点击选择文件（可多选）
              <div className="mt-1 text-[10px] opacity-70">支持 .txt .md .csv .json .html .xlsx .pdf</div>
            </button>
            <input ref={fileInputRef} type="file" accept={ACCEPT} multiple className="hidden" onChange={(e) => onFiles(e.target.files)} />
            {files.length > 0 && (
              <ul className="mt-2 max-h-24 space-y-1 overflow-y-auto text-xs text-[var(--text-2)]">
                {files.map((f, i) => (
                  <li key={i} className="truncate">· {f.name}（{(f.size / 1024).toFixed(1)} KB）</li>
                ))}
              </ul>
            )}
            <button
              type="button"
              disabled={files.length === 0 || uploading || backendMode !== "live"}
              onClick={() => void doUpload()}
              className="mt-3 w-full rounded-lg bg-[var(--c-primary)] py-2 text-xs font-semibold text-white
                transition-opacity disabled:opacity-40"
            >
              {uploading ? "入库中…" : `上传并入库（${files.length} 个文件）`}
            </button>
            {uploadResult && (
              <div className="mt-3 space-y-1 text-xs">
                {uploadResult.accepted.map((a, i) => (
                  <p key={i} className="text-emerald-600">✓ {a}</p>
                ))}
                {uploadResult.rejected.map((r, i) => (
                  <p key={i} className="text-rose-600">✗ {r.file}：{r.reason}</p>
                ))}
              </div>
            )}
          </section>

          {/* 文档列表 */}
          <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[var(--text)]">知识库文档</h2>
              <div className="flex items-center gap-2 text-[10px] text-[var(--text-2)]">
                <span>存储：{listTarget || "-"}</span>
                <button type="button" onClick={() => void refresh()} className="rounded px-1.5 py-0.5 ring-1 ring-[var(--border)] hover:bg-[var(--surface-2)]">
                  刷新
                </button>
              </div>
            </div>
            {loadingDocs ? (
              <p className="text-xs text-[var(--text-2)]">加载中…</p>
            ) : docs.length === 0 ? (
              <p className="text-xs text-[var(--text-2)]">暂无文档，先上传一篇。</p>
            ) : (
              <>
                <ul className="max-h-40 space-y-1 overflow-y-auto">
                  {docs.map((d) => (
                    <li key={d.doc_id}>
                      <label className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-xs hover:bg-[var(--surface-2)]">
                        <input
                          type="checkbox"
                          checked={selected.has(d.doc_id)}
                          onChange={() => toggleDoc(d.doc_id)}
                          className="accent-[var(--c-primary)]"
                        />
                        <span className="font-mono text-[10px] text-[var(--text-2)]">{d.doc_id}</span>
                        <span className="ml-auto text-[10px] text-[var(--text-2)]">
                          {d.archived ? "已下架 · " : ""}{(d.length ?? d.chars ?? 0)} 字 · v{d.content_version}
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
                <button
                  type="button"
                  disabled={selected.size === 0}
                  onClick={() => void doDelete()}
                  className="mt-2 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white transition-opacity disabled:opacity-40"
                >
                  下架选中（{selected.size}）
                </button>
              </>
            )}
          </section>

          {/* 混合检索 */}
          <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
            <h2 className="mb-3 text-sm font-semibold text-[var(--text)]">混合检索</h2>
            <div className="flex gap-2">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") void doSearch(); }}
                placeholder="输入问题，如：退款多久到账"
                className="flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-xs text-[var(--text)] outline-none focus:border-[var(--c-primary)]"
              />
              <button
                type="button"
                disabled={searching || !query.trim() || backendMode !== "live"}
                onClick={() => void doSearch()}
                className="rounded-lg bg-[var(--c-primary)] px-4 text-xs font-semibold text-white transition-opacity disabled:opacity-40"
              >
                {searching ? "检索中…" : "检索"}
              </button>
            </div>
            <label className="mt-2 flex items-center gap-2 text-xs text-[var(--text-2)]">
              <input type="checkbox" checked={useLlmOpt} onChange={(e) => setUseLlmOpt(e.target.checked)} className="accent-[var(--c-primary)]" />
              启用 LLM 提示词优化（改写检索词）
            </label>

            {searchDone && (
              <div className="mt-3 space-y-2">
                <p className="text-[10px] text-[var(--text-2)]">
                  使用层：{tiersUsed.length ? tiersUsed.map((t) => TIER_LABELS[t] ?? t).join(" + ") : "无命中"}
                  {llmApplied && optimizedQuery ? ` · 提示词已改写为「${optimizedQuery}」` : ""}
                </p>
                {hits.length === 0 && <p className="text-xs text-[var(--text-2)]">没有合适数据，试试换个问法或启用提示词优化。</p>}
                {hits.map((h, i) => (
                  <motion.div
                    key={h.doc_id + i}
                    initial={reduced ? false : { opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-3"
                  >
                    <div className="mb-1 flex items-center justify-between text-[10px]">
                      <span className="font-mono text-[var(--text-2)]">{h.doc_id}</span>
                      <span className="flex items-center gap-1">
                        <span className="text-[var(--c-primary)] font-semibold">{Math.round(h.score * 100)}%</span>
                        {h.via.map((v) => (
                          <span key={v} className="rounded bg-[var(--surface)] px-1.5 py-0.5 text-[var(--text-2)] ring-1 ring-[var(--border)]">
                            {TIER_LABELS[v] ?? v}
                          </span>
                        ))}
                      </span>
                    </div>
                    <p className="whitespace-pre-wrap text-xs text-[var(--text)]">{h.text.slice(0, 300)}{h.text.length > 300 ? "…" : ""}</p>
                  </motion.div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </GlobalShell>
  );
}
