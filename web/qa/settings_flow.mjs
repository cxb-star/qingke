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

// 移动端
let page = await browser.newPage({ viewport: { width: 390, height: 844 } });
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.click("button[aria-label=设置]");
await page.waitForTimeout(1200);
await page.screenshot({ path: `${OUT}/qa_s5_settings_mobile.png` });
await page.close();

// 桌面端
page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.click("button[aria-label=设置]");
await page.waitForTimeout(1200);
await page.screenshot({ path: `${OUT}/qa_s5_settings_desktop.png` });
// 切主题到亮色
await page.click("text=亮色");
await page.waitForTimeout(600);
// 切通道到 MCP
await page.click("text=MCP");
await page.waitForTimeout(400);
await page.screenshot({ path: `${OUT}/qa_s5_settings_light_mcp.png` });
await browser.close();
console.log("[s5] settings captured");
