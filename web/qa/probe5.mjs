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
const consoleLogs = [];
page.on("console", (m) => consoleLogs.push(m.text()));
await page.goto("http://localhost:5173/?scenario=need_human", { waitUntil: "networkidle" });
await page.waitForSelector("textarea");
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(1600);
// 直接改 chatStore：模拟点击"查看工单"的副作用
const setP = await page.evaluate(() => {
  // 找 HumanCard 的"查看工单"按钮
  const btns = Array.from(document.querySelectorAll("button"));
  const t = btns.find((b) => b.innerText.includes("查看工单"));
  if (!t) return "no btn";
  t.click();
  return "clicked";
});
await page.waitForTimeout(400);
const at400 = await page.evaluate(() => ({
  hash: location.hash,
  // 工单页是否挂载（有 li）
  hasTickets: document.querySelectorAll("li").length > 0,
}));
console.log("at400:", JSON.stringify(at400));
await page.waitForTimeout(1500);
const at1900 = await page.evaluate(() => ({
  dialogCount: document.querySelectorAll("[role=dialog]").length,
  stepperButtons: document.querySelectorAll("button[aria-label]").length,
}));
console.log("at1900:", JSON.stringify(at1900));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s4_final.png" });
await browser.close();
