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
await page.waitForTimeout(3500);
const info = await page.evaluate(() => {
  const ai = document.querySelectorAll(".max-w-\\[78\\%\\]");
  const last = ai[ai.length - 1];
  const chip = last?.querySelector("a.rounded-full");
  const chipBox = chip?.getBoundingClientRect();
  const chipCs = chip ? getComputedStyle(chip) : null;
  const parent = chip?.parentElement;
  const parentCs = parent ? getComputedStyle(parent) : null;
  return {
    chipTag: chip?.tagName,
    chipText: chip?.textContent,
    chipRect: chipBox ? { top: Math.round(chipBox.top), height: Math.round(chipBox.height), width: Math.round(chipBox.width) } : null,
    chipOpacity: chipCs?.opacity,
    chipTransform: chipCs?.transform,
    parentDisplay: parentCs?.display,
    parentOpacity: parentCs?.opacity,
    parentTag: parent?.tagName,
  };
});
console.log(JSON.stringify(info, null, 2));
await browser.close();
