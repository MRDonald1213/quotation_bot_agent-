"""Read-only workspace assistant. Only conversation turns can be written here."""

import json
import re
import unicodedata
from datetime import date
from email.utils import parseaddr
from typing import Any
from datetime import datetime, timezone

from sqlalchemy import delete, select

from ..agents import workspace_chat as model
from ..config import Settings
from ..db.engine import get_session
from ..db.models import AssistantTurnRow as Turn, utcnow_iso
from ..domain.conversation import AssistantQuestion
from .assistant_guide import guide, wants_page, navigation_blocked, page_reply
from .comparison import compare_supplier_master_quotes

LIMIT = 50
LANG = ("en", "ru", "az")
ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
BLOCK = re.compile(
    r"18\s*\+|xxx|nsfw|porn|sex(?:ual|ting)?\b|eroti|hentai|fetish|bdsm|orgasm|masturb|prostitut|nudes?\b|naked|adult (?:film|site|content)|onlyfans|"
    r"порн|секс|эроти|интим|хентай|оргазм|мастурб|проститу|бдсм|обнаж|голы[ехй]|нюдс|для взрослых|cinsi|çılpaq|seks|"
    r"\b(?:motherfuck|fuck|bullshit|shit|bitch|asshole|cunt|dickhead|bastard|бля|хуй|хуя|херн|хуй|пизд|заеб|заёб|ёбан|ебан|уеб|уёб|пидор|пидар|мудaк|мудак|сука|еба|ёб|ебл|нахуй|нахер|sikdir|sikim|siktir|sikiş|sik|amına|götveren|qəhbə|oğraş)\w*"
)
WRITE = r"\b(?:write|compose|draft (?:a|an|the|to)|send(?! me (?:there|to))|reply to|напиши\w*|написать|yazmaq|отправ\w*|состав\w*|подготовь|ответь|yaz|yazın|göndər|hazırla)\b"
MAIL = r"mailbox|inbox|\bemails?\b|mail\b|message|received|incoming|repl(?:y|ies)|письм|писем|почт|пришл|поступил|входящ|что ответил|məktub|poçt|gəlib|mesaj|gələn|cavab"
COMPARE = r"compar|best (?:offer|price|quote|supplier)|choose|recommend|cheapest|lowest|better|предпоч|выбр|выгод|сравн|посовет|рекоменд|дешев|лучше|лучшая|стоит брать|müqayis|sərfəli|seç|ucuz|məsləhət|ən yaxşı"


def unavailable(language_index: int) -> dict:
    return dict(
        topic="unavailable",
        answer=(
            "I couldn't get a response from the AI. Please try again shortly.",
            "Не удалось получить ответ от ИИ. Повторите вопрос чуть позже.",
            "Süni intellektdən cavab almaq mümkün olmadı. Bir az sonra yenidən cəhd edin.",
        )[language_index],
    )


def normalize(value: str) -> str:
    return (
        unicodedata.normalize("NFKC", value)
        .lower()
        .replace("i\u0307", "i")
        .replace("\u200b", "")
    )


def language(q: str, fallback: str) -> int:
    if re.search("[а-яё]", q):
        return 1
    if re.search(
        r"[əğıçşüö]|\b(salam|mene|hansi|nece|var|yaz|qiymet|gelen|et|goster|ac|gonder)\b",
        q,
    ):
        return 2
    if re.search(
        r"\b(what|where|which|is|how|open|show|compare|hello|send|write|please|draft|find|who|check|tell|any|my)\b",
        q,
    ):
        return 0
    return LANG.index(fallback)


def history(settings: Settings, owner: str | None) -> list[dict]:
    if not owner:
        return []
    with get_session(settings) as session:
        rows = session.scalars(
            select(Turn)
            .where(Turn.owner == owner)
            .order_by(Turn.id.desc())
            .limit(LIMIT)
        ).all()
        return [
            {"question": r.question, **json.loads(r.response_json)}
            for r in reversed(rows)
        ]


