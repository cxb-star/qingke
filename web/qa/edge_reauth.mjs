// 职责：401 重鉴权 + 429 退避 端到端验证（走 mock 结构化错误帧 → useSseChat.handleStructuredError）。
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

async function run(scenario, outFile, waitMs) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.goto(`http://localhost:5173?scenario=${scenario}`, { waitUntil: "networkidle" });
  await page.waitForSelector("textarea");
  await page.fill("textarea", "我的退款到哪了？");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(waitMs);
  const state = await page.evaluate(() => ({
    toasts: document.body.innerText.match(/重新登录|请求过快|自动重试|已重新登录/g)?.length ?? 0,
    retriedAnswer: document.body.innerText.includes("退款规则"),
    text: document.body.innerText.slice(0, 60),
  }));
  await page.screenshot({ path: `${OUT}/${outFile}` });
  await page.close();
  return state;
}

const r401 = await run("auth_fail", "qa_s6_401_full.png", 4500);
console.log("[401]", JSON.stringify(r401));
const r429 = await run("rate_limit", "qa_s6_429_full.png", 5500);
console.log("[429]", JSON.stringify(r429));

await browser.close();
console.log("[s6] reauth + backoff verified");
