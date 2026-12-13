// 设置与诊断：按「连接 / 外观 / 演示」三组排列，行式布局，标签在左、控件在右。
// 权限契约：
// - 后端健康：Live 模式轮询真实 /mcp/health；Mock 模式显示"纯前端（Mock）"，不报离线。
// - 签发：真实调后端 /dev/refresh-token（校验 secret），失败给 toast；Mock 模式下禁用。
// - 模拟失效：真实删除本地 token（后续请求 401 → 自动重签发）；重新登录：用已存 secret 重签。
// - 剧本：仅 Mock 模式生效（影响下一条对话消息），Live 模式整组置灰。
import { useState } from "react";
import { Sheet } from "../../components/ui/Sheet";
import { Segmented } from "../../components/ui/Segmented";
import { useSettings, type MockScenario } from "./settingsStore";
import { toast } from "../../components/ui/Toast";
import { writeDevSecret, readDevSecret, normalizeSecret } from "../../api/hmac";
import { TOKEN_STORAGE_KEY, channelPrefix } from "../../api/adapters";
import type { HealthState } from "../../components/ui/HealthPill";
import { IconCheck, IconClose } from "../../components/icons";

export interface SettingsSheetProps {
  open: boolean;
  onClose: () => void;
  health: HealthState;
}

const SCENARIOS: { value: MockScenario; label: string }[] = [
  { value: "normal", label: "正常" },
  { value: "low_conf", label: "低置信" },
  { value: "need_human", label: "转人工" },
  { value: "auth_fail", label: "401" },
  { value: "rate_limit", label: "429" },
  { value: "slow", label: "慢网" },
  { value: "cut_off", label: "断流" },
];