def clear(settings: Settings, owner: str | None) -> None:
    if owner:
        with get_session(settings) as session, session.begin():
            session.execute(delete(Turn).where(Turn.owner == owner))


def save(settings: Settings, owner: str, question: str, response: dict) -> None:
    with get_session(settings) as session, session.begin():
        session.add(
            Turn(
                owner=owner,
                question=question,
                created_at=utcnow_iso(),
                response_json=json.dumps(response, ensure_ascii=False),
            )
        )
        session.flush()
        recent = (
            select(Turn.id)
            .where(Turn.owner == owner)
            .order_by(Turn.id.desc())
            .limit(LIMIT)
        )
        session.execute(
            delete(Turn)
            .where(Turn.owner == owner, Turn.id.not_in(recent))
            .execution_options(synchronize_session=False)
        )


def messages(settings: Settings) -> list[dict]:
    if settings.public_demo_mode:
        from .demo_mailbox import list_public_demo_mailbox

        return list_public_demo_mailbox(settings, 50)
    if settings.company_scope and not settings.company_gmail_enabled:
        return []
    from .gmail_sync import gmail_inbox

    def timestamp(row: dict) -> float:
        try:
            value = datetime.fromisoformat(row.get("sent_at") or row["created_at"])
            return (
                value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            ).timestamp()
        except (ValueError, TypeError, KeyError):
            return 0

    return sorted(gmail_inbox(settings, 50), key=timestamp, reverse=True)


def relevant(rows: list[dict], q: str) -> list[dict]:
    matches = []
    for row in rows:
        sender = normalize(row.get("sender") or "")
        subject = normalize(row.get("subject") or "")
        if any(s in q for s in ADDRESS.findall(sender)) or any(
            word in q
            for word in re.findall(
                r"\b[\w.-]{4,}\b", sender.split("@")[0] + " " + subject
            )
            if word
            not in {
                "quotation",
                "replies",
                "freight",
                "quote",
                "mail",
                "offer",
                "reply",
                "price",
            }
        ):
            matches.append(row)
    if matches:
        return matches
    if ADDRESS.search(q) or re.search(r"\b(?:from|от)\s+\w+|[a-z]+-\d+", q):
        return []
    return rows


def inbox(settings: Settings, q: str, l: int) -> dict:
    rows = relevant(messages(settings), q)
    single = re.search(
        r"latest (?:email|message)\b|last (?:email|message)\b|последн\w* (?:письм[ое]|ответ)\b|son məktub\b|[a-z]+-\d+",
        q,
    )
    lines = []
    for row in rows[: 1 if single else 3]:
        preview = row.get("body_preview") or ""
        if single and not settings.public_demo_mode:
            from ..db.models import GmailMessageRow

            with get_session(settings) as session:
                preview = (
                    session.scalar(
                        select(GmailMessageRow.body_text).where(
                            GmailMessageRow.id == row["id"]
                        )
                    )
                    or preview
                )
        preview = re.split(
            r"\n(?:>|On .+ wrote:|-----Original Message-----)", preview[:3600]
        )[0]
        parts = [
            s.strip()[:400]
            for s in re.split(r"\n+|(?<=[.!?])\s+", preview)
            if s.strip()
        ]
        if BLOCK.search(normalize(preview + (row.get("subject") or ""))):
            continue
        excerpts = model.highlights(settings, parts) if single else parts[:2]
        kind = (
            ("Reply", "Ответ", "Cavab")
            if row.get("classification") == "SUPPLIER_QUOTATION_REPLY"
            else ("Message", "Письмо", "Məktub")
        )[l]
        lines.append(
            f"{kind} · {row.get('sent_at') or row.get('created_at') or ''}\n"
            f"{row.get('sender') or '—'} · {row.get('subject') or '—'}\n"
            + (
                " ".join(excerpts)
                or ", ".join(row.get("attachment_names") or [])
                or "—"
            )
        )
    title = (
        (
            "Latest synced mail · excerpts",
            "Последние полученные письма · выдержки",
            "Son sinxronlaşdırılmış məktublardan çıxarışlar",
        )
        if lines
        else (
            "No matching synced mail. Check Gmail connection and sync.",
            "В синхронизированной почте совпадений нет. Проверьте подключение Gmail и синхронизацию.",
            "Uyğun məktub tapılmadı. Gmail bağlantısını və sinxronlaşdırmanı yoxlayın.",
        )
    )[l]
    return dict(
        topic="mail",
        link="#/inbox",
        answer="\n\n".join([title, *lines]),
        message_id=rows[0].get("id")
        if lines and len(rows[: 1 if single else 3]) == 1
        else None,
    )


