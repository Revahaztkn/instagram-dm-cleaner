"""The built dashboard, driven like a user would, against the mock page."""
import json
from pathlib import Path

import pytest
from playwright.async_api import async_playwright, expect

UI = Path(__file__).resolve().parents[2] / "frontend"
pytestmark = pytest.mark.skipif(not (UI / "dist/index.html").exists(), reason="run 'npm run build' first")


async def test_whole_flow_in_the_dashboard(h, mock):
    tr, en = (json.loads((UI / f"src/i18n/{x}.json").read_text("utf-8")) for x in ("tr", "en"))
    total = sum(m["mine"] for m in mock.messages("72"))
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        await page.goto(str(h.http.base_url) + "#connection")
        button = lambda name: page.get_by_role("button", name=name, exact=True)
        await button(tr["connection"]["connect"]).click()
        await button(tr["analysis"]["choose_chat"]).click(timeout=20_000)
        await button(tr["conversations"]["discover"]).click()
        await page.get_by_role("searchbox").fill("çağrı")
        await button("Seç: Çağrı Işık").click(timeout=20_000)
        await button(tr["conversations"]["go_analysis"]).click(timeout=20_000)
        await button(tr["analysis"]["start"]).click()
        await button(tr["analysis"]["go_cleanup"]).click(timeout=20_000)

        await expect(page.get_by_role("radio").first).to_be_checked()  # dry run is the default
        await button("EN").click()
        await page.get_by_role("radio").nth(1).check()
        await button(en["cleanup"]["start_real"]).click()
        dialog = page.get_by_role("dialog")
        go = dialog.get_by_role("button", name=en["cleanup"]["start_real"])
        await expect(dialog).to_contain_text("Çağrı Işık")
        await expect(go).to_be_disabled()
        await dialog.get_by_role("textbox").fill(str(total + 1))
        await expect(go).to_be_disabled()
        await dialog.get_by_role("textbox").fill(str(total))
        await go.click()
        await expect(page.get_by_text(en["cleanup"]["nothing"])).to_be_visible(timeout=30_000)
        assert len(mock.unsent) == total
        await page.reload()
        await expect(page.get_by_role("heading", level=1)).to_have_text(en["cleanup"]["title"])
        for name in ("overview", "connection", "conversations", "analysis", "logs", "settings"):
            await page.goto(str(h.http.base_url) + f"#{name}")
            await expect(page.get_by_role("heading", level=1)).to_be_visible()
            text = await page.locator("body").inner_text()
            leaks = [s for s in (tr["nav"]["settings"], tr["nav"]["cleanup"], tr["stats"]["skipped"]) if s in text]
            assert not leaks, (name, leaks)
        assert errors == []
        await browser.close()
