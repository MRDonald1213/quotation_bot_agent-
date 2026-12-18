"""Explicit opt-in smoke check of the configured provider, fictional records only."""
import os
import secrets
from pathlib import Path
from datetime import date, timedelta
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from freight_agent.config import Settings
from freight_agent.api.app import create_app


def exercise(root: Path):
    settings = Settings().model_copy(update=dict(
        company_pilot_enabled=True, company_pilot_dir=root/"companies", workspace_dir=root/"workspace",
        database_url=f"sqlite:///{root/'test.db'}", gmail_background_enabled=False, company_gmail_enabled=False,
        company_gmail_background_enabled=False, enable_gmail_send=False, llm_timeout_seconds=35, llm_max_retries=1,
        google_oauth_credentials_path="", google_oauth_token_path=str(root/"unused.json")))
    assert settings.active_llm_provider == "openai_compatible"
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/company/register",json=dict(name="Fictional Forwarder",administrator="Test Owner",
            email="fictional@example.test",password=secrets.token_urlsafe(24),business_type="both",currency="USD",
            country="Azerbaijan",timezone="Asia/Baku",language="en")).is_success
        path="/api/company/commercial"
        res = client.post(path+"/extract",json={"text":"Please quote Ocean freight from Baku to Hamburg for 1 container of General cargo."})
        assert res.is_success
        fields = res.json()
        print("RFQ",fields,flush=True)
        suppliers="supplier_id,name,email,origin,destination,mode,status\n"
        for name in ("Aster","Boreal","Cedar"):
            suppliers+=f"{name},{name} Forwarding,rates@{name.lower()}.example.test,Baku,Hamburg,Ocean,approved\n"
        assert client.post("/api/company/imports/suppliers?apply=true",files={"file":("suppliers.csv",suppliers)}).is_success
        result=client.post(path+"/rfq",json=dict(reference="TEST-2026",origin="Baku",destination="Hamburg",
            mode="Ocean",quantity="1 container",cargo="General cargo"))
        assert len(result.json()["drafts"])==3
        print("RFQ generation",result.json()["drafts"][0]["generation"])
        for n,name in enumerate(("Aster","Boreal","Cedar")):
            text=(f"Supplier Name: {name} Forwarding\nQuotation Reference: {name}-001\nRFQ: TEST-2026\n"
                "Origin City: Baku\nOrigin Country: Azerbaijan\nDestination City: Hamburg\nDestination Country: Germany\n"
                f"Transport Mode: Ocean\nCargo Type: General cargo\nQuoted Price: {[2400,2450,2150][n]}\nCurrency: USD\n"
                "Pricing Basis: per 40HC container\nDelivery Time: 12 days\nEquipment Type: 40HC\nFuel Type: Marine\n"
                f"Quotation Valid Until: {date.today()+timedelta(days=40)}\nPayment Terms: Net 30\n"
                "Fuel Surcharge: None\n"+("Additional Charges: None\n" if n<2 else ""))
            intake=client.post("/api/documents",files={"files":(name+".txt",text)}).json()["results"][0]["intake_id"]
            p=client.post(f"/api/supplier-quotations/{intake}/process").json()["proposals"][0]
            print(name,p["status"],p.get("missing"),p.get("issues"),flush=True)
            if p["status"]=="ready_for_approval":
                for action in ("approve","import"):
                    assert client.post(f"/api/destination-proposals/{p['id']}/{action}").is_success
            else:
                assert n==2
            day=p["values"]["Quotation_Received_Date"]
        report=client.get(f"/api/comparison/supplier-master?arrival_date={day}").json()
        print("Comparison",[(q["Supplier_Name"],q["confirmed_total"]) for q in report["quotes"]],flush=True)
        assert len(report["groups"]) == 1
        assert all(q["confirmed_total"] is None for q in report["quotes"] if q["Supplier_Name"]=="Cedar Forwarding")
        print("Briefing",client.get(f"/api/comparison/daily/briefing?arrival_date={day}").json().get("source"))


if __name__=="__main__":
    if os.getenv("RUN_SYNTHETIC_MODEL")!="yes":
        raise SystemExit("Set RUN_SYNTHETIC_MODEL=yes to use the configured provider for fictional documents.")
    with TemporaryDirectory() as folder:
        exercise(Path(folder))
