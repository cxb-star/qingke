"""验证工单详情时间线（live 模式）。

前置：后端 8000/8011 + 前端 5173（BACKEND_PORT 指向同一后端）。
"""
import asyncio
import base64
import hashlib
import hmac
import json
from pathlib import Path

from playwright.async_api import async_playwright

SECRET = "test-secret-for-local-dev"
OUT = Path(__file__).parent / "screenshots"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_token(secret: str, tenant: str = "dev") -> str:
    payload = _b64(json.dumps({"tenant_id": tenant}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


async def main() -> None:
    token = make_token(SECRET)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 420, "height": 900}, device_scale_factor=2)
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        await page.add_init_script(
            f"localStorage.setItem('qingke.backend_mode', {json.dumps(json.dumps('live'))});"
            f"localStorage.setItem('qingke.hmac_token', {json.dumps(token)});"
            f"localStorage.setItem('qingke.auth_secret', {json.dumps(SECRET)});"
        )
        await page.goto("http://localhost:5173/#tickets", wait_until="networkidle")
        await page.wait_for_timeout(1200)
        print("[ls]", await page.evaluate("localStorage.getItem('qingke.backend_mode')"))

        rows = await page.locator("li").all_inner_texts()
        print("[list] rows:", len(rows), [r.replace("\n", " | ") for r in rows[:4]])
        await page.screenshot(path=str(OUT / "tickets_list_live.png"))

        # 优先挑未关闭的工单（有可点的流转按钮）；否则退回第一行
        target = page.locator("li").filter(has_not_text="已关闭").first
        if not await target.count():
            target = page.locator("li").first
        print("[list] target:", (await target.inner_text()).replace("\n", " ")[:60] if await target.count() else "none")
        await target.click()
        await page.wait_for_timeout(900)

        dialog = page.locator("[role=dialog]")
        text = await dialog.inner_text()
        print("[sheet] has 流转记录:", "流转记录" in text)
        print("[sheet] states:", [s for s in ("待处理", "已派单", "已解决") if s in text])
        steps = await dialog.locator("ol li").all_inner_texts()
        print("[sheet] timeline items:", [s.replace("\n", " ") for s in steps])
        await page.screenshot(path=str(OUT / "tickets_timeline_live.png"))
        await page.set_viewport_size({"width": 1280, "height": 900})
        await page.wait_for_timeout(400)
        await page.screenshot(path=str(OUT / "tickets_timeline_desktop.png"))

        # 真实流转：点主按钮 → 等后端返回后时间线应补一条「已关闭」
        btn = dialog.locator("button", has_text="流转到").first
        if await btn.count():
            await btn.click()
            await page.wait_for_timeout(1500)
            after = await dialog.inner_text()
            print("[flow] closed in sheet:", "已关闭" in after)
            print("[flow] timeline now:", [s.replace("\n", " ") for s in await dialog.locator("ol li").all_inner_texts()])
            await page.screenshot(path=str(OUT / "tickets_timeline_after_close.png"))
        print("[console] errors:", errors[:5])
        print("[console] error count:", len(errors))
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())

