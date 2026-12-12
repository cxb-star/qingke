// 设置与诊断：按「连接 / 外观 / 演示」三组排列，行式布局，标签在左、控件在右。
import { useState } from "react";
import { Sheet } from "../../components/ui/Sheet";
import { Segmented } from "../../components/ui/Segmented";
import { useSettings, type MockScenario } from "./settingsStore";
import { toast } from "../../components/ui/Toast";
import { ensureLiveToken, writeDevSecret, readDevSecret } from "../../api/hmac";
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

  const healthColor = health === "ok" ? "var(--live)" : health === "slow" ? "var(--hold)" : "var(--stop)";
  const healthLabel = health === "ok" ? "正常" : health === "slow" ? "响应缓慢" : "离线";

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
      <Row label="后端健康">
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
            onClick={() => setTokenValid(!tokenValid)}
            className="h-6 rounded-[4px] border border-[var(--seam)] px-2 text-[11px] text-[var(--ink-2)] hover:text-[var(--ink)]"
          >
            {tokenValid ? "模拟失效" : "重新登录"}
          </button>
        </span>
      </Row>
      <div className="mb-4 flex gap-2">
        <input
          value={secretDraft}
          onChange={(e) => setSecretDraft(e.target.value)}
          placeholder="粘贴后端 AUTH_SECRET（live 用）"
          className="h-8 flex-1 rounded-[6px] border border-[var(--seam)] bg-[var(--raised)] px-2.5 text-[11.5px] text-[var(--ink)] outline-none placeholder:text-[var(--ink-3)] focus:border-[var(--seam-strong)]"
        />
        <button
          type="button"
          className="h-8 shrink-0 rounded-[6px] bg-[var(--accent)] px-3 text-[11.5px] font-medium text-[var(--accent-ink)] disabled:opacity-40"
          disabled={!secretDraft.trim()}
          onClick={async () => {
            if (!secretDraft.trim()) return;
            writeDevSecret(secretDraft.trim());
            const ok = await ensureLiveToken(secretDraft.trim());
            setSecretSaved(!!ok);
            toast(ok ? "已签发 live 凭证" : "签发失败", ok ? "success" : "error");
          }}
        >
          {secretSaved ? "已签发" : "签发"}
        </button>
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
      <div className="flex flex-wrap gap-1 py-1">
        {SCENARIOS.map((sc) => (
          <button
            key={sc.value}
            type="button"
            onClick={() => setScenario(sc.value)}
            className={`h-6 rounded-[4px] border px-2 text-[11px] transition-colors
              ${scenario === sc.value
                ? "border-[var(--accent)]/60 bg-[var(--accent)]/12 text-[var(--accent)]"
                : "border-[var(--seam)] text-[var(--ink-3)] hover:text-[var(--ink-2)]"}`}
          >
            {sc.label}
          </button>
        ))}
      </div>
    </Sheet>
  );
}
