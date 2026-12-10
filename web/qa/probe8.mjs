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
await page.goto("http://localhost:5173/#tickets", { waitUntil: "networkidle" });
await page.waitForTimeout(1500);
const diag = await page.evaluate(() => {
  const li = document.querySelector("li");
  const rt = document.querySelector("[class*=overflow-y-auto]");
  const cs = rt ? getComputedStyle(rt) : null;
  return {
    rtOpacity: cs?.opacity,
    rtTransform: cs?.transform,
    liTop: li ? Math.round(li.getBoundingClientRect().top) : null,
    bodyStart: document.body.innerText.slice(0, 40),
  };
});
console.log(JSON.stringify(diag, null, 2));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s4_direct3.png" });
await browser.close();