function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-4 border-b border-[var(--seam)] py-3 last:border-b-0">
      <div className="min-w-0 flex-1">
        <div className="text-[12.5px] text-[var(--ink)]">{label}</div>
        {hint && <div className="mt-0.5 text-[10.5px] text-[var(--ink-3)]">{hint}</div>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

export function SettingsSheet({ open, onClose, health }: SettingsSheetProps) {
  const theme = useSettings((s) => s.theme);
  const channel = useSettings((s) => s.channel);
  const scenario = useSettings((s) => s.scenario);
  const reducedMotion = useSettings((s) => s.reducedMotion);
  const tokenValid = useSettings((s) => s.tokenValid);
  const backendMode = useSettings((s) => s.backendMode);
  const { setTheme, setChannel, setScenario, setReducedMotion, setTokenValid, setBackendMode } = useSettings.getState();

  const [secretDraft, setSecretDraft] = useState("");
  const [secretSaved, setSecretSaved] = useState(!!readDevSecret());
  const [issuing, setIssuing] = useState(false);

  const live = backendMode === "live";
  // 健康语义只在 Live 下有意义；Mock 模式不做真实探活。
  const healthColor = !live ? "var(--ink-3)" : health === "ok" ? "var(--live)" : health === "slow" ? "var(--hold)" : "var(--stop)";
  const healthLabel = !live ? "纯前端（Mock）" : health === "ok" ? "正常" : health === "slow" ? "响应缓慢" : "离线";

  /** 真实调后端 /dev/refresh-token：校验 secret 后签发 HMAC token 并持久化。
   *  返回 null 表示成功，否则返回可读的失败原因（404 开关未开 / 403 密钥不符 / 网络不通）。 */
  const issueToken = async (secret: string): Promise<string | null> => {
    setIssuing(true);
    try {
      // /dev/* 在根路径下，不受通道前缀影响（Vite proxy 转发 /dev/*）。
      const res = await fetch("/dev/refresh-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ secret: normalizeSecret(secret), tenant_id: "dev" }),
      });
      if (res.status === 404) return "后端没开 /dev/refresh-token：启动时需 ALLOW_DEV_TOKEN=true";
      if (res.status === 403) return "密钥与后端 AUTH_SECRET 不一致（已忽略 AUTH_SECRET= 前缀，请核对值）";
      if (res.status === 503) return "后端未配置 AUTH_SECRET，无法签发";
      if (!res.ok) return `签发失败：HTTP ${res.status}`;
      const data = (await res.json()) as { token?: string };
      if (!data.token) return "后端未返回 token";
      localStorage.setItem(TOKEN_STORAGE_KEY, data.token);
      return null;
    } catch {
      return "连不上后端：检查后端是否在跑，以及 Vite 代理端口（BACKEND_PORT）是否一致";
    } finally {
      setIssuing(false);
    }
  };

  /** 签发：存 secret → 调后端签发 → 更新 tokenValid / secretSaved。 */
  const onIssue = async () => {
    const s = normalizeSecret(secretDraft);
    if (!s) return;
    writeDevSecret(s);
    setSecretSaved(true);
    const err = await issueToken(s);
    setTokenValid(!err);
    toast(err ?? "已签发 live 凭证（/dev/refresh-token）", err ? "error" : "success");
  };

  /** 模拟失效：真实删除本地 token，后续 401 走 refresher 自动重签。 */
  const onInvalidate = () => {
    try { localStorage.removeItem(TOKEN_STORAGE_KEY); } catch { /* 隐私模式 */ }
    setTokenValid(false);
    toast("本地凭证已作废，下次请求将自动重新登录", "warn");
  };

  /** 重新登录：用已存 secret 调后端重签；没有 secret 则提示先粘贴。 */
  const onRelogin = async () => {
    const s = normalizeSecret(readDevSecret() ?? "");
    if (!s) {
      toast("未存 AUTH_SECRET，先粘贴再签发", "error");
      return;
    }
    const err = await issueToken(s);
    setTokenValid(!err);
    toast(err ?? "已重新登录", err ? "error" : "success");
  };

  return (
    <Sheet open={open} onClose={onClose} title="设置与诊断">
      <div className="eyebrow mb-1">连接</div>
      <Row label="请求通道" hint={channel === "mcp" ? "走 /mcp/* 别名层" : "直连 /chat 与 /tickets"}>
        <Segmented
          options={[{ value: "direct", label: "Direct" }, { value: "mcp", label: "MCP" }]}
          value={channel}
          onChange={(v) => setChannel(v as "direct" | "mcp")}
        />
      </Row>
      <Row label="后端模式" hint={backendMode === "mock" ? "纯前端演示，不发请求" : "打真实后端"}>
        <Segmented
          options={[{ value: "mock", label: "Mock" }, { value: "live", label: "Live" }]}
          value={backendMode}
          onChange={(v) => setBackendMode(v as "mock" | "live")}
        />
      </Row>
      <Row label="后端健康" hint={live ? "轮询 /mcp/health" : "Mock 模式不打网络"}>
        <span className="inline-flex items-center gap-1.5 text-[11.5px]" style={{ color: healthColor }}>
          <span className="block h-1.5 w-1.5 rounded-[1px]" style={{ background: healthColor }} aria-hidden />
          {healthLabel}
        </span>
      </Row>
      <Row label="鉴权凭证" hint={tokenValid ? "HMAC 有效" : "已失效，需要重新登录"}>
        <span className="flex items-center gap-2">
          <span style={{ color: tokenValid ? "var(--live)" : "var(--stop)" }}>
            {tokenValid ? <IconCheck size={13} /> : <IconClose size={13} />}
          </span>
          <button
            type="button"
            onClick={() => (tokenValid ? onInvalidate() : void onRelogin())}
            className="h-6 rounded-[4px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] hover:text-[var(--ink)]"
          >
            {tokenValid ? "模拟失效" : "重新登录"}
          </button>
        </span>
      </Row>
      <div className="mb-4 flex gap-2">
        {/* 签发 = 真实调 /dev/refresh-token；Mock 模式没有网络，禁用并给"切 Live"快捷入口 */}
        <input
          value={secretDraft}
          onChange={(e) => setSecretDraft(e.target.value)}
          placeholder="粘贴后端 AUTH_SECRET（live 用）"
          className="h-8 flex-1 rounded-[6px] border border-[var(--seam)] bg-[var(--raised)] px-2.5 text-[11.5px] text-[var(--ink)] outline-none placeholder:text-[var(--ink-3)] focus:border-[var(--seam-strong)]"
        />
        <button
          type="button"
          className="h-8 shrink-0 rounded-[6px] bg-[var(--accent)] px-3 text-[11.5px] font-medium text-[var(--accent-ink)] disabled:opacity-40"
          disabled={!secretDraft.trim() || issuing || !live}
          title={!live ? "Mock 模式不发请求，请先切到 Live" : undefined}
          onClick={() => void onIssue()}
        >
          {issuing ? "签发中…" : secretSaved ? "重新签发" : "签发"}
        </button>
        {!live && (
          <button
            type="button"
            onClick={() => setBackendMode("live")}
            className="h-8 shrink-0 rounded-[6px] border border-[var(--seam)] px-2.5 text-[11px] text-[var(--ink-2)] hover:text-[var(--ink)]"
          >
            切 Live
          </button>
        )}
      </div>

      <div className="eyebrow mb-1 mt-5">外观</div>
      <Row label="主题">
        <Segmented
          options={[{ value: "dark", label: "暗色" }, { value: "light", label: "亮色" }]}
          value={theme}
          onChange={(v) => setTheme(v as "dark" | "light")}
        />
      </Row>
      <Row label="减少动态效果" hint="关闭位移与弹簧，只保留淡入淡出">
        <button
          type="button"
          role="switch"
          aria-checked={reducedMotion}
          onClick={() => setReducedMotion(!reducedMotion)}
          className="relative h-5 w-9 rounded-full transition-colors"
          style={{ background: reducedMotion ? "var(--accent)" : "var(--seam-strong)" }}
        >
          <span
            className="absolute top-0.5 h-4 w-4 rounded-full bg-[var(--panel)] transition-transform"
            style={{ left: 2, transform: `translateX(${reducedMotion ? 16 : 0}px)` }}
          />
        </button>
      </Row>

      <div className="eyebrow mb-1 mt-5">演示</div>
      {/* 剧本只影响 Mock 模式下一条消息；Live 模式整组置灰避免误导 */}
      <div className={`flex flex-wrap gap-1 py-1 ${live ? "pointer-events-none opacity-40" : ""}`}>
        {SCENARIOS.map((sc) => (
          <button
            key={sc.value}
            type="button"
            disabled={live}
            onClick={() => setScenario(sc.value)}
            className={`h-6 rounded-[4px] border px-2 text-[11px] transition-colors
              ${scenario === sc.value
                ? "border-[var(--accent)]/60 bg-[var(--accent)]/12 text-[var(--accent)]"
                : "border-[var(--seam)] text-[var(--ink-3)] hover:text-[var(--ink-2)]"}`}
          >
            {sc.label}
          </button>
        ))}
        {live && <span className="text-[10.5px] text-[var(--ink-3)]">剧本仅 Mock 模式生效</span>}
      </div>
    </Sheet>
  );
}
