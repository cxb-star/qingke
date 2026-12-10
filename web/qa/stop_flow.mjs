// 职责：验证"中断 / 重试"路径。发慢网剧本 → 点停止方块 → 截"已中断"态 → 点重试 → 截重试中。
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

await page.goto("http://localhost:5173/?scenario=slow#chat");
await page.waitForSelector("textarea");
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(1500); // 流式中

// 点停止方块
await page.click("button[aria-label=停止]");
await page.waitForTimeout(500);
await page.screenshot({ path: `${OUT}/qa_stopped.png` });

// 点"重试"
const retryBtn = page.locator("button", { hasText: "重试" }).first();
await retryBtn.click();
await page.waitForTimeout(1500);
await page.screenshot({ path: `${OUT}/qa_retrying.png` });

await browser.close();
console.log("[qa] stop/retry captured");
