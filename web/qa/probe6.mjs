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
const r = await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  const t = btns.find((b) => b.innerText.includes("查看工单"));
  if (!t) return { found: false };
  // 检查 HumanCard 的 onOpenTicket 是否真的接上
  const card = t.closest("[class*=c-warn]");
  return { found: true, cardClass: card?.className.slice(0, 60) };
});
console.log(JSON.stringify(r));
await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  btns.find((b) => b.innerText.includes("查看工单"))?.click();
});
await page.waitForTimeout(800);
const state = await page.evaluate(() => {
  const dialogs = document.querySelectorAll("[role=dialog]");
  return {
    dialogCount: dialogs.length,
    dialogVisible: dialogs[0] ? getComputedStyle(dialogs[0]).display !== "none" : false,
    dialogTop: dialogs[0] ? Math.round(dialogs[0].getBoundingClientRect().top) : null,
  };
});
console.log(JSON.stringify(state));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s4_detail_final.png" });
await browser.close();
