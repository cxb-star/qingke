// 用系统 Edge（Playwright CDP）验证控制面板 live 模式：切换模式 → 填词 → 检索 → 截图。
const { chromium } = require("playwright-core");
const path = require("path");
const fs = require("fs");

(async () => {
  const base = process.argv[2] || "http://127.0.0.1:8014";
  const outDir = path.join(__dirname, "screenshots");
  fs.mkdirSync(outDir, { recursive: true });
  const edge = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";

  const browser = await chromium.launch({
    executablePath: edge,
    args: ["--no-sandbox", "--disable-gpu"],
  });
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });

  // live 模式 + 固定 dev secret（后端 .env 是 test-secret-for-local-dev）
  await page.addInitScript(() => {
    localStorage.setItem("qingke.backend_mode", JSON.stringify("live"));
    localStorage.setItem("qingke.auth_secret", "test-secret-for-local-dev");
  });
  await page.goto(`${base}/#kb`, { waitUntil: "networkidle" });
  await page.waitForTimeout(1200);

  const modeBanner = await page.getByText("切换到 live").count();
  const docRows = await page.locator("ul li").count();

  await page.getByPlaceholder("输入问题，如：退款多久到账").fill("退款多久到账");
  await page.getByRole("button", { name: "检索" }).click();
  await page.waitForTimeout(2500);

  const bodyText = await page.evaluate(() => document.body.innerText);
  await page.screenshot({ path: path.join(outDir, "kb_live_search.png"), fullPage: true });

  console.log(JSON.stringify({
    bannerVisible: modeBanner > 0,
    docRows,
    hasTierLine: bodyText.includes("使用层"),
    hasPercent: /\d+%/.test(bodyText),
    errors,
    excerpt: bodyText.slice(0, 800),
  }, null, 2));
  await browser.close();
})().catch((e) => { console.error("FAILED", e); process.exit(1); });
