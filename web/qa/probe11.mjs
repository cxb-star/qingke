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
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
await page.goto("http://localhost:5173/?scenario=need_human", { waitUntil: "networkidle" });
await page.waitForSelector("textarea");
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(1800);
// 模拟用户完整操作：点"查看工单"（真实 click，不是 evaluate）
await page.locator("button", { hasText: "查看工单" }).first().click();
await page.waitForTimeout(1200);
const s = await page.evaluate(() => ({
  hash: location.hash,
  session: sessionStorage.getItem("qingke.pending_ticket"),
  dialog: document.querySelectorAll("[role=dialog]").length,
}));
console.log(JSON.stringify(s));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s4_shared.png" });
await browser.close();
