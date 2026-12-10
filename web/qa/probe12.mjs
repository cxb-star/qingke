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
await page.goto("http://localhost:5173", { waitUntil: "networkidle" });
await page.click("button[aria-label=设置]");
await page.waitForTimeout(1000);
const diag = await page.evaluate(() => {
  const dialog = document.querySelector("[role=dialog]");
  const dcs = dialog ? getComputedStyle(dialog) : null;
  const inner = dialog?.querySelector("div");
  const items = Array.from(dialog?.querySelectorAll("label") ?? []);
  const label = items[0];
  const lcs = label ? getComputedStyle(label) : null;
  const r = label?.getBoundingClientRect();
  return {
    dialogH: dcs?.height,
    dialogMaxH: dcs?.maxHeight,
    dialogOverflow: dcs?.overflowY,
    dialogParent: dialog?.parentElement?.className.slice(0, 60),
    innerH: inner?.getBoundingClientRect().height,
    labelTop: r ? Math.round(r.top) : null,
    labelOpacity: lcs?.opacity,
    labelFound: !!label,
    itemsCount: items.length,
  };
});
console.log(JSON.stringify(diag, null, 2));
await browser.close();