def draft(
    settings: Settings,
    text: str,
    q: str,
    l: int,
    previous: dict,
    letter: model.Letter | None = None,
) -> dict:
    addresses = set(ADDRESS.findall(text))
    subject = ""
    if not addresses and re.search(
        r"\b(?:reply|ответ\w*|ему|ей|отправител\w*|cavab|ona|göndərən|sender)\b", q
    ):
        rows = messages(settings)
        key = previous.get("message_id")
        if key and not re.search(r"latest|last|последн|son ", q):
            rows = [r for r in rows if r["id"] == key]
        elif re.search(r"latest|last|последн|son ", q):
            rows = rows[:1]
        else:
            rows = relevant(rows, q)
        if len(rows) == 1 and not BLOCK.search(normalize(rows[0].get("subject") or "")):
            address = parseaddr(rows[0].get("sender") or "")[1]
            if ADDRESS.fullmatch(address):
                addresses.add(address)
                subject = rows[0].get("subject") or ""
    if not addresses and not re.search(r"reply|ответь|cavab", q):
        from .supplier_intelligence import list_suppliers

        suppliers = list_suppliers(csv_path=settings.project_supplier_master_csv_path)[
            "suppliers"
        ]
        for item in suppliers:
            name = normalize(item.get("Supplier_Name") or "")
            if name and name in q:
                for row in [item, *item.get("quotations", [])]:
                    for field in ("Primary_Contact_Email", "Supplier_Contact_Email"):
                        addresses.update(ADDRESS.findall(row.get(field) or ""))
    recipient = next(iter(addresses)) if len(addresses) == 1 else None
    if re.fullmatch(
        r"(?:send (?:it|this)|отправь(?: его)?|göndər)[.! ]*", q
    ) and previous.get("draft"):
        preview = previous["draft"]
    else:
        request = ADDRESS.sub("", text)
        if previous.get("draft") and not addresses:
            request = previous["draft"]["body"] + "\n" + request
        letter = letter or model.compose(settings, LANG[l], request)
        if letter and (
            BLOCK.search(normalize(letter.body + " " + letter.subject))
            or re.search(r"@|https?://|www\.|\[email\]", letter.body + letter.subject)
            or set(re.findall(r"\d+", letter.body + letter.subject))
            - set(re.findall(r"\d+", request))
        ):
            letter = None
        if not letter:
            literal = request.partition(":")[2].strip()[:760]
            if not literal and not re.search(
                r"оплат|payment|ödəniş|surcharg|доплат|əlavə xərc", q
            ):
                return dict(
                    topic="write",
                    answer=(
                        "I couldn't draft this. Specify the recipient and text after a colon. Nothing sent.",
                        "Не удалось составить письмо. Укажите адрес и после двоеточия напишите нужный текст. Ничего не отправлено.",
                        "Məktub hazırlana bilmədi. Ünvanı və iki nöqtədən sonra mətni yazın. Heç nə göndərilməyib.",
                    )[l],
                )
            line = (
                literal
                or (
                    (
                        "Please confirm your payment terms.",
                        "Уточните, пожалуйста, условия оплаты.",
                        "Zəhmət olmasa, ödəniş şərtlərini bildirin.",
                    )
                    if re.search("оплат|payment|ödəniş", q)
                    else (
                        "Which additional charges apply?",
                        "Какие доплаты предусмотрены?",
                        "Hansı əlavə xərclər var?",
                    )
                )[l]
            )
            letter = model.Letter(
                subject=("Freight quotation", "Условия перевозки", "Daşıma şərtləri")[
                    l
                ],
                body=("Hello,", "Здравствуйте!", "Salam!")[l] + "\n\n" + line,
            )
        preview = dict(
            recipient=recipient,
            subject=("Re: " + subject if subject else letter.subject),
            body=letter.body,
        )
    return dict(
        topic="write",
        draft=preview,
        link="#/drafts",
        answer=(
            "Preview only. Check the recipient and text. Only you can send this manually. Nothing was sent.",
            "Я могу только написать текст здесь. Проверьте адрес и содержание. Отправить письмо можете только вы вручную. Ничего не отправлено.",
            "Mən yalnız burada mətn hazırlayıram. Ünvanı və mətni yoxlayın. Məktubu yalnız siz göndərə bilərsiniz. Heç nə göndərilməyib.",
        )[l],
    )


