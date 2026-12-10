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
await page.waitForTimeout(1600);
const clickResult = await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  const target = btns.find((b) => b.innerText.includes("查看工单"));
  if (!target) return { found: false };
  target.click();
  return { found: true };
});
console.log("click:", JSON.stringify(clickResult));
await page.waitForTimeout(1200);
const state = await page.evaluate(() => {
  const li = document.querySelector("li");
  const liRect = li?.getBoundingClientRect();
  const seg = document.querySelector("[role=tablist]");
  const segRect = seg?.getBoundingClientRect();
  return {
    hash: location.hash,
    liCount: document.querySelectorAll("li").length,
    liTop: liRect ? Math.round(liRect.top) : null,
    segTop: segRect ? Math.round(segRect.top) : null,
    ticketText: document.body.innerText.includes("工单"),
  };
});
console.log(JSON.stringify(state, null, 2));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s4_probe3.png" });
await browser.close();
