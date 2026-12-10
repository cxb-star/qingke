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
await page.goto("http://localhost:5173");
await page.waitForSelector("textarea");
await page.fill("textarea", "我的退款到哪了？");
await page.keyboard.press("Enter");
await page.waitForTimeout(3200);
// 抓 AI 气泡的实际 bounding box 与内部 DOM 文本
const info = await page.evaluate(() => {
  const bubbles = document.querySelectorAll(".max-w-\\[78\\%\\]");
  const ai = bubbles[bubbles.length - 1];
  const r = ai?.getBoundingClientRect();
  return {
    aiCount: bubbles.length,
    rect: r ? { top: r.top, height: r.height } : null,
    innerHTMLlen: ai?.innerHTML.length ?? 0,
    hasRing: !!ai?.querySelector("svg circle"),
    hasChips: ai?.querySelectorAll("a.rounded-full").length,
    text: ai?.innerText.slice(0, 120),
  };
});
console.log(JSON.stringify(info, null, 2));
await page.screenshot({ path: `${OUT}/qa_inspect.png` });
await browser.close();
