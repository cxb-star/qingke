// 职责：设置/诊断 Sheet。通道切换 / 主题 / mock 剧本 / 减少动态效果 / token 状态 / MCP 健康详情。
// 内容项用 CSS transition（open 驱动 opacity/transform），按 50ms stagger 依次入场。
// 后端模式：mock / live 切换 + dev HMAC secret 粘贴（live 时签发合法凭证）。
import { Sheet } from "../../components/ui/Sheet";
import { Segmented } from "../../components/ui/Segmented";
import { Button } from "../../components/ui/Button";
import { useSettings, type MockScenario } from "./settingsStore";
import { toast } from "../../components/ui/Toast";
import { isReducedMotion } from "../../motion/tokens";
import { ensureLiveToken, writeDevSecret, readDevSecret } from "../../api/hmac";
import { useState } from "react";
import type { HealthState } from "../../components/ui/HealthPill";

export interface SettingsSheetProps {
  open: boolean;
  onClose: () => void;
  health: HealthState;
}

const SCENARIOS: { value: MockScenario; label: string }[] = [
  { value: "normal", label: "正常流" },
  { value: "low_conf", label: "低置信" },
  { value: "need_human", label: "转人工" },
  { value: "auth_fail", label: "401" },
  { value: "rate_limit", label: "429" },
  { value: "slow", label: "慢网" },
  { value: "cut_off", label: "断流" },
];

