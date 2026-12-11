// 渲染知识库控制面板并截图，用于视觉核验（仅本地开发用）。
const { chromium } = require("playwright-core");
const fs = require("fs");
const path = require("path");

(async () => {
  const base = process.argv[2] || "http://127.0.0.1:8014";
  const outDir = path.join(__dirname, "screenshots");
  fs.mkdirSync(outDir, { recursive: true });

  // 指定本机已安装的 Chromium（默认无头壳版本缺失时用完整版）
  const exe = process.env.KB_CHROME ||
    path.join(process.env.LOCALAPPDATA, "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
  const browser = await chromium.launch({ executablePath: fs.existsSync(exe) ? exe : undefined });
  const results = [];

  async function shot(name, viewport, fn) {
    const page = await browser.newPage({ viewport });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.goto(`${base}/#kb`, { waitUntil: "networkidle" });
    if (fn) await fn(page);
    const file = path.join(outDir, name);
    await page.screenshot({ path: file, fullPage: true });
    const info = await page.evaluate(() => ({
      text: document.body.innerText.slice(0, 600),
      scrollH: document.body.scrollHeight,
    }));
    results.push({ name, file, errors, ...info });
    await page.close();
  }

  await shot("kb_desktop.png", { width: 1280, height: 900 });
  await shot("kb_mobile.png", { width: 390, height: 844 });

  // 交互：填检索框 + 点检索，验证结果渲染
  await shot("kb_search.png", { width: 1280, height: 900 }, async (page) => {
    await page.getByPlaceholder("输入问题，如：退款多久到账").fill("退款多久到账");
    await page.getByRole("button", { name: "检索" }).click();
    await page.waitForTimeout(1500);
  });

  console.log(JSON.stringify(results, null, 2));
  await browser.close();
})().catch((e) => {
  console.error("FAILED", e);
  process.exit(1);
});
