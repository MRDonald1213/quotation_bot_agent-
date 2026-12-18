"""Browser contract exercise. Only isolated local sessions and intercepted mail responses."""
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright
import verify_company_restart as runner
from time import sleep

OUT=Path('artifacts/redesign/after')
OUT.mkdir(exist_ok=True,parents=True)
BASE=runner.BASE

def exercise(page):
    page.set_default_timeout(5000)
    runner.register(page,"Aster Freight","owner@example.test")
    page.get_by_role("button",name="Finish setup").click()
    page.wait_for_url("**/app")
    draft=dict(id="local",recipient="rates@aster.example.test",cc="",subject="Re: Baku to Hamburg · RFQ 338",
               body="Please confirm destination handling per 40HC container.",can_review=True,
               status="approved",revision="rev1",gmail_thread_id="one",updated_at="2026-12-14T07:30:00Z")
    discarded=[]
    enabled=False
    attempts=[]
    def respond(route):
        url=route.request.url
        if url.endswith("/gmail/status"):
            result=dict(send_enabled=enabled,automatic_status="running",accounts=[dict(id="mail",email="purchasing@example.test",status="connected")],
                        queue={"queued":0},last_successful_sync_at="2026-12-14T07:31:00Z")
        elif url.endswith("/gmail/inbox"):
            result=[dict(id="in",sender=draft["recipient"],subject=draft["subject"],gmail_thread_id="one",
                         classification="NEW_QUOTATION",body_preview="USD 2350",sent_at="2026-12-14T07:00:00Z")]
            if discarded and discarded[0]["gmail_thread_id"]=="two":
                result.append(dict(result[0],id="older",gmail_thread_id="two",processing_status="rejected"))
        elif url.endswith("/supplier-email-drafts"):
            result=[draft,*discarded]
        elif url.endswith("/local/send"):
            assert route.request.post_data_json["password"]=="fictional-password"
            attempts.append(1)
            sleep(.7)
            draft.update(status="sent",sent_at="2026-12-14T07:35:00Z",sent_message_id="fictional-receipt")
            result=draft
        elif url.endswith("/local"):
            result=draft
        else:
            return route.abort()
        route.fulfill(json=result)
    page.route("**/api/gmail/**",respond)
    page.route("**/api/supplier-email-drafts**",respond)
    page.route("**/api/session", lambda route:route.fulfill(json=dict(authenticated=True,company="Aster Freight",
            role="admin",company_pilot=True,can_review_email=True,company_gmail_enabled=True,
            gmail_send_enabled=True,timezone="Asia/Baku")))
    def shot(name):
        page.screenshot(path=OUT/(name+".png"),animations="disabled")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.goto(BASE+"/app#/inbox")
    page.reload()
    page.locator("[data-thread]").wait_for()
    assert "Read-only" in page.locator("#mail-health").inner_text()
    assert "Auto-sync on" in page.locator("#mail-health").inner_text()
    shot("read-only")
    page.locator("#compose-mail").click()
    shot("composer")
    page.keyboard.press("Escape")
    enabled=True
    page.goto(BASE+"/app#/email-draft/local")
    page.locator("#email-confirmation").wait_for()
    shot("approved")
    page.locator("#email-confirmation").fill("fictional-password")
    page.locator("#email-send").evaluate("b=>{b.click();b.click()}")
    page.locator("#send-state .loading").wait_for()
    shot("sending")
    page.get_by_text("Gmail ID",exact=False).wait_for()
    assert len(attempts)==1
    page.reload()
    page.get_by_text("Gmail ID",exact=False).wait_for()
    shot("confirmed")
    discarded.append(dict(draft, id="old", status="cancelled", gmail_thread_id="two",
                          sent_at=None, sent_message_id=None, can_review=False))
    page.goto(BASE+"/app#/inbox")
    page.locator("[data-thread]").first.wait_for()
    rows=page.locator("#mail-results tbody tr")
    assert rows.count()==1, rows.all_inner_texts()
    assert "Awaiting reply" in rows.inner_text() and "Sent via Gmail" in rows.inner_text()
    page.locator("#mail-tabs button").filter(has_text="Discarded").click()
    assert "Draft discarded" in rows.inner_text() and "Sent via Gmail" not in rows.inner_text()
    page.locator("#mail-tabs button").filter(has_text="All").click()
    discarded[0].update(gmail_thread_id="one",updated_at="2026-12-14T07:40:00Z")
    page.reload()
    page.locator("[data-thread]").wait_for()
    assert "Sent via Gmail" in rows.inner_text() and "discarded" not in rows.inner_text()
    page.locator("[data-thread]").click()
    assert "Draft discarded" in page.locator("dialog[open]").inner_text()
    page.keyboard.press("Escape")
    discarded.clear()
    draft.update(resolution_status="solved")
    page.reload()
    page.goto(BASE+"/app#/inbox")
    page.locator("[data-thread]").click()
    assert "Sent via Gmail" in page.locator("dialog[open]").inner_text()
    shot("thread")
    page.keyboard.press("Escape")
    shot("sent-list")
    page.set_viewport_size({"width":390,"height":844})
    shot("mobile-mail")
    draft.update(sent_at=None,sent_message_id=None,resolution_status=None)
    for state in ("send_failed","pending_confirmation"):
        draft.update(status=state)
        page.goto(BASE+"/app#/email-draft/local")
        page.reload()
        page.locator("#send-state").wait_for()
        assert not page.locator("#email-send").count()
        shot(state)
    draft.update(status="draft")
    page.goto(BASE+"/app#/quotations")
    tabs=page.locator(".quote-filter-tabs")
    tabs.wait_for()
    for width in (1280,390):
        page.set_viewport_size({"width":width,"height":850})
        tabs.locator('[data-quote-filter="attention"]').click()
        page.mouse.move(0,0)
        page.wait_for_timeout(300)
        assert tabs.evaluate("el=>el.scrollWidth<=el.clientWidth")
        assert tabs.locator('[aria-selected="true"]').evaluate("el=>getComputedStyle(el).color")=="rgb(82, 36, 158)"
        tabs.screenshot(path=OUT/f"filters-{width}.png")
        panel = page.locator(".action-summary")
        title = panel.locator("summary")
        panel.screenshot(path=OUT/f"actions-closed-{width}.png")
        title.click()
        page.wait_for_timeout(350)
        panel.screenshot(path=OUT/f"actions-open-{width}.png")
        assert panel.locator(".attention-copy").first.evaluate("""el=>{
            const label=el.querySelector("strong"), hint=el.querySelector("small");
            return getComputedStyle(label).color===getComputedStyle(hint).color &&
              hint.getBoundingClientRect().top>label.getBoundingClientRect().bottom &&
              el.scrollWidth<=el.clientWidth;
        }""")
        title.click()
        page.wait_for_timeout(350)
    print("Mocked mail UI checks passed.")

if __name__=="__main__":
    with TemporaryDirectory() as tmp:
        server=runner.start(Path(tmp))
        try:
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch()
                exercise(browser.new_page(viewport={"width":1440,"height":900}))
                browser.close()
        finally:
            runner.stop(server)
