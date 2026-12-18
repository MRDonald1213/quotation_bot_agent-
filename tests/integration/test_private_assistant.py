import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from freight_agent.api.app import create_app
from freight_agent.db.engine import get_session
from freight_agent.db.migrations import init_schema
from freight_agent.services import conversation as chat


@pytest.fixture
def ui(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def ask(ui, text, **extra):
    res = ui.post("/api/assistant/ask", json={"question": text, **extra})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.parametrize(
    "text,link,lang",
    [
        ("Открой сравнение", "#/comparison", "ru"),
        ("Qaralamaları aç", "#/drafts", "az"),
        ("Open settings", "#/settings", "en"),
        ("Перейди во входящие", "#/inbox", "ru"),
        ("Open supplier history", "#/performance", "en"),
    ],
)
def test_navigation(ui, text, link, lang):
    r = ask(ui, text)
    if link == "#/performance":
        assert not r.get("open")
    else:
        assert r["open"] and r["link"] == link and r["language"] == lang


def test_help_and_guardrails(ui, fake_llm):
    assert "Импорт" in ask(ui, "Что делает кнопка Импорт?")["answer"]
    assert not ask(ui, "Как работает эта страница?", page="#/drafts").get("open")
    for text in ("бля открой почту", "18+ тема", "write porn", "sikdir", "fuck this"):
        blocked = ask(ui, text)
        assert blocked["topic"] == "blocked" and not blocked["answer"]
    assert (
        ui.post(
            "/api/assistant/ask", json={"question": "hi", "image": "photo"}
        ).status_code
        == 422
    )
    assert not fake_llm.prompts
    assert len(ui.get("/api/assistant/history").json()["turns"]) == 2


def test_mail_reply(ui, monkeypatch, fake_llm):
    rows = [
        dict(
            id="1",
            sender="Carrier <rates@example.test>",
            subject="MGC",
            body_preview="Hi.\nRate updated.\nDue Friday.",
        ),
        dict(id="2", sender="other@example.test", subject="Other"),
    ]
    monkeypatch.setattr(chat, "messages", lambda s: rows)
    fake_llm.responses["WORKSPACE_HIGHLIGHTS"] = {"sentences": [2, 1]}
    r = ask(ui, "О чём последнее письмо?")
    assert "Due Friday." in r["answer"] and "Other" not in r["answer"]
    fake_llm.responses["WORKSPACE_LETTER"] = {
        "subject": "Уточнение",
        "body": "Здравствуйте! Уточните срок доставки.",
    }
    r = ask(ui, "Ответь ему и уточни срок доставки")
    assert (
        r["draft"]["recipient"] == "rates@example.test"
        and r["draft"]["subject"] == "Re: MGC"
    )
    assert "не отправлено" in r["answer"]
    assert not ask(ui, "Напиши a@example.test и b@example.test: уточните срок")[
        "draft"
    ]["recipient"]
    assert "Due Friday" not in fake_llm.prompts[-1]


def test_malformed_letter_fallback(ui, fake_llm):
    fake_llm.responses["WORKSPACE_LETTER"] = {"subject": "hi", "body": "USD 1337"}
    r = ask(ui, "Send to a@example.test: Please clarify transit time.")
    assert "1337" not in r["draft"]["body"]
    assert r["draft"]["recipient"] == "a@example.test" and not r.get("open")


def test_confirmed_only(ui, monkeypatch):
    monkeypatch.setattr(
        chat,
        "compare_supplier_master_quotes",
        lambda *a: {
            "groups": [
                {
                    "route": "Baku → Berlin",
                    "currency": "EUR",
                    "pricing_basis": "per trip",
                    "recommended_quote_id": "1",
                    "quotes": [
                        {
                            "Supplier_Name": "A1",
                            "Quotation_ID": "1",
                            "confirmed_total": "123",
                            "Quotation_Reference": "RF1",
                        },
                        {
                            "Supplier_Name": "B2",
                            "Quotation_ID": "2",
                            "confirmed_total": None,
                        },
                    ],
                }
            ]
        },
    )
    for q in ("Hansı təklifi seçim?", "Что выгоднее?", "Which is best to choose?"):
        r = ask(ui, q)
        assert "A1" in r["answer"] and "123 EUR" in r["answer"] and "B2" in r["answer"]


def test_retention_and_clear(settings, ui):
    for i in range(51):
        chat.save(settings, "local", str(i), {"answer": "ok"})
    chat.save(settings, "other", "private", {"answer": "other"})
    turns = ui.get("/api/assistant/history").json()["turns"]
    assert len(turns) == 50 and turns[0]["question"] == "1"
    assert ui.post("/api/assistant/clear").is_success
    assert not chat.history(settings, "local") and chat.history(settings, "other")
    assert chat.history(settings, None) == []


def test_additive_upgrade(settings):
    with get_session(settings) as session:
        session.execute(text("DROP TABLE assistant_turns"))
        session.execute(text("DELETE FROM schema_version WHERE version=17"))
        session.commit()
        assert init_schema(session) == ["v17"]
        assert inspect(session.connection()).has_table("assistant_turns")
        assert init_schema(session) == []


def test_flexible_navigation(ui, fake_llm):
    assert ask(ui, "Məni poçt qutusuna apar")["link"] == "#/inbox"
    assert ask(ui, "Show me my drafts")["link"] == "#/drafts"
    assert not ask(ui, "Как открыть сравнение?").get("open")
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "navigate",
        "page": "settings",
        "language": "en",
    }
    assert ask(ui, "Bring up my preferences please")["link"] == "#/settings"
    assert not ask(ui, "Don't open settings").get("open")
    fake_llm.responses["WORKSPACE_INTENT"]["page"] = "https://example.org"
    assert not ask(ui, "Jump to that URL").get("open")


