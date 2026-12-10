// 职责：第 4 次交互验收（走真实路由：goto 首页 → hashchange 驱动）。
// 1. need_human 剧本 → 点"查看工单" → 共享元素飞入工单页 → 详情 Sheet 打开
// 2. 工单列表点行 → 详情 Sheet 步进条 → 乐观流转
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const fs = require("fs");
const npxCache = "C:/Users/bin/AppData/Local/npm-cache/_npx";
let pwPath = null;
for (const d of fs.readdirSync(npxCache)) {
  const cand = npxCache + "/" + d + "/node_modules/playwright";
  if (fs.existsSync(cand)) { pwPath = cand; break; }
}
const { chromium } = require(pwPath);

const OUT = "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });

// ---- 1. need_human → 跳工单（走 hashchange，不直接 goto #tickets）----
await page.goto("http://localhost:5173/?scenario=need_human", { waitUntil: "networkidle" });
await page.waitForSelector("textarea");
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(1500);
await page.screenshot({ path: `${OUT}/qa_s4_need_human.png` });
await page.click("text=查看工单");
await page.waitForTimeout(1000);
await page.screenshot({ path: `${OUT}/qa_s4_ticket_sheet.png` });
const sheetOpen = await page.locator("[role=dialog]").count();
console.log("[s4] need_human → ticket sheet open:", sheetOpen > 0, "hash:", await page.evaluate(() => location.hash));

// ---- 2. 工单列表 + 详情 + 乐观流转 ----
await page.evaluate(() => { location.hash = "#tickets"; });
await page.waitForTimeout(900);
await page.screenshot({ path: `${OUT}/qa_s4_tickets_list.png` });
await page.locator("li", { hasText: "TK-2026-0001" }).first().click();
await page.waitForTimeout(700);
await page.screenshot({ path: `${OUT}/qa_s4_tickets_detail.png` });
const flowBtn = page.locator("button", { hasText: /流转到/ }).first();
if (await flowBtn.count()) {
  await flowBtn.click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/qa_s4_optimistic.png` });
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${OUT}/qa_s4_after_flow.png` });
}
await browser.close();
console.log("[s4] done");
