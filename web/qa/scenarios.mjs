// 职责：验证 need_human / low_conf / cut_off 三场景的收尾编排（转人工卡片 / 低置信环形变 warn / 断流中断态）。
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
  await page.goto(`http://localhost:5173/?scenario=${scenario}#chat`);
  await page.waitForSelector("textarea");
  await page.fill("textarea", "我的退款到哪了？");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(waitMs);
  await page.screenshot({ path: `${OUT}/${outFile}` });
  await page.close();
}

await run("need_human", "qa_need_human.png", 1500);
await run("low_conf", "qa_low_conf.png", 1500);
await run("cut_off", "qa_cut_off.png", 4000);
await browser.close();
console.log("[qa] all scenarios captured");
