"""Build a local HTML contact sheet from the synthetic Playwright captures."""
from html import escape
from pathlib import Path

out = Path("artifacts/company-audit")
pages = ["login","register","dashboard","desk","performance","commercial","requests","quotations","inbox",
         "drafts","suppliers","comparison","archived","settings","notifications","demo","account"]
names = {"desk":"Approvals","commercial":"Offers & RFQs","performance":"Supplier history","account":"Company setup",
         "requests":"Freight requests","inbox":"Mailbox","register":"Registration"}
images = {path.stem for path in out.glob("*.png")}
cards = []
for page in pages:
    group = [f"{w}-{page}" if w != 1440 or page not in ("login","register") else page for w in (1440,820,390)]
    assert set(group) <= images
    images.difference_update(group)
    cards.append((names.get(page, page.title()), list(zip(group, ("Desktop · 1440","Tablet · 820","Mobile · 390")))))
cards.append(("Workflow details and languages", [(key, key.replace("-", " ").title()) for key in sorted(images)]))
with (out / "index.html").open("w", encoding="utf-8") as file:
    file.write("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Freight AI Agent · Pilot review</title>
<style>body{font:16px system-ui;background:#f6f6fb;color:#26243b;margin:4% auto;padding:0 3%;max-width:1280px}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr));gap:18px}
a{display:grid;gap:10px;padding:15px;background:white;border-radius:16px;color:#582ba7;text-decoration:none}
a:hover,a:focus-visible{outline:2px solid #693bdc}img{width:100%;height:260px;object-fit:contain;object-position:top}h2{margin-top:40px}</style>
<h1>Freight AI Agent · Pilot review</h1><p>14 December 2026 · Chromium · Fictional data and isolated model stub. Select a capture to inspect the full page.</p>""")
    for title, group in cards:
        file.write(f"<h2>{escape(title)}</h2><section>")
        for key,label in group:
            path = escape(key + ".png")
            file.write(f'<a href="{path}">{escape(label)}<img loading="lazy" src="{path}" alt="{escape(title+" "+label)}"></a>')
        file.write("</section>")
    file.write("</html>")
