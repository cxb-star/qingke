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
await page.evaluate(() => {
  const btns = Array.from(document.querySelectorAll("button"));
  const target = btns.find((b) => b.innerText.includes("查看工单"));
  target?.click();
});
await page.waitForTimeout(1200);
const diag = await page.evaluate(() => {
  const dialogs = Array.from(document.querySelectorAll("[role=dialog]"));
  const d = dialogs[0];
  return {
    count: dialogs.length,
    dRect: d ? { top: Math.round(d.getBoundingClientRect().top), left: Math.round(d.getBoundingClientRect().left), w: Math.round(d.getBoundingClientRect().width), h: Math.round(d.getBoundingClientRect().height) } : null,
    dTag: d?.tagName,
    dParent: d?.parentElement?.tagName,
    stepperExists: !!document.querySelector("button[aria-label=已派单], button[aria-label=处理中]"),
    bodyStart: document.body.innerText.slice(0, 80),
  };
});
console.log(JSON.stringify(diag, null, 2));
await browser.close();