def recommend(settings: Settings, q: str, l: int) -> dict:
    day = re.search(r"\b\d{4}-\d\d-\d\d\b|\b\d\d[./]\d\d[./]\d{4}\b", q)
    arrival = None
    if day:
        raw = day[0]
        try:
            arrival = date.fromisoformat(
                raw if "-" in raw else "-".join(re.split(r"[./]", raw)[::-1])
            )
        except ValueError:
            return dict(
                topic="compare",
                answer=("Check the date.", "Проверьте дату.", "Tarixi yoxlayın.")[l],
            )
    report = compare_supplier_master_quotes(settings, arrival)
    groups = report["groups"]
    offers = report.get("quotes", [])
    if offers and not groups:
        count = len(offers)
        lines = [
            (
                f"Offers in this period: {count}. No matching pair to rank.",
                f"Предложений за период: {count}. Нет пары для сравнения.",
                f"Bu dövrdə {count} təklif var. Müqayisə üçün uyğun cüt yoxdur.",
            )[l]
        ]
        if settings.company_scope and not any(row.get("request_id") for row in offers):
            lines.append(
                (
                    "None is linked to a freight request. Only offers for the same request with matching terms can be ranked.",
                    "Предложения не привязаны к заявкам. Для сравнения нужны ставки по одной заявке с одинаковыми условиями.",
                    "Təkliflər daşıma sorğusuna bağlanmayıb. Yalnız eyni sorğu üzrə şərtləri uyğun olan tariflər müqayisə edilir.",
                )[l]
            )
        notes = report.get("ranking_notes", {})
        if notes:
            lines.append(" · ".join(notes[k][LANG[l]] for k in ("service","cargo","equipment","cost","review_total","supplier") if k in notes))
        for row in offers[:4]:
            route = " → ".join(
                str(row.get(k) or "—") for k in ("Origin_City", "Destination_City")
            )
            lines.append(
                f"{row.get('Quotation_Reference') or '—'} · {route} · {row.get('Transport_Mode') or '—'}"
            )
        return dict(
            topic="compare",
            link="#/comparison" + (f"?arrival={arrival}" if arrival else ""),
            answer="\n".join(lines),
        )
    relevant_groups = [
        g
        for g in groups
        if any(normalize(x) in q for x in g["route"].split(" → ") if x)
        or any(
            normalize(r[k]) in q
            for r in g["quotes"]
            for k in ("Supplier_Name", "Quotation_Reference")
            if r.get(k)
        )
    ]
    if relevant_groups or re.search(r"\bfrom .+ to |\bиз .+ в |[a-z]+-\d+|→", q):
        groups = relevant_groups
    lines = []
    for group in groups[:4]:
        pick = next(
            (
                r
                for r in group["quotes"]
                if r["Quotation_ID"] == group["recommended_quote_id"]
            ),
            None,
        )
        line = group["route"] + " · "
        if pick:
            line += (
                "Lowest eligible confirmed total",
                "Самая низкая подтверждённая сумма среди подходящих предложений",
                "Uyğun təkliflər arasında təsdiqlənmiş ən aşağı yekun qiymət",
            )[l]
            line += f" — {pick['Supplier_Name']} ({pick['Quotation_Reference']}), {pick['confirmed_total']} {group['currency']} / {group['pricing_basis']}."
        else:
            line += (
                "No single winner. Check verified suppliers, totals and ties.",
                "Однозначного выбора нет. Проверьте поставщиков, полную стоимость и возможное равенство цен.",
                "Aydın üstünlük yoxdur. Təchizatçıları, yekun məbləğləri və bərabər qiymətləri yoxlayın.",
            )[l]
        unknown = [
            r["Supplier_Name"] for r in group["quotes"] if r["confirmed_total"] is None
        ]
        if unknown:
            line += (
                "\n"
                + (
                    "Check charges before choosing",
                    "Не советую выбирать до уточнения доплат",
                    "Əlavə xərcləri dəqiqləşdirmədən seçməyin",
                )[l]
                + ": "
                + ", ".join(unknown)
            )
        lines.append(line)
    return dict(
        topic="compare",
        link="#/comparison",
        answer="\n\n".join(lines)
        or (
            "No comparable offers yet. Check the route, validity and imported rates.",
            "Сопоставимых предложений пока нет. Проверьте маршрут, срок действия и импорт ставок.",
            "Müqayisə üçün uyğun təklif yoxdur. Marşrutu, müddəti və idxal olunmuş tarifləri yoxlayın.",
        )[l],
    )


