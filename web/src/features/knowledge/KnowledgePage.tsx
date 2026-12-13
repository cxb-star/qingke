// 知识库控制台：左侧「入库 + 文档账本」，右侧「混合检索」。
// 入库是拖放区 + 目标选择；文档账本是带列头的表格（等宽 id、版本、状态）；检索结果按层标注来源。
// 破坏性操作（下架）与常用操作之间留出空前，且需要二次点击确认。
import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { GlobalShell } from "../../components/GlobalShell";
import { toast } from "../../components/ui/Toast";
import { kbClient } from "../chat/client";
import { useSettings } from "../settings/settingsStore";
import { isReducedMotion, durations, easing } from "../../motion/tokens";
import type { KbDoc, KbSearchHit, KbStoreTarget } from "../../api/types";
import { IconUpload, IconSearch, IconRefresh, IconFile, IconTrash, IconCheck, IconClose } from "../../components/icons";

const ACCEPT = ".txt,.md,.csv,.tsv,.json,.html,.htm,.xlsx,.pdf";
const TIER_LABELS: Record<string, string> = {
  semantic: "语义",
  intuition: "直觉",
  llm_opt: "提示词",
};

export function KnowledgePage() {
  const backendMode = useSettings((s) => s.backendMode);
  const live = backendMode === "live";
  const reduced = isReducedMotion();

  const [files, setFiles] = useState<File[]>([]);
  const [storeTarget, setStoreTarget] = useState<KbStoreTarget>("local");
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<{ accepted: string[]; rejected: { file: string; reason: string }[] } | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [docs, setDocs] = useState<KbDoc[]>([]);
  const [listTarget, setListTarget] = useState("");
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [showArchived, setShowArchived] = useState(false);

  const [query, setQuery] = useState("");
  const [useLlmOpt, setUseLlmOpt] = useState(true);
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<KbSearchHit[]>([]);
  const [tiersUsed, setTiersUsed] = useState<string[]>([]);
  const [llmApplied, setLlmApplied] = useState(false);
  const [optimizedQuery, setOptimizedQuery] = useState<string | null>(null);
  const [searchDone, setSearchDone] = useState(false);

  const refresh = useCallback(async () => {
    if (!live) return;
    setLoadingDocs(true);
    try {
      const r = await kbClient.list();
      setDocs(r.docs);
      setListTarget(r.store_target);
    } catch (e) {
      toast(`加载文档失败：${e instanceof Error ? e.message : String(e)}`, "error");
    } finally {
      setLoadingDocs(false);
    }
  }, [live]);

  useEffect(() => { if (live) void refresh(); }, [refresh, live]);

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    setFiles(Array.from(list));
    setUploadResult(null);
  };

  const doUpload = async () => {
    if (!files.length) return;
    setUploading(true);
    try {
      const r = await kbClient.upload(files, storeTarget);
      setUploadResult({
        accepted: r.accepted.map((a) => `${a.file} · ${a.chunks} 块`),
        rejected: r.rejected,
      });
      toast(`入库完成：${r.accepted.length} 成功 / ${r.rejected.length} 失败`, r.rejected.length ? "warn" : "success");
      setFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = "";
      await refresh();
    } catch (e) {
      toast(`入库失败：${e instanceof Error ? e.message : String(e)}`, "error");
    } finally {
      setUploading(false);
    }
  };

  const toggleDoc = (id: string) => {
    setConfirmArchive(false);
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const doArchive = async () => {
    const ids = Array.from(selected);
    if (!ids.length) return;
    if (!confirmArchive) { setConfirmArchive(true); return; }
    try {
      const r = await kbClient.remove(ids);
      toast(`已下架 ${r.archived} 篇`, "success");
      setSelected(new Set());
      setConfirmArchive(false);
      await refresh();
    } catch (e) {
      toast(`下架失败：${e instanceof Error ? e.message : String(e)}`, "error");
    }
  };

  const doSearch = async () => {
    if (!query.trim() || !live) return;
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

  const activeCount = docs.filter((d) => !d.archived).length;
  const archivedCount = docs.length - activeCount;

  // 列表过滤：默认只看在库；打开"显示已下架"后全部展示
  const visibleDocs = showArchived ? docs : docs.filter((d) => !d.archived);
  const allVisibleSelected = visibleDocs.length > 0 && visibleDocs.every((d) => selected.has(d.doc_id));
  const toggleAll = () => {
    setSelected(allVisibleSelected ? new Set() : new Set(visibleDocs.map((d) => d.doc_id)));
  };

  // 文档账本行内的状态标签：在库 / 已下架
  const docBadge = (archived: boolean) => (
    <span
      className="mono rounded-[3px] border px-1 py-px text-[9.5px]"
      style={archived
        ? { color: "var(--ink-3)", borderColor: "var(--seam)" }
        : { color: "var(--live)", borderColor: "color-mix(in srgb, var(--live) 40%, transparent)" }}
    >
      {archived ? "已下架" : "在库"}
    </span>
  );

  return (
    <GlobalShell
      title="知识库"
      activeTab="kb"
      onTab={(t) => { location.hash = `#${t}`; }}
      footerNote={`${activeCount} 篇在库 · ${archivedCount} 篇已下架 · ${listTarget || "—"}`}
      headerAction={
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={!live || loadingDocs}
          className="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] transition-colors hover:border-[var(--seam-strong)] hover:text-[var(--ink)] disabled:opacity-50"
        >
          <IconRefresh size={12} /> 刷新
        </button>
      }
    >
      <div className="h-full overflow-y-auto">
        <div className="mx-auto w-full max-w-[1180px] px-4 pb-[88px] pt-4 md:px-6 md:pb-6">
          {!live && (
            <div className="mb-4 flex flex-wrap items-center gap-3 rounded-[8px] border border-[var(--seam)] bg-[var(--raised)] px-3 py-2.5">
              <span className="block h-1.5 w-1.5 rounded-[1px]" style={{ background: "var(--hold)" }} aria-hidden />
              <span className="text-[12px] text-[var(--ink-2)]">控制台需要连接真实后端，当前是演示模式。</span>
              <button
                type="button"
                onClick={() => useSettings.getState().setBackendMode("live")}
                className="ml-auto h-6 rounded-[4px] border border-[var(--seam-strong)] px-2 text-[11px] text-[var(--ink)] hover:bg-[var(--panel)]"
              >
                切换到 Live
              </button>
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
            {/* ── 左列：入库 + 文档账本 ── */}
            <div className="space-y-4">
              <section className="rounded-[10px] border border-[var(--seam)] bg-[var(--panel)]">
                <header className="flex items-center gap-2 border-b border-[var(--seam)] px-4 py-2.5">
                  <span className="eyebrow">入库</span>
                  <span className="ml-auto flex items-center gap-1">
                    {(["local", "s3"] as KbStoreTarget[]).map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => setStoreTarget(t)}
                        className={`h-6 rounded-[4px] px-2 text-[11px] transition-colors
                          ${storeTarget === t ? "bg-[var(--raised)] text-[var(--ink)]" : "text-[var(--ink-3)] hover:text-[var(--ink-2)]"}`}
                      >
                        {t === "local" ? "本地" : "云端"}
                      </button>
                    ))}
                  </span>
                </header>

                <div className="p-4">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                    onDragLeave={() => setDragging(false)}
                    onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
                    disabled={!live}
                    className={`flex w-full flex-col items-center justify-center gap-2 rounded-[8px] border border-dashed px-4 py-7
                      transition-colors disabled:cursor-not-allowed disabled:opacity-60
                      ${dragging ? "border-[var(--accent)] bg-[var(--raised)]" : "border-[var(--seam-strong)] hover:border-[var(--ink-3)]"}`}
                  >
                    <IconUpload size={18} className="text-[var(--ink-3)]" />
                    <span className="text-[12.5px] text-[var(--ink-2)]">拖入文件，或点击选择（可多选）</span>
                    <span className="mono text-[10.5px] text-[var(--ink-3)]">txt md csv json html xlsx pdf</span>
                  </button>
                  <input ref={fileInputRef} type="file" accept={ACCEPT} multiple className="hidden" onChange={(e) => addFiles(e.target.files)} />

                  {files.length > 0 && (
                    <div className="mt-3 border-t border-[var(--seam)] pt-2.5">
                      <ul className="max-h-28 space-y-1 overflow-y-auto">
                        {files.map((f, i) => (
                          <li key={i} className="flex items-center gap-2 text-[11.5px] text-[var(--ink-2)]">
                            <IconFile size={12} className="shrink-0 text-[var(--ink-3)]" />
                            <span className="truncate">{f.name}</span>
                            <span className="mono ml-auto shrink-0 text-[10px] text-[var(--ink-3)]">{(f.size / 1024).toFixed(0)} KB</span>
                          </li>
                        ))}
                      </ul>
                      <button
                        type="button"
                        disabled={uploading || !live}
                        onClick={() => void doUpload()}
                        className="mt-2.5 flex h-8 w-full items-center justify-center gap-1.5 rounded-[6px] bg-[var(--accent)] text-[12px] font-medium text-[var(--accent-ink)] transition-[filter] hover:brightness-110 disabled:opacity-50"
                      >
                        <IconUpload size={13} />
                        {uploading ? "入库中…" : `上传并入库（${files.length}）`}
                      </button>
                    </div>
                  )}

                  {uploadResult && (
                    <div className="mt-3 space-y-1 border-t border-[var(--seam)] pt-2.5">
                      {uploadResult.accepted.map((a, i) => (
                        <p key={i} className="flex items-center gap-1.5 text-[11.5px]" style={{ color: "var(--live)" }}>
                          <IconCheck size={11} /> {a}
                        </p>
                      ))}
                      {uploadResult.rejected.map((r, i) => (
                        <p key={i} className="flex items-center gap-1.5 text-[11.5px]" style={{ color: "var(--stop)" }}>
                          <IconClose size={11} /> {r.file}：{r.reason}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              </section>

              {/* 文档账本 */}
              <section className="rounded-[10px] border border-[var(--seam)] bg-[var(--panel)]">
                <header className="flex items-center gap-2 border-b border-[var(--seam)] px-4 py-2.5">
                  <span className="eyebrow">文档账本</span>
                  <span className="mono ml-1 text-[10.5px] text-[var(--ink-3)]">{docs.length}</span>
                  <label className="ml-auto flex items-center gap-1.5 text-[10.5px] text-[var(--ink-3)]">
                    <input
                      type="checkbox"
                      checked={showArchived}
                      onChange={(e) => setShowArchived(e.target.checked)}
                      className="h-3 w-3 accent-[var(--accent)]"
                    />
                    显示已下架
                  </label>
                  <span className="text-[10.5px] text-[var(--ink-3)]">存储 {listTarget || "—"}</span>
                </header>

                {loadingDocs ? (
                  <div className="space-y-px p-4">
                    {[0, 1, 2].map((i) => (
                      <motion.div key={i} className="h-9 border-b border-[var(--seam)]"
                        animate={{ opacity: [0.3, 0.6, 0.3] }} transition={{ duration: 1.3, repeat: Infinity, delay: i * 0.1 }} />
                    ))}
                  </div>
                ) : docs.length === 0 ? (
                  <div className="px-4 py-10 text-center">
                    <p className="text-[12.5px] text-[var(--ink-2)]">还没有文档</p>
                    <p className="mt-1 text-[11px] text-[var(--ink-3)]">上传一份政策文件，它就会出现在检索里。</p>
                  </div>
                ) : (
                  <>
                    <div className="grid grid-cols-[16px_1fr_70px_58px] items-center gap-2 border-b border-[var(--seam)] px-4 py-1.5">
                      <input
                        type="checkbox"
                        checked={allVisibleSelected}
                        onChange={toggleAll}
                        className="h-3 w-3 accent-[var(--accent)]"
                        aria-label="全选当前列表"
                        title="全选 / 取消当前列表"
                      />
                      <span className="eyebrow">文档 ID</span>
                      <span className="eyebrow text-right">版本</span>
                      <span className="eyebrow text-right">字数</span>
                    </div>
                    <ul className="max-h-72 overflow-y-auto">
                      {visibleDocs.map((d) => (
                        <li key={d.doc_id}>
                          <label
                            className={`grid cursor-pointer grid-cols-[16px_1fr_70px_58px] items-center gap-2 border-b border-[var(--seam)] px-4 py-2 transition-colors hover:bg-[var(--raised)]
                              ${selected.has(d.doc_id) ? "bg-[var(--raised)]" : ""}`}
                          >
                            <input
                              type="checkbox"
                              checked={selected.has(d.doc_id)}
                              onChange={() => toggleDoc(d.doc_id)}
                              className="h-3 w-3 accent-[var(--accent)]"
                            />
                            <span className="min-w-0">
                              <span className="flex items-center gap-1.5">
                                <span className="mono truncate text-[11.5px] text-[var(--ink)]">{d.doc_id}</span>
                                {docBadge(d.archived)}
                              </span>
                            </span>
                            <span className="mono text-right text-[10.5px] text-[var(--ink-3)]">v{d.content_version}</span>
                            <span className="mono text-right text-[10.5px] text-[var(--ink-3)]">{d.length ?? d.chars ?? 0}</span>
                          </label>
                        </li>
                      ))}
                    </ul>
                    {/* 破坏性操作：与表格隔开，二次确认 */}
                    <div className="mt-0 flex items-center gap-2 px-4 py-3">
                      <button
                        type="button"
                        disabled={selected.size === 0}
                        onClick={() => void doArchive()}
                        className={`inline-flex h-7 items-center gap-1 rounded-[5px] border px-2 text-[11px] transition-colors disabled:opacity-40
                          ${confirmArchive
                            ? "border-transparent bg-[var(--stop)] text-[var(--ground)]"
                            : "border-[var(--stop)]/50 text-[var(--stop)] hover:bg-[var(--stop)]/10"}`}
                      >
                        <IconTrash size={11} />
                        {confirmArchive ? `确认下架 ${selected.size} 篇` : `下架选中（${selected.size}）`}
                      </button>
                      {confirmArchive && (
                        <button type="button" onClick={() => setConfirmArchive(false)} className="text-[11px] text-[var(--ink-3)] hover:text-[var(--ink-2)]">
                          取消
                        </button>
                      )}
                    </div>
                  </>
                )}
              </section>
            </div>

            {/* ── 右列：混合检索 ── */}
            <section className="rounded-[10px] border border-[var(--seam)] bg-[var(--panel)] lg:self-start">
              <header className="flex items-center gap-2 border-b border-[var(--seam)] px-4 py-2.5">
                <span className="eyebrow">混合检索</span>
                <label className="ml-auto flex items-center gap-1.5 text-[10.5px] text-[var(--ink-3)]">
                  <input
                    type="checkbox"
                    checked={useLlmOpt}
                    onChange={(e) => setUseLlmOpt(e.target.checked)}
                    className="h-3 w-3 accent-[var(--accent)]"
                  />
                  提示词改写
                </label>
              </header>

              <div className="p-4">
                <div className="flex gap-2">
                  <div className="relative flex-1">
                    <IconSearch size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
                    <input
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") void doSearch(); }}
                      placeholder="试一句客户常问的话"
                      className="h-8 w-full rounded-[6px] border border-[var(--seam)] bg-[var(--raised)] pl-8 pr-2.5 text-[12.5px] text-[var(--ink)] outline-none transition-colors placeholder:text-[var(--ink-3)] focus:border-[var(--seam-strong)]"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={searching || !query.trim() || !live}
                    onClick={() => void doSearch()}
                    className="h-8 shrink-0 rounded-[6px] bg-[var(--accent)] px-3 text-[12px] font-medium text-[var(--accent-ink)] transition-[filter] hover:brightness-110 disabled:opacity-40"
                  >
                    {searching ? "检索中" : "检索"}
                  </button>
                </div>

                {searchDone && (
                  <div className="mt-3">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-[var(--seam)] pb-2 text-[10.5px] text-[var(--ink-3)]">
                      <span className="eyebrow">命中 {hits.length}</span>
                      {tiersUsed.map((t) => (
                        <span key={t} className="mono rounded-[3px] bg-[var(--raised)] px-1.5 py-0.5 text-[var(--ink-2)]">
                          {TIER_LABELS[t] ?? t}
                        </span>
                      ))}
                      {llmApplied && optimizedQuery && (
                        <span className="truncate">改写为「{optimizedQuery}」</span>
                      )}
                    </div>

                    {hits.length === 0 ? (
                      <p className="py-6 text-center text-[12px] text-[var(--ink-3)]">没有命中，换个说法或关掉提示词改写试试。</p>
                    ) : (
                      <ul className="mt-1">
                        {hits.map((h, i) => {
                          const scoreColor = h.score >= 0.7 ? "var(--live)" : h.score >= 0.4 ? "var(--hold)" : "var(--stop)";
                          return (
                            <motion.li
                              key={h.doc_id + i}
                              initial={reduced ? { opacity: 0 } : { opacity: 0, y: 4 }}
                              animate={{ opacity: 1, y: 0 }}
                              transition={{ delay: 0.04 * i, duration: durations.micro / 1000, ease: easing }}
                              className="border-b border-[var(--seam)] py-2.5 last:border-b-0"
                            >
                              <div className="mb-1 flex items-center gap-2">
                                <span
                                  className="mono text-[11px] font-medium"
                                  style={{ color: scoreColor }}
                                >
                                  {Math.round(h.score * 100)}
                                </span>
                                <span className="mono min-w-0 flex-1 truncate text-[10.5px] text-[var(--ink-3)]">{h.doc_id}</span>
                                {h.via.map((v) => (
                                  <span key={v} className="mono shrink-0 rounded-[3px] border border-[var(--seam)] px-1 text-[9.5px] text-[var(--ink-3)]">
                                    {TIER_LABELS[v] ?? v}
                                  </span>
                                ))}
                              </div>
                              <p className="line-clamp-3 text-[12px] leading-[1.65] text-[var(--ink-2)]">
                                {h.text.slice(0, 220)}{h.text.length > 220 ? "…" : ""}
                              </p>
                            </motion.li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                )}

                {!searchDone && (
                  <p className="mt-3 border-t border-[var(--seam)] pt-3 text-[11px] leading-relaxed text-[var(--ink-3)]">
                    语义向量、直觉层与提示词改写三路并行，命中结果按相关度排序。
                  </p>
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </GlobalShell>
  );
}
