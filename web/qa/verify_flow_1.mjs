import { chromium } from "playwright";
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 800 } });
  const logs = [];
  p.on("console", (m) => logs.push(m.type() + ": " + m.text()));
  p.on("pageerror", (e) => logs.push("PAGEERROR: " + e.message));

  // 1. 打开聊天 mock 页
  await p.goto("http://localhost:5173/#chat", { waitUntil: "networkidle" });
  await p.waitForTimeout(400);
  await p.screenshot({ path: "screenshots/shot_chat_new.png" });

  // 输入"退款"发送（normal 场景应流式）
  await p.fill("textarea", "我的退款到哪了？");
  await p.press("textarea", "Enter");
  await p.waitForTimeout(2500);
  await p.screenshot({ path: "screenshots/shot_chat_answer.png" });
  const ans = await p.evaluate(() => document.body.innerText);
  console.log("== mock normal answer snippet:", ans.split("\n").slice(-6).join(" | "));

  // 2. 切低置信度剧本
  await p.goto("http://localhost:5173/?scenario=low_conf");
  await p.waitForTimeout(400);
  await p.fill("textarea", "退款没到账");
  await p.press("textarea", "Enter");
  await p.waitForTimeout(2000);
  await p.screenshot({ path: "screenshots/shot_lowconf.png" });
  const lc = await p.evaluate(() => document.body.innerText);
  console.log("== low_conf has clarify:", /号|联系上|人工/.test(lc), "has 转人工btn:", /转人工/.test(lc));

  // 3. need_human → 查工单按钮
  await p.goto("http://localhost:5173/?scenario=need_human");
  await p.waitForTimeout(400);
  await p.fill("textarea", "投诉");
  await p.press("textarea", "Enter");
  await p.waitForTimeout(2500);
  await p.screenshot({ path: "screens/shot_needhuman.png" });
  const nk = await p.evaluate(() => document.body.innerText);
  console.log("== need_human has 工单:", /工单|TK-/.test(nk));

  await b.close();
  console.log("== console:", logs.join(" \n"));
})().catch(e => { console.error("ERR", e.message); process.exit(1); });