FIELDS = {
    "payment": (r"оплат|payment|ödəniş|предоплат", "payment_terms", ["Payment_Terms"]),
    "missing": (
        r"missing|не хватает|пропущ|не указан|çatışm|əskik|недоста",
        "missing",
        [],
    ),
    "transit": (
        r"delivery time|transit|how long|срок достав|в пути|çatdırılma|tranzit",
        "transit_days_max",
        ["Delivery_Time", "Transit_Time_Min_Days", "Transit_Time_Max_Days"],
    ),
    "validity": (
        r"valid|expir|действ|годен|qüvvədə|etibarl",
        "valid_until",
        ["Quotation_Valid_Until"],
    ),
    "price": (
        r"price|rate\b|cost|how much|цен[ауые]|стоим|сколько|ставк|qiymət|tarif",
        "quoted_price",
        [
            "Quoted_Price",
            "Currency",
            "Pricing_Basis",
            "Additional_Charges",
            "Fuel_Surcharge",
        ],
    ),
    "contact": (
        r"contact|phone|контакт|телефон|əlaqə",
        "contact_email",
        ["Supplier_Contact_Email", "Primary_Contact_Email"],
    ),
    "fees": (
        r"included|exclude|surcharge|additional charge|доплат|включ|əlavə xərc",
        "included_services",
        ["Included_Charges", "Excluded_Charges", "Additional_Charges"],
    ),
    "insurance": (
        r"insurance|страхов|sığorta",
        "insurance_included",
        ["Insurance_Included"],
    ),
    "customs": (r"customs|тамож|gömrük", "customs_included", ["Customs_Included"]),
    "fuel": (r"fuel|топлив|yanacaq", "fuel_type", ["Fuel_Type", "Fuel_Surcharge"]),
    "route": (
        r"origin|destination|route|lane|маршрут|marşrut",
        "origin",
        ["Origin_City", "Origin_Port", "Destination_City", "Destination_Port"],
    ),
}


