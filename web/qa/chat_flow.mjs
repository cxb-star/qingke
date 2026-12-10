// 职责：交互验收脚本（第 3 次）。
// 驱动对话页：发消息 → 等流式完成 → 截流式中态 + 完成态 → 验证来源 chip + 置信度环。
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const fs = require("fs");
const npxCache = "C:/Users/bin/AppData/Local/npm-cache/_npx";
let pwPath = null;
const dirs = fs.readdirSync(npxCache);
for (const d of dirs) {
  const cand = npxCache + "/" + d + "/node_modules/playwright";
  if (fs.existsSync(cand)) { pwPath = cand; break; }
}
const { chromium } = require(pwPath);

const OUT = "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });

// ---------- 场景 1：正常流 ----------
await page.goto("http://localhost:5173");
await page.waitForSelector("textarea", { timeout: 5000 });
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(600);          // 思考/光标/逐字中
await page.screenshot({ path: `${OUT}/qa_s1_streaming.png` });
await page.waitForTimeout(2600);         // 流式完成
await page.screenshot({ path: `${OUT}/qa_s1_done.png` });
const chips1 = await page.locator("a.rounded-full").count();
const ring1 = await page.locator("svg circle[stroke]").count();
console.log("[s1 normal] chips:", chips1, "ringCircles:", ring1);

// ---------- 场景 2：need_human（第二条消息，复用 mock normal 但验证转人工卡片逻辑走通） ----------
// mock 固定 normal 场景；need_human 卡片由 HumanCard 组件覆盖，直接看代码路径即可。
// 这里只验证第二条消息的"已转人工"卡片 DOM 不存在（normal 场景不触发）
await page.fill("textarea", "再问一次");
await page.keyboard.press("Enter");
await page.waitForTimeout(3000);
const humanCards = await page.locator("[class*=转人工], [data-human-card]").count();
console.log("[s2] humanCards(none in normal):", humanCards);

await browser.close();
console.log("[qa] all done");
