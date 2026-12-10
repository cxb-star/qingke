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
  const overlays = Array.from(document.querySelectorAll("[class*=inset-0]"));
  const info = overlays.map((el) => {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return {
      cls: el.className.slice(0, 60),
      z: cs.zIndex,
      display: cs.display,
      w: Math.round(r.width),
      h: Math.round(r.height),
      top: Math.round(r.top),
      pointer: cs.pointerEvents,
    };
  });
  return {
    overlayCount: overlays.length,
    info,
    bodyLen: document.body.innerText.length,
    segTop: Math.round(document.querySelector("[role=tablist]")?.getBoundingClientRect().top ?? -1),
  };
});
console.log(JSON.stringify(diag, null, 2));
await browser.close();