def quote_answer(
    settings: Settings, q: str, topic: str, context: str, l: int
) -> dict | None:
    from .workspace import list_quotes, detail
    from .destination_proposals import get_proposal

    rows = [
        r
        for r in list_quotes(settings, include_intake=True)
        if (r.get("proposal_id") or r.get("record_type") != "intake")
        and r.get("review_status") != "rejected"
    ]

    def key(row: dict) -> str:
        return (
            "proposal:" + row["proposal_id"]
            if row.get("proposal_id")
            else "quotation:" + row["id"]
        )

    refs = [
        r
        for r in rows
        if r.get("quote_reference") and normalize(r["quote_reference"]) in q
    ]
    named = [r for r in rows if r.get("supplier") and normalize(r["supplier"]) in q]
    hits = refs or named
    if len(refs) > 1:
        hits = [
            r
            for r in refs
            if len(r["quote_reference"]) == max(len(x["quote_reference"]) for x in refs)
        ]
    if len(hits) > 1 and context:
        hits = [r for r in hits if key(r) == context] or hits
    if (
        context
        and not hits
        and any(key(r) == context for r in rows)
        and context.split(":")[-1] in q
    ):
        hits = [r for r in rows if key(r) == context]
    if not hits and not re.search(
        r"\b[a-zа-я]+-\d+|\b(?:for|from|для|от)\s+[^\s?]+", q
    ):
        hits = [r for r in rows if key(r) == context]
        if not hits and len(rows) == 1 and len(q.split()) <= 6:
            hits = rows
    if len(hits) != 1:
        return None
    row = hits[0]
    _, field, columns = FIELDS[topic]
    entries = []
    if row.get("proposal_id"):
        proposal = get_proposal(settings, row["proposal_id"])
        labels = {
            f["name"]: f.get("label") or f["name"].replace("_", " ")
            for f in proposal["schema"]
        }
        missing, uncertain = proposal.get("missing", []), proposal.get("uncertain", [])
        for col in (
            list(dict.fromkeys(missing + uncertain)) if topic == "missing" else columns
        ):
            if col in labels or col in proposal["values"]:
                entries.append(
                    dict(
                        label=labels.get(col, col.replace("_", " ")),
                        value=proposal["values"].get(col),
                        uncertain=col in uncertain,
                        evidence=proposal.get("evidence", {}).get(col),
                    )
                )
        if topic == "price":
            from ..db.engine import get_session
            from .comparison_followup import reply_index
            with get_session(settings) as session:
                reply = reply_index(session).get(row["proposal_id"], {})
            if reply.get("shipment_total"):
                entries.insert(0, dict(
                    label=("Supplier shipment total", "Сумма за всю перевозку", "Ümumi daşıma haqqı")[l],
                    value=f"{reply['currency']} {reply['shipment_total']}",
                    uncertain=True,
                    evidence=" · ".join([reply["total_evidence"], *reply.get("exclusions", []), *reply.get("variable_charges", [])]),
                ))
        link = "#/proposals/" + row["proposal_id"]
    else:
        record = detail(settings, row["id"])
        targets = (
            record["missing"] + record["conflicts"] if topic == "missing" else [field]
        )
        for f in record["fields"]:
            if f["field"] in targets:
                entries.append(
                    dict(
                        label=f["field"].replace("_", " ").capitalize(),
                        value=f["value"],
                        uncertain=f["status"]
                        in ("Needs review", "Source not verified"),
                        evidence=next(
                            (e["snippet"] for e in f["evidence"] if e.get("snippet")),
                            None,
                        ),
                    )
                )
        link = "#/quotations/" + row["id"]
    label = row.get("quote_reference") or row.get("supplier") or "—"
    if not entries:
        label += (
            " · "
            + (
                (
                    "No gaps flagged",
                    "Пропусков не отмечено",
                    "Çatışmazlıq qeydə alınmayıb",
                )
                if topic == "missing"
                else ("Field unavailable", "Поле не найдено", "Məlumat tapılmadı")
            )[l]
        )
    return dict(topic=topic, context=key(row), answer=label, fields=entries, link=link)


