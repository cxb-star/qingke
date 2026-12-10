from playwright.sync_api import sync_playwright

logs = []
with sync_playwright() as pw:
    b = pw.chromium.launch()
    p = b.new_page(viewport={"width": 1280, "height": 800})
    p.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
    p.on("pageerror", lambda e: logs.append(f"PAGEERROR: {e}"))

    # 1. mock 正常流
    p.goto("http://localhost:5173/#chat", wait_until="networkidle")
    p.wait_for_timeout(400)
    p.fill("textarea", "我的退款到哪了？")
    p.press("textarea", "Enter")
    p.wait_for_timeout(3000)
    print("== normal answer tail:", " | ".join(p.inner_text("body").split("\n")[-4:]))

    # 2. low_conf
    p.goto("http://localhost:5173/?scenario=low_conf", wait_until="networkidle")
    p.wait_for_timeout(400)
    p.fill("textarea", "退款没到账")
    p.press("textarea", "Enter")
    p.wait_for_timeout(3000)
    txt = p.inner_text("body")
    print("== low_conf has clarify:", "λ 人工" in txt or "是否" in txt or "人工" in txt)

    # 3. need_human -> ticket
    p.goto("http://localhost:5173/?scenario=need_human", wait_until="networkidle")
    p.wait_for_timeout(400)
    p.fill("textarea", "投诉")
    p.press("textarea", "Enter")
    p.wait_for_timeout(3500)
    txt2 = p.inner_text("body")
    print("== need_human has ticket:", "工单" in txt2)
    # 点击查看工单
    for txt in p.query_selector_all("text=查看工单"):
        txt.click()
        p.wait_for_timeout(800)
    print("== after open ticket hash:", p.evaluate("location.hash"))
    p.wait_for_timeout(900)
    p.screenshot(path="screenshots/needhuman_tickets.png")
    print("== tickets page text snippet:", " | ".join(p.inner_text("body").split("\n")[:6]))

    # 4. 浏览器后退按钮 -> 应回到 chat（hash）
    p.go_back()
    p.wait_for_timeout(900)
    print("== after go_back hash:", p.evaluate("location.hash"))
    p.screenshot(path="screenshots/after_back.png")

    b.close()
    print("== console:", " \\n".join(logs))