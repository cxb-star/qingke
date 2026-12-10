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
const r = await page.evaluate(() => {
  const t = Array.from(document.querySelectorAll("button")).find((b) => b.innerText.includes("查看工单"));
  if (!t) return "no btn";
  t.click();
  return "clicked";
});
console.log(r);
// 立即读 sessionStorage（消费前）
await page.waitForTimeout(120);
const s1 = await page.evaluate(() => ({
  hash: location.hash,
  session: sessionStorage.getItem("qingke.pending_ticket"),
}));
console.log("immediate:", JSON.stringify(s1));
await page.waitForTimeout(1200);
const s2 = await page.evaluate(() => ({
  session: sessionStorage.getItem("qingke.pending_ticket"),
  dialog: document.querySelectorAll("[role=dialog]").length,
}));
console.log("after:", JSON.stringify(s2));
await browser.close();