def handle(settings: Settings, body: AssistantQuestion, previous: dict) -> dict:
    text = body.question
    q = normalize(text)
    l = language(q, body.language)

    def result(**kwargs: Any) -> dict:
        return {"language": LANG[l], **kwargs}

    if BLOCK.search(q) or re.search(r"data:(image|video|audio)|<img\b", q):
        return result(topic="blocked", answer="")
    if body.context and body.context.startswith(
        ("proposal:", "quotation:", "shipment:", "intelligence")
    ):
        l = LANG.index(body.language)
    page, _, page_id = body.page.removeprefix("#/").partition("/")
    help_answer = guide(q, page, l, bool(settings.company_scope))
    # A comparison request may itself contain a quotation number.
    if (
        help_answer
        and help_answer.get("link") == "#/comparison"
        and not re.search(WRITE, q)
    ):
        return result(**help_answer)
    if wants_page(q) and not re.search(WRITE, q) and re.search(r"\d|[a-z]+[-/]", q):
        from .workspace import list_quotes
        from urllib.parse import quote

        matches = []
        for row in list_quotes(settings, include_intake=True):
            ref = normalize(row.get("quote_reference") or "")
            if ref and re.search(r"(?<![\w-])" + re.escape(ref) + r"(?![\w-])", q):
                matches.append(row)
        if len(matches) == 1:
            row = matches[0]
            path = (
                "proposals"
                if row.get("proposal_id")
                else (
                    "documents" if row.get("record_type") == "intake" else "quotations"
                )
            )
            return result(
                topic="help",
                answer=row["quote_reference"],
                open=True,
                link="#/"
                + path
                + "/"
                + quote(row.get("proposal_id") or row["id"], safe=""),
            )
        if matches or re.search(r"\b[a-zа-я]+-\d+", q):
            return result(
                topic="help",
                link="#/quotations",
                answer=(
                    (
                        "Several quotations match. Select one in Quotations.",
                        "Найдено несколько предложений. Выберите нужное в списке.",
                        "Bir neçə təklif tapıldı. Siyahıdan birini seçin.",
                    )
                    if matches
                    else (
                        "Reference not found.",
                        "Предложение с таким номером не найдено.",
                        "Bu nömrə ilə təklif tapılmadı.",
                    )
                )[l],
            )
    if help_answer and not (re.search(WRITE, q) and help_answer.get("open")):
        return result(**help_answer)
    context = {
        "language": LANG[l],
        "page": page,
        "topic": previous.get("topic"),
        "previous_question": ADDRESS.sub("[email]", previous.get("question", "")),
    }
    if previous.get("topic") in ("chat", "clarify"):
        context["previous_answer"] = ADDRESS.sub("[email]", previous.get("answer", ""))
    if previous.get("draft"):
        context["previous_draft"] = ADDRESS.sub("[email]", previous["draft"]["body"])
    parsed = model.understand(settings, ADDRESS.sub("[email]", text), context)
    if parsed:
        topic = parsed.intent
        l = LANG.index(parsed.language)
        if topic == "navigate" and parsed.page and not navigation_blocked(q):
            route = "" if parsed.page == "dashboard" else parsed.page
            return result(**page_reply(route, l, bool(settings.company_scope), True))
        if (
            topic in ("chat", "clarify", "help", "other")
            and parsed.answer
            and parsed.answer.strip()
        ):
            if BLOCK.search(normalize(parsed.answer)):
                return result(topic="blocked", answer="")
            return result(topic=topic, answer=parsed.answer.strip())
    else:
        # Offline routing is deliberately conservative around private mailbox data.
        if re.fullmatch(
            r"(?:а )?(?:ты )?(?:сам )?(?:можешь(?: сам)? |можно )?(?:написать|составить)(?: письмо)?[?!. ]*|(?:can you )?(?:write|compose|draft)(?: an?)? (?:email|letter|message)[?!. ]*|məktub yaza bilərsən[?!. ]*",
            q,
        ):
            return result(
                topic="clarify",
                answer=(
                    "Yes. Who is it for and what should it say?",
                    "Да, могу. Кому пишем и о чём?",
                    "Bəli. Kimə və nə barədə yazaq?",
                )[l],
            )
        topic = next(
            (
                k
                for k, pattern in (
                    ("write", WRITE),
                    ("mail", MAIL),
                    ("compare", COMPARE),
                )
                if re.search(pattern, q)
            ),
            None,
        )
        if (
            re.search(
                r"contact email|supplier email|адрес почты|электронн\w+ адрес|e-poçt ünvan",
                q,
            )
            and topic != "write"
        ):
            topic = "contact"
        if not topic and re.search(r"which suppliers cover|refrigerated services", q):
            topic = "directory"
        if not topic:
            topic = next(
                (k for k, (regex, _, _) in FIELDS.items() if re.search(regex, q)), None
            )
        if not topic and re.search(
            r"supplier|поставщик|перевозчик|təchizatçı|daşıyıcı|refrigerat", q
        ):
            topic = "directory"
        if not topic:
            return result(**unavailable(l))
        # A passing mention of email is not permission to display private excerpts.
        if topic == "mail" and not re.search(
            r"latest|last|recent|received|arrived|incoming|show|read|inbox|from |"
            r"последн|пришл|поступил|получен|покажи|прочитай|входящ|что ответил|"
            r"son məktub|gələn|gəlib|göstər|oxu", q
        ):
            return result(**unavailable(l))
    if topic == "blocked":
        return result(topic="blocked", answer="")
    if topic == "write":
        return result(
            **draft(settings, text, q, l, previous, parsed.letter if parsed else None)
        )
    if topic == "mail" and re.search(WRITE, q):
        return result(
            topic="clarify",
            answer=(
                "What should the email say?",
                "Что нужно написать в письме?",
                "Məktubda nə yazım?",
            )[l],
        )
    if topic == "mail":
        return result(**inbox(settings, q, l))
    if topic == "compare":
        if body.context.startswith("shipment:"):
            from .workspace import compare

            report = compare(settings, body.context.split(":", 1)[1], "best")
            return result(
                topic="compare",
                link="#/comparison",
                answer=report["explanation"],
                report=report,
            )
        return result(**recommend(settings, q, l))
    if topic in FIELDS:
        context = body.context or (
            page[:-1] + ":" + page_id
            if page in ("proposals", "quotations") and page_id
            else previous.get("context", "")
        )
        answer = quote_answer(settings, q, topic, context, l)
        if answer:
            return result(**answer)
    if topic in FIELDS and re.search(r"\b[a-zа-я]+-\d+", q):
        return result(
            topic=topic,
            link="#/quotations",
            answer=(
                "Check the quotation reference.",
                "Проверьте номер предложения.",
                "Təklifin nömrəsini yoxlayın.",
            )[l],
        )
    if topic in FIELDS or topic == "directory":
        from .assistant import answer_supplier_directory

        data = answer_supplier_directory(settings, text)
        if (
            data.get("details")
            or data.get("exact_matches")
            or data.get("partial_matches")
        ):
            answer = data["answer"]
            if l and not data.get("details"):
                names = [s["Supplier_Name"] for s in data["exact_matches"][:4]]
                partial = [s["Supplier_Name"] for s in data["partial_matches"][:4]]
                answer = "\n".join(
                    prefix + ", ".join(items)
                    for prefix, items in (
                        (("", "Совпадения: ", "Uyğun nəticələr: ")[l], names),
                        (("", "Частичное совпадение: ", "Qismən uyğun: ")[l], partial),
                    )
                    if items
                )
            return result(
                topic=topic, answer=answer, link="#/suppliers", directory=data
            )
        return result(
            topic=topic,
            link="#/quotations",
            answer=(
                "No match. Please give the quotation reference or supplier.",
                "Не нашёл совпадения. Уточните номер предложения или поставщика.",
                "Uyğun məlumat tapılmadı. Təklifin nömrəsini və ya təchizatçını göstərin.",
            )[l],
        )
    return result(
        topic="help",
        answer=(
            "Which freight quote, message or button do you mean?",
            "Уточните, о какой ставке, письме или кнопке идёт речь?",
            "Hansı təklifi, məktubu və ya düyməni nəzərdə tutursunuz?",
        )[l],
    )


def respond(settings: Settings, owner: str | None, body: AssistantQuestion) -> dict:
    turns = history(settings, owner)
    response = handle(settings, body, turns[-1] if turns else {})
    if owner and response["topic"] not in {"blocked", "unavailable"}:
        save(
            settings,
            owner,
            body.question,
            {k: v for k, v in response.items() if k != "directory"},
        )
    return response
