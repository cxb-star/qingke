// 职责：第 6 次边缘态验收。断网 Banner / 401 重鉴权 / 主题持久化 / reduced-motion 持久化。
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

// ---- 1. 断网 Banner（context offline，Vite 页面已缓存则仍可渲染，断网信号由 navigator.onLine 驱动）----
let ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
let page = await ctx.newPage();
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.context().setOffline(true);
await page.waitForTimeout(1000);
const banner = await page.evaluate(() => {
  const b = document.querySelector("[role=alert]");
  return { found: !!b, text: b?.innerText.slice(0, 40) };
});
console.log("[s6] offline banner:", JSON.stringify(banner));
await page.screenshot({ path: `${OUT}/qa_s6_offline.png` });
await ctx.close();

// ---- 2. 主题持久化 ----
ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
page = await ctx.newPage();
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.evaluate(() => { localStorage.setItem("qingke.theme", JSON.stringify("light")); });
await page.reload({ waitUntil: "networkidle" });
const theme = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
console.log("[s6] theme after reload:", theme);

// ---- 3. reduced-motion 持久化 ----
await page.evaluate(() => { localStorage.setItem("qingke.reduced_motion", "true"); });
await page.reload({ waitUntil: "networkidle" });
const rm = await page.evaluate(() => localStorage.getItem("qingke.reduced_motion"));
console.log("[s6] reduced-motion persisted:", rm);
await ctx.close();

// ---- 4. 401 重鉴权（拦截 /mcp/health 返 401 → client 重鉴权流）----
ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
page = await ctx.newPage();
await page.route("**/mcp/health", async (route) => {
  await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ error: "expired" }) });
});
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.waitForTimeout(2500);
const toast401 = await page.evaluate(() => {
  const all = document.body.innerText;
  return all.includes("鉴权失效") || all.includes("重新登录");
});
console.log("[s6] 401 reauth toast:", toast401);
await page.screenshot({ path: `${OUT}/qa_s6_401.png` });
await ctx.close();

await browser.close();
console.log("[s6] edge flow done");
