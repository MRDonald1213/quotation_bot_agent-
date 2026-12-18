"""Regression checks for list query counts, asset revalidation and private responses."""
from fastapi.responses import Response
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from freight_agent.api.app import create_app
from freight_agent.config import Settings
from freight_agent.db.models import Base, CarrierRow, IntakeItemRow, QuotationRow
from freight_agent.services.quotation_naming import names_for_intakes


def test_display_labels_are_batched_and_omit_bodies():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(IntakeItemRow(
            id=str(i), original_filename=f"{i}.pdf" if i else "gmail-1234-body.txt",
            sender="Freight Desk <desk@example.test>", source_type="email", stored_path="hidden",
            raw_text="Document", file_size_bytes=8, content_sha256=str(i), created_at="2026-01-01",
            classification_status="pending", processing_status="pending",
        ) for i in range(501))
        session.add(CarrierRow(id="c", name="Ocean Service"))
        session.add(QuotationRow(id="q", carrier_id="c", intake_item_id="1", shipment_id="s",
                                 origin="Tokyo", destination="Baku", comparison_status="pending",
                                 created_at="2026-01-01", updated_at="2026-01-01"))
        session.commit()
        sql = []
        event.listen(engine, "before_cursor_execute", lambda conn, cur, stmt, *args: sql.append(stmt))
        assert names_for_intakes(session, []) == {}
        assert not sql
        names = names_for_intakes(session, (str(i) for i in range(501)))
        assert len(sql) == 2
        assert all("raw_text" not in stmt and "details_json" not in stmt for stmt in sql)
        assert len(names) == 501
        assert names["0"] == "Freight Desk — received 2026-01-01"
        assert names["1"] == "Ocean Service — Tokyo to Baku"
        assert names["500"] == "Freight Desk"


def test_browser_cache_and_private_json(tmp_path):
    settings = Settings(_env_file=None, COMPANY_PILOT_ENABLED=False, DEMO_LOGIN_ENABLED=False,
                        LEGACY_AUTH_REQUIRED=False, PUBLIC_DEMO_MODE=False, GMAIL_BACKGROUND_ENABLED=False,
                        DATABASE_URL=f"sqlite:///{tmp_path}/app.db", WORKSPACE_DIR=tmp_path)
    app = create_app(settings)

    @app.get("/api/test-path")
    def hidden():
        return {"data": ["/app/data/companies/example/workspace.db"]}

    @app.get("/api/test-malformed")
    def malformed():
        return Response(b"invalid /app/data/file", media_type="application/json")

    client = TestClient(app)
    asset = "/static/app.js"
    plain = client.get(asset, headers={"accept-encoding": "identity"})
    compressed = client.get(asset, headers={"accept-encoding": "gzip"})
    assert plain.content == compressed.content
    assert compressed.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in compressed.headers["vary"].lower()
    assert compressed.headers["cache-control"] == "private, no-cache"
    fresh = client.get(asset, headers={"if-none-match": compressed.headers["etag"]})
    assert fresh.status_code == 304 and not fresh.content
    assert client.get(asset, headers={"if-none-match": '"old"'}).status_code == 200
    part = client.get(asset, headers={"range": "bytes=0-12"})
    assert part.status_code == 206 and part.content == plain.content[:13]
    assert "content-encoding" not in part.headers
    safe = client.get("/api/test-path")
    assert safe.json() == {"data": ["[local path hidden]"]}
    assert safe.headers["cache-control"] == "no-store"
    assert "content-encoding" not in safe.headers
    broken = client.get("/api/test-malformed")
    assert broken.status_code == 500 and "/app/data" not in broken.text


def test_inbox_query_count_is_independent_of_message_count(monkeypatch):
    from freight_agent.db.models import GmailMessageRow
    from freight_agent.services import gmail_sync

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for i in range(100):
            session.add(GmailMessageRow(
                id=str(i), gmail_message_id=f"gmail-{i}", account_id="mailbox", sender="Desk <desk@example.test>",
                subject=f"Offer {i}", classification="NEW_QUOTATION", processing_status="processed",
                source_hash=str(i), created_at=f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}",
            ))
            session.add(IntakeItemRow(
                id=str(i), gmail_message_id=str(i), original_filename=f"{i}.pdf", source_type="email",
                stored_path="file", content_sha256=str(i), raw_text="Quotation", file_size_bytes=9,
                classification_status="relevant", processing_status="processed", created_at="2026-01-01",
            ))
        session.commit()
    monkeypatch.setattr(gmail_sync, "get_session", lambda _: Session(engine))
    queries = []
    event.listen(engine, "before_cursor_execute", lambda conn, cur, stmt, *args: queries.append(stmt))
    settings = Settings(_env_file=None)
    assert gmail_sync.gmail_inbox(settings, limit=1)[0]["name"] == "99.pdf"
    single_count = len(queries)
    queries.clear()
    messages = gmail_sync.gmail_inbox(settings)
    assert len(messages) == 100 and messages[-1]["name"] == "0.pdf"
    assert len(queries) == single_count <= 6