@pytest.mark.parametrize(
    "question",
    [
        "Мне нужно сравнить все те заявки что мы получили овтеди меня в эту секцию на сайте",
        "Хочу сравнить заявки, отведи меня туда",
        "Покажи мне раздел сравнения всех полученных ставок",
        "Открой сравнение по MGC-209",
        "I need to compare all received quotes, take me there",
        "Təklifləri müqayisə etmək istəyirəm, məni həmin bölməyə apar",
    ],
)
def test_visit_comparison_even_when_empty(ui, fake_llm, question):
    answer = ask(ui, question)
    assert answer.get("open") and answer["link"] == "#/comparison"
    assert not fake_llm.prompts


@pytest.mark.parametrize(
    "question",
    [
        "Сравни все полученные заявки",
        "Не отводи меня в раздел сравнения, сравни здесь",
        "Как перейти в раздел сравнения?",
        "Как мне открыть сравнение?",
        "Не открывай сравнение",
        "Compare these offers without opening the comparison page",
    ],
)
def test_comparison_in_chat_stays_in_chat(ui, question):
    assert not ask(ui, question).get("open")


def test_email_followup_uses_model_and_no_mailbox(ui, fake_llm, monkeypatch):
    monkeypatch.setattr(
        chat, "messages", lambda s: pytest.fail("unexpected inbox read")
    )
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "clarify",
        "language": "ru",
        "answer": "Кому и о чём написать?",
    }
    result = ask(ui, "можешь написать письмо?")
    assert result["answer"] == "Кому и о чём написать?" and "draft" not in result
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "write",
        "language": "ru",
        "letter": {
            "subject": "Запрос ставки",
            "body": "Добрый день! Сколько стоит перевозка из Баку в Сумгаит?",
        },
    }
    result = ask(
        ui,
        "rates@example.test, хочу написать в письме запрос о перевозке груза из Баку в Сумгаит",
    )
    assert result["draft"]["recipient"] == "rates@example.test"
    assert "Сумгаит" in result["draft"]["body"]
    assert "можешь написать письмо?" in fake_llm.prompts[-1]
    assert "rates@example.test" not in fake_llm.prompts[-1]


@pytest.mark.parametrize(
    "question",
    [
        "можешь написать письмо?",
        "а ты сам можешь написать?",
        "Can you write an email?",
        "Məktub yaza bilərsən?",
    ],
)
def test_capability_without_model(ui, question):
    result = ask(ui, question)
    assert result["topic"] == "clarify" and "draft" not in result


def test_model_answers_general_questions(ui, fake_llm):
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "chat",
        "language": "en",
        "answer": "A fuel surcharge covers fuel price changes.",
    }
    assert (
        ask(ui, "What is a fuel surcharge?")["answer"]
        == "A fuel surcharge covers fuel price changes."
    )


def test_explain_unlinked_imports(settings, monkeypatch):
    rows = [
        dict(Quotation_Reference=f"REF-{i}", Transport_Mode="Air") for i in range(3)
    ]
    monkeypatch.setattr(
        chat, "compare_supplier_master_quotes", lambda *_: dict(groups=[], quotes=rows)
    )
    answer = chat.recommend(
        settings.model_copy(update={"company_scope": "acme"}), "compare", 0
    )["answer"]
    assert "3" in answer and "REF-2" in answer and "None is linked" in answer


def test_outage_does_not_replace_context_or_show_mail(ui, fake_llm, monkeypatch):
    monkeypatch.setattr(chat, "messages", lambda *_: pytest.fail("unrequested inbox read"))
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "chat", "language": "ru", "answer": "Срок поставки согласован.",
    }
    ask(ui, "Срок поставки согласован?")
    fake_llm.responses["WORKSPACE_INTENT"] = {"intent": "chat", "language": "ru", "answer": "  "}
    assert ask(ui, "Какие правила этикета в деловой почте?")["topic"] == "unavailable"
    assert len(ui.get("/api/assistant/history").json()["turns"]) == 1
    fake_llm.responses["WORKSPACE_INTENT"] = {
        "intent": "chat", "language": "ru", "answer": "Согласован.",
    }
    assert ask(ui, "А он согласован?")["answer"] == "Согласован."
    assert "Срок поставки согласован." in fake_llm.prompts[-1]