export function SettingsSheet({ open, onClose, health }: SettingsSheetProps) {
  const reduced = isReducedMotion();
  const theme = useSettings((s) => s.theme);
  const channel = useSettings((s) => s.channel);
  const scenario = useSettings((s) => s.scenario);
  const reducedMotionOverride = useSettings((s) => s.reducedMotion);
  const tokenValid = useSettings((s) => s.tokenValid);
  const { setTheme, setChannel, setScenario, setReducedMotion, setTokenValid, setBackendMode } = useSettings.getState();
  const backendMode = useSettings((s) => s.backendMode);
  const [secretDraft, setSecretDraft] = useState("");
  const [secretSaved, setSecretSaved] = useState(!!readDevSecret());

  const itemStyle = (i: number): React.CSSProperties =>
    reduced
      ? { opacity: open ? 1 : 0, transition: "opacity 120ms ease" }
      : {
          opacity: open ? 1 : 0,
          transform: open ? "none" : "translateY(8px)",
          transition: `opacity 220ms cubic-bezier(0.2,0.8,0.2,1) ${i * 50}ms, transform 220ms cubic-bezier(0.2,0.8,0.2,1) ${i * 50}ms`,
        };

  return (
    <Sheet open={open} onClose={onClose} title="设置与诊断">
      <div style={itemStyle(1)} className="mb-5">
        <label className="mb-2 block text-xs font-semibold text-[var(--text-2)]">请求通道</label>
        <Segmented
          options={[{ value: "direct", label: "Direct" }, { value: "mcp", label: "MCP" }]}
          value={channel}
          onChange={(v) => setChannel(v as "direct" | "mcp")}
        />
        <p className="mt-1.5 text-[11px] text-[var(--text-2)]">
          {channel === "mcp" ? "走 /mcp/* 别名层" : "走 /chat /tickets 直连"}
        </p>
      </div>

      <div style={itemStyle(2)} className="mb-5">
        <label className="mb-2 block text-xs font-semibold text-[var(--text-2)]">主题</label>
        <Segmented
          options={[{ value: "dark", label: "暗色" }, { value: "light", label: "亮色" }]}
          value={theme}
          onChange={(v) => setTheme(v as "dark" | "light")}
        />
      </div>

      <div style={itemStyle(3)} className="mb-5">
        <label className="mb-2 block text-xs font-semibold text-[var(--text-2)]">模拟剧本（无后端演示）</label>
        <div className="flex flex-wrap gap-1.5">
          {SCENARIOS.map((sc) => (
            <button
              key={sc.value}
              type="button"
              onClick={() => setScenario(sc.value)}
              className="rounded-lg px-2.5 py-1 text-xs font-medium transition-all"
              style={{
                background: scenario === sc.value ? "var(--c-primary)" : "var(--surface-2)",
                color: scenario === sc.value ? "#fff" : "var(--text-2)",
              }}
            >
              {sc.label}
            </button>
          ))}
        </div>
      </div>

      <div style={itemStyle(4)} className="mb-5 flex items-center justify-between">
        <div>
          <div className="text-sm font-medium">减少动态效果</div>
          <div className="text-[11px] text-[var(--text-2)]">关闭位移与弹簧，仅保留淡入淡出</div>
        </div>
        <Toggle on={reducedMotionOverride} onChange={setReducedMotion} />
      </div>

      <div style={itemStyle(5)} className="mb-5 flex items-center justify-between">
        <div>
          <div className="text-sm font-medium">鉴权凭证</div>
          <div className="text-[11px]" style={{ color: tokenValid ? "var(--c-success)" : "var(--c-danger)" }}>
            {tokenValid ? "HMAC 有效（dev 样例）" : "已失效，需重新登录"}
          </div>
        </div>
        <Button variant="ghost" onClick={() => setTokenValid(!tokenValid)}>
          {tokenValid ? "模拟失效" : "重新登录"}
        </Button>
      </div>

      {/* 后端模式：mock / live */}
      <div style={itemStyle(6)} className="mb-5">
        <label className="mb-2 block text-xs font-semibold text-[var(--text-2)]">后端模式</label>
        <Segmented
          options={[{ value: "mock", label: "Mock" }, { value: "live", label: "Live" }]}
          value={backendMode}
          onChange={(v) => setBackendMode(v as "mock" | "live")}
        />
        <p className="mt-1.5 text-[11px] text-[var(--text-2)]">
          {backendMode === "mock" ? "纯前端演示（不打后端）" : "打真实后端（vite proxy → 8000）"}
        </p>
      </div>

      {/* dev HMAC secret（live 模式需粘贴后端 AUTH_SECRET） */}
      <div style={itemStyle(7)} className="mb-5">
        <label className="mb-2 block text-xs font-semibold text-[var(--text-2)]">鉴权 secret（live 用）</label>
        <div className="flex gap-2">
          <input
            value={secretDraft}
            onChange={(e) => setSecretDraft(e.target.value)}
            placeholder="粘贴后端 AUTH_SECRET"
            className="flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs outline-none focus:border-[var(--c-primary)]"
          />
          <button
            type="button"
            className="rounded-lg bg-[var(--c-primary)] px-3 py-1.5 text-xs font-medium text-white"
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
      </div>
      <div style={itemStyle(6)} className="rounded-xl bg-[var(--surface-2)] p-3">
        <div className="mb-1 text-xs font-semibold text-[var(--text-2)]">MCP 健康</div>
        <div className="flex items-center gap-2">
          <span
            className="h-2.5 w-2.5 rounded-full"
            style={{ background: health === "ok" ? "var(--c-success)" : health === "slow" ? "var(--c-warn)" : "var(--c-danger)" }}
          />
          <span className="text-sm">
            {health === "ok" ? "正常" : health === "slow" ? "响应缓慢" : "离线"}
          </span>
        </div>
      </div>
    </Sheet>
  );
}

function Toggle({ on, onChange }: { on: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
      className="relative h-6 w-11 rounded-full transition-colors"
      style={{ background: on ? "var(--c-primary)" : "var(--surface-2)" }}
    >
      <span
        className="absolute top-0.5 h-5 w-5 rounded-full bg-white shadow"
        style={{
          left: 0,
          transform: `translateX(${on ? 22 : 2}px)`,
          transition: "transform 220ms cubic-bezier(0.2,0.8,0.2,1)",
        }}
      />
    </button>
  );
}
