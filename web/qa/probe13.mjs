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
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
const page = await ctx.newPage();
await page.route("**/mcp/health", async (route) => {
  await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ error: "expired" }) });
});
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.waitForTimeout(3500);
const s = await page.evaluate(() => ({
  toasts: document.body.innerText.match(/鉴权失效|重新登录|正在重新/g)?.length ?? 0,
  bodyHasReauth: document.body.innerText.includes("正在重新登录"),
  bodyHas401: document.body.innerText.includes("鉴权失效"),
}));
console.log(JSON.stringify(s));
await page.screenshot({ path: "C:/Users/bin/Documents/ChatGPT/boss专家/qingke/web/qa_s6_401_probe.png" });
await browser.close();
