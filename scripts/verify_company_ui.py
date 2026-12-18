"""Capture the fictional company journey. No network model or Gmail credentials."""
from datetime import date, timedelta
from pathlib import Path
from tempfile import mkdtemp

from playwright.sync_api import sync_playwright

import verify_company_restart as runner

OUT = Path("artifacts/company-audit")
BASE = runner.BASE
OUT.mkdir(parents=True, exist_ok=True)


def capture(page, key):
    page.wait_for_timeout(340)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), key
    page.screenshot(path=OUT/f"{key}.png",full_page=True, animations="disabled")
    if page.locator("#view").count():
        assert not page.locator("#view .note.bad").count(), page.locator("#view").inner_text()[:150]
    print(key, page.evaluate("document.documentElement.scrollWidth-innerWidth"),page.locator("body").inner_text()[-135:].replace("\n"," "))


def exercise(page):
    page.set_default_timeout(8000)
    page.on("pageerror", lambda exc: print("pageerror",exc))
    page.on("response",lambda r: print("HTTP",r.status,r.url.split("?")[0]) if r.status>=400 else None)
    for lang in ("az","ru"):
        page.goto(BASE+"/company?lang="+lang)
        page.locator("#company-login").wait_for()
        assert page.locator("html").get_attribute("lang")==lang
        capture(page,lang+"-login")
    page.goto(BASE+"/company")
    page.locator("#company-login").wait_for()
    capture(page,"login")
    for width in (390,820):
        page.set_viewport_size({"width":width,"height":900})
        capture(page,f"{width}-login")
    page.set_viewport_size({"width":1440,"height":960})
    page.get_by_role("link", name="Create workspace").click()
    page.locator("#company-register").wait_for()
    capture(page,"register")
    for width in (390,820):
        page.set_viewport_size({"width":width,"height":900})
        capture(page,f"{width}-register")
    page.set_viewport_size({"width":1440,"height":960})
    for field, value in {"name":"Caspian Freight","administrator":"Synthetic Owner","email":"demo@example.test","password":runner.PASSWORD}.items():
        page.locator(f'#company-register [name={field}]').fill(value)
    page.locator("#company-business_type").select_option("both")
    page.get_by_role("button",name="Continue",exact=True).click()
    page.locator("#company-setup").wait_for()
    capture(page,"onboarding")
    page.get_by_role("button",name="Finish setup").click()
    page.wait_for_url("**/app")
    page.locator("#nav .active").first.wait_for(state="attached")
    assert page.locator("#nav a.active").count()==1
    suppliers = "supplier_id,name,email,origin,destination,mode,status\n"
    for label in ("Aster","Boreal","Cedar"):
        suppliers += f"{label},{label} Forwarding,rates@{label.lower()}.example.test,Baku,Hamburg,ocean,approved\n"
    def post(path, data):
        return runner.checked(page.request.post(BASE+"/api/"+path, data=data))
    runner.checked(page.request.post(BASE+"/api/company/imports/suppliers?apply=true", multipart={"file":{
        "name":"suppliers.csv", "mimeType":"text/csv","buffer":suppliers.encode()}}))
    post("company/commercial/rfq",dict(reference="BAK-009",origin="Baku",destination="Hamburg",cargo="General cargo",mode="Ocean",quantity="1 container"))
    for n,label in enumerate(("Aster","Boreal","Cedar","Dune")):
        quote=(f"Supplier Name: {label} Forwarding\nQuotation Reference: {label}-001\nRFQ: BAK-009\n"
          "Origin City: Baku\nOrigin Country: Azerbaijan\nDestination City: Hamburg\nDestination Country: Germany\n"
          f"Transport Mode: Ocean\nCargo Type: General cargo\nQuoted Price: {2400+n*50}\nCurrency: USD\n"
          "Pricing Basis: per 40HC container\nDelivery Time: 12 days\nAdditional Charges: None\n"
          "Equipment Type: 40HC\nFuel Type: Marine\nFuel Surcharge: None\n"
          f"Quotation Valid Until: {date.today()+timedelta(days=30)}\nPayment Terms: Net 30\n")
        file = {"name":label+".txt","mimeType":"text/plain","buffer":quote.encode()}
        source=runner.checked(page.request.post(BASE+"/api/documents",multipart={"files":file}))["results"][0]["intake_id"]
        item=post(f"supplier-quotations/{source}/process",{})["proposals"][0]
        if n<3:
            for action in ("approve","import"):
                post(f"destination-proposals/{item['id']}/{action}",{})
    for width,height in [(1440,960),(820,1000),(390,844)]:
        page.set_viewport_size({"width":width,"height":height})
        for key in ("dashboard","desk","performance","commercial","requests","quotations","inbox","drafts","suppliers","comparison","archived","settings","notifications"):
            page.goto(BASE+"/app#/"+("" if key=="dashboard" else key))
            if key=="dashboard": page.reload()
            page.wait_for_timeout(140)
            capture(page,f"{width}-{key}")
            if key == "dashboard":
                page.locator("#activity-deadlines .op-deadlines article").first.wait_for()
                page.locator("[data-filters]").click()
                page.locator("#op-filters select").first.select_option("7")
                assert not page.locator(".op-deadlines article").count()
                page.locator("#op-filters select").first.select_option("all")
                page.locator("[data-filters]").click()
            if key == "requests":
                page.locator("#request-create button[type=submit]").click()
                assert page.locator("#request-create [aria-invalid=true]").count() == 3
                with page.expect_download() as download:
                    page.locator("[data-export]").click()
                assert "BAK-009" in download.value.path().read_text()
        page.goto(BASE+"/demo")
        capture(page,f"{width}-demo")
        page.goto(BASE+"/app#/settings")
        assert not page.locator("#company-workspace-link").count()
        page.locator('#view a[href="#/settings/workspace"]').click()
        page.locator("#company-setup").wait_for()
        assert page.locator("#import-suppliers").count() == page.locator("#import-requirements").count() == 1
        capture(page,f"{width}-account")
    page.set_viewport_size({"width":1440,"height":960})
    for lang,text in (("az","Təsdiqlər"),("ru","Согласования")):
        page.goto(BASE+"/app?lang="+lang+"#/desk")
        page.get_by_role("heading",name=text,exact=True).wait_for()
        capture(page,lang+"-desk")
    page.goto(BASE+"/app#/desk")
    page.locator('#view a[href^="#/commercial?draft="]').first.click()
    page.locator("#view details[open] textarea").wait_for()
    page.goto(BASE+"/app#/desk")
    page.get_by_role("button",name="Approve record").click()
    page.get_by_role("button",name="Import record").click()
    page.get_by_text("No quotation checks pending.").wait_for()
    page.goto(BASE+"/app#/performance")
    page.locator("#view summary").first.click()
    capture(page,"history-detail")
    page.goto(BASE+"/app#/commercial")
    form = page.locator("#offer")
    for name,value in dict(recipient="buyer@example.test",value="20",valid_until=str(date.today()+timedelta(days=2)),terms="Net 30").items():
        form.locator(f"[name={name}]").fill(value)
    form.get_by_role("button").click()
    page.get_by_text("Download customer PDF").first.wait_for(state="attached")
    page.locator("#view details").first.locator("summary").click()
    capture(page,"customer")
    with page.expect_download() as pdf:
        page.get_by_text("Download customer PDF",exact=True).first.click()
    assert pdf.value.path().read_bytes().startswith(b"%PDF")
    page.locator("[data-document]").first.locator('[value="approve"]').click()
    page.locator('[value="simulate"]').wait_for(state="attached")
    page.locator("#view details").first.locator("summary").click()
    page.locator('[value="simulate"]').click()
    page.get_by_text("Simulated locally. No email was sent.").wait_for()
    page.goto(BASE+"/app#/quotations")
    page.locator('#view a[href^="#/proposals/"]:visible').first.click()
    page.wait_for_timeout(450)
    capture(page,"quotation-detail")
    page.locator("#open-assistant").click()
    capture(page,"assistant")
    page.goto(BASE+"/demo")
    page.get_by_text("Request archive", exact=True).click()
    archive = page.locator("#demo-archive")
    archive.locator("select").select_option("DEMO-H021")
    archive.get_by_text("Awaiting clarification", exact=True).first.wait_for()
    capture(page, "archive-case")
    page.goto(BASE+"/demo")
    for step in ("approve","send","reply"):
        page.locator(f"[data-action={step}]").click()
    page.locator("#demo-selection select").select_option("C")
    page.locator("#demo-selection button").click()
    page.locator("#demo-pricing").wait_for(state="attached")
    capture(page,"demo-complete")
    page.get_by_text("Preview customer offer").click()
    page.locator("#demo-pricing button").click()
    page.locator("#demo-price-preview").get_by_text("DEMO-OFFER-001",exact=False).wait_for()
    page.locator("[data-action=reset]").click()
    page.locator("[data-action=approve]").wait_for()


if __name__ == "__main__":
    server=runner.start(Path(mkdtemp(prefix="company-ui-")))
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            exercise(browser.new_page(viewport={"width":1440,"height":960}))
            browser.close()
    finally:
        runner.stop(server)
