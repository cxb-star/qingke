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
// 点前打印当前 pending
const pre = await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  const t = btns.find((b) => b.innerText.includes("查看工单"));
  const storeProbe = window.__ZUSTAND_CHAT__ ?? null;
  return { btnFound: !!t, hasDebug: !!storeProbe };
});
console.log("pre:", JSON.stringify(pre));
const clickRes = await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  const t = btns.find((b) => b.innerText.includes("查看工单"));
  if (!t) return { found: false };
  t.click();
  return { found: true };
});
await page.waitForTimeout(300);
const mid = await page.evaluate(() => ({
  hash: location.hash,
  chatStillVisible: document.body.innerText.includes("剧本：need_human"),
  ticketVisible: document.body.innerText.includes("工单"),
}));
console.log("mid:", JSON.stringify(mid));
await page.waitForTimeout(1000);
const post = await page.evaluate(() => ({
  hash: location.hash,
  liCount: document.querySelectorAll("li").length,
  ticketHeaderVisible: Array.from(document.querySelectorAll("h1")).some((h) => h.innerText === "工单"),
}));
console.log("post:", JSON.stringify(post));
await browser.close();
