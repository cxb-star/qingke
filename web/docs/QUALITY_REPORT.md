# 倾客·前端 项目质量检测报告

日期：2026-10-27
范围：`qingke/web`（React 18 + TS + Vite + Tailwind + Framer Motion + Zustand）

---

## 一、质量门禁（自动）

| 门禁 | 结果 | 备注 |
|---|---|---|
| `tsc --noEmit` 类型检查 | ✅ 0 错 | 全量严格模式（strict: true） |
| `vite build` 产物 | ✅ 通过 | 325KB / gzip 105KB（单 bundle，未拆 chunk） |
| `vitest` 单测（SSE 解析器 + 适配器） | ✅ 9/9 通过 | 覆盖粘包/半包/done帧/预取消/断流/非2xx + 结构化错误帧 |

### SSE 解析器单测覆盖（契约最硬的模块）
- 正常分片逐帧交付 + done 帧带元数据
- 粘包（一个 chunk 含多条 event）
- 半包（分片被切断，buffer 拼接还原）
- 预取消（AbortController 已 abort，不发请求）
- 断流（读完无 done 帧 → network）
- 非 2xx → network
- `normalizeSseEvent`：结构化错误帧（401/429）、字符串帧、非法 JSON 不抛错

---

## 二、代码健康度

### 2.1 好的地方
- **动效 token 单一事实源**：`motion/tokens.ts` 集中定义 spring ×3 / 时长 ×3 / 缓动 / stagger / reduced-motion 降级，组件无魔法数字
- **假设集中**：`api/adapters.ts` 所有 `// ASSUMPTION` 收口，组件不散落假设
- **受控组件**：Button/Sheet/Toast/Segmented/Ring/CountUp/Skeleton/EmptyState 全部受控可复用
- **类型安全**：全量 `strict: true`，接口类型集中 `api/types.ts`
- **rAF 节流**：SSE 分片合并渲染（`pendingChunkRef` + `requestAnimationFrame`），避免每分片一次 store 写入
- **双兜底 reduced-motion**：CSS `@media` + JS `isReducedMotion`（系统 + 用户覆盖）

### 2.2 待改进（按优先级）

**P0 — 测试覆盖缺口**
- [ ] 前端只有 SSE 解析器单测；`useSseChat`（时序/重鉴权/退避）、`useTicketTransition`（乐观更新/回滚）、`chatStore` 无单测
- [ ] 无组件测试（Button 5 态 / Sheet 拖拽 / Toast 堆叠）；建议补 `@testing-library/react` 用例
- [ ] 无 E2E 冒烟（qa/*.mjs 脚本手动，未纳入 CI）

**P1 — 工程化**
- [ ] 无 ESLint / Prettier 配置（仅 TS 类型检查）
- [ ] 无 CI 流水线（build/test/typecheck 手动）
- [ ] 单 bundle 105KB gzip：可按路由拆 chunk（`manualChunks`），首屏减载
- [ ] `qa/*.mjs` 依赖 npx 缓存全局 playwright，路径硬编码，跨机不可复现

**P2 — 代码味道**
- [ ] `useSseChat` 的 mock / 真实两轨各写一份 onEvent 逻辑（重复），可抽公共 reducer
- [ ] `RouteTransition` 冷启动 `firstMount` ref + initial 计算偏 hack，建议换 `AnimatePresence` `initial={false}` 或首帧直接目标
- [ ] `GlobalShell` 健康轮询失败 Toast 用 `e.message.includes("5")` 判 5xx，字符串匹配脆弱，建议查 `ApiError.code`
- [ ] `Segmented` 的 `activeColor`/`activeTextColor` prop 未接线（硬编码 `--c-primary`）
- [ ] `SettingsSheet` 子项入场用内联 style 手写 CSS transition，与 `motion/tokens` 的 stagger token 脱节（两处 50ms 数字）

**P2 — 可访问性**
- [ ] 对比度需工具校验（暗色 `--text-2 #9aa1b3` on `--surface #161922` 约 5.8:1 ✅，但 warn 色 on 浅底要单独验）
- [ ] Sheet 焦点陷阱只覆盖 Tab/Shift+Tab，未处理 iframe/嵌套可聚焦元素
- [ ] `prefers-reduced-motion` 覆盖用户手动开关，但系统级切换（运行时改变）未监听

---

## 三、后端测试现状（关联，供参考）

`qingke/tests` 全量：**155 passed / 5 failed**
- 4 个失败（`test_mcp_server` × 3 + `test_multitenant_auth` × 1）同根因：`asyncio.run()` 跨事件循环复用 fakeredis 连接池 → `RuntimeError: Event loop is closed`（测试 harness 问题，非产品 bug）
- 1 个失败（`test_t1_dotenv`）：全量跑失败、单独跑通过（flaky，疑似 .env 加载顺序副作用）
- 结论：产品逻辑本身健壮（155 通过），失败集中在测试基建，建议修 fixture 的事件循环作用域

---

## 四、验收清单状态

`docs/ACCEPTANCE_CHECKLIST.md` 9 大类全项已手动 + Playwright 实测：
- ✅ 按钮 5 态 / Sheet 弹出+拖拽 / 流式节奏 / 转人工共享元素 / 工单流转 / 断网+401+429+5xx 边缘态 / reduced-motion / 全局壳层 / 可访问性
- 401 重鉴权 + 429 退避已端到端收口（mock 结构化错误帧 → useSseChat 真实语义）

---

## 五、结论

前端工程质量**可用、类型安全、动效系统成熟**，核心契约模块（SSE 解析器）有单测兜底。
主要短板在**测试覆盖广度**（只有 1 个模块有单测）与**工程化基建**（无 lint / CI / 路由拆包）。
建议下一步优先级：补 `useSseChat` + `useTicketTransition` + 关键组件的测试 → 上 ESLint + CI → 路由懒加载拆包。
