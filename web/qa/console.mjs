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
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.evaluate(() => { location.hash = "#tickets"; });
await page.waitForTimeout(900);
// 滚到列表区
await page.evaluate(() => {
  const el = document.querySelector(".overflow-y-auto");
  el?.scrollBy({ top: 600 });
});
await page.waitForTimeout(400);
await page.screenshot({ path: `${OUT}/qa_s4_list_view.png` });
await browser.close();
