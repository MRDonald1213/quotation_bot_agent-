"""Mobile walkthrough, including long labels and the independent archive."""
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

import verify_company_restart as runner


def verify(page):
    out = Path("artifacts/company-audit")
    out.mkdir(exist_ok=True, parents=True)
    for language in ("ru", "az", "en"):
        page.goto(runner.BASE + "/demo?lang=" + language)
        page.locator("#demo-view [data-action=approve]").wait_for()
        steps = page.locator(".steps .step")
        assert steps.count() == 5
        assert steps.evaluate_all("items => items.every(el=>el.scrollWidth <= el.clientWidth+1)"), language
        page.locator("#archive-toggle summary").click()
        page.locator("#demo-archive select").select_option("DEMO-H021")
        page.locator("#demo-archive article").last.wait_for()
        assert page.locator("#demo-archive article").count() == 4
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.wait_for_timeout(400)
        page.screenshot(path=out/f"{language}-archive-mobile.png", full_page=True, animations="disabled")
        for step in ("approve","send","reply"):
            page.locator(f"[data-action={step}]").click()
        page.locator("#demo-selection select").select_option("C")
        page.locator("#demo-selection button").click()
        page.locator("#demo-pricing").wait_for(state="attached")
        for ext in ("pdf", "xlsx"):
            with page.expect_download() as download:
                page.locator(f'a[href$="/export/{ext}"]').click()
            assert download.value.path().stat().st_size > 1000
        page.locator("[data-action=reset]").click()
        page.locator("[data-action=approve]").wait_for()
        print(language, "passed")


if __name__ == "__main__":
    with TemporaryDirectory() as folder, sync_playwright() as playwright:
        server = runner.start(Path(folder))
        try:
            browser = playwright.chromium.launch()
            verify(browser.new_page(viewport={"width":390, "height":844}))
            browser.close()
        finally:
            runner.stop(server)
