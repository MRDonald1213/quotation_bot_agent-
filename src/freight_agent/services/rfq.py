"""Private, one-recipient requests against the latest approved directory."""
from ..db import company_records
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import Settings
from ..agents import rfq as agent
from ..domain.exceptions import ValidationFailureError
from .commercial import save
from .company_accounts import CompanyRegistry
from .company_requirements import transport_mode
from .performance import history
from .shipments import create_shipment


class RequestDetails(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_max_length=120)
    reference: str = Field(pattern=r"^[\w/-]{1,120}$")
    origin: str
    destination: str
    cargo: str
    mode: str
    quantity: str
    deadline: str = ""

    @field_validator("*")
    @classmethod
    def validate_fields(cls, value, info):
        if (not value and info.field_name != "deadline") or not value.isprintable() or "@" in value:
            raise ValueError("Enter a shipment detail without email addresses or line breaks.")
        return value


def matches(supplier: dict, fields: RequestDetails) -> bool:
    return (supplier.get("status", "").lower() in {"preferred", "approved"} and supplier.get("email")
            and transport_mode(supplier.get("mode", "")) == transport_mode(fields.mode)
            and all(supplier.get(k, "").casefold() == getattr(fields, k).casefold() for k in ("origin","destination")))


def prepare(registry: CompanyRegistry, user: dict, settings: Settings, fields: RequestDetails) -> dict:
    ranking = history(settings, registry.weights(user), route=f"{fields.origin} → {fields.destination}")
    scores = {s["supplier_id"]: s["score"] for s in ranking["suppliers"] if s["score"] is not None}
    with registry.transaction() as db:
        directory = company_records.suppliers(db, user["company_id"])
    candidates = [s for s in directory if matches(s, fields)]
    candidates.sort(key=lambda s: (-scores.get(s["supplier_id"], -1), s["status"].lower() != "preferred"))
    if not candidates:
        raise ValidationFailureError("No approved contacts match this route and mode. Check your supplier directory.")
    language = user["profile"].get("language", "en")
    generation, questions = agent.questions(settings, fields.mode, language)
    shipment = create_shipment(settings, reference=fields.reference, name=fields.reference, origin=fields.origin,
        destination=fields.destination, cargo_description=fields.cargo, target_currency=user["profile"]["currency"],
        notes=fields.model_dump_json())
    drafts = []
    seen = set()
    limit = f"\nDelivery requirement: {fields.deadline}" if fields.deadline else ""
    with registry.transaction(write=True) as db:
        for supplier in candidates:
            if supplier["email"] in seen:
                continue
            seen.add(supplier["email"])
            message = (f"Hello {supplier['name']},\n\nRFQ: {fields.reference}\n"
                       f"Please quote {fields.mode} freight from {fields.origin} to {fields.destination} "
                       f"for {fields.quantity} of {fields.cargo}.{limit}\n"
                       "Include the currency, rate basis, fuel and all additional charges, transit, payment terms "
                       "and validity. " + questions + " Please repeat the RFQ line in your response.\n\nThank you.")
            if language in {"az", "ru"}:
                az = language == "az"
                lines = [("Salam, " if az else "Здравствуйте, ") + supplier["name"] + "!", "",
                         f"RFQ: {fields.reference}",
                         ("Daşıma üçün qiymət təklifi göndərin." if az else "Просим рассчитать стоимость перевозки."),
                         f"{fields.origin} → {fields.destination} · {fields.mode} · {fields.quantity} · {fields.cargo}"]
                if fields.deadline:
                    lines.append(("Çatdırılma tələbi: " if az else "Требования к доставке: ") + fields.deadline)
                lines.extend(["Valyutanı, tarif vahidini, yanacaq və digər əlavələri, çatdırılma müddətini, ödəniş şərtlərini və təklifin qüvvədə olma müddətini qeyd edin." if az else
                              "Укажите валюту, единицу тарификации, топливный и прочие сборы, срок перевозки, условия оплаты и срок действия ставки.",
                              questions, "Cavabda RFQ sətrini təkrarlayın." if az else "В ответе повторите строку RFQ.",
                              "", "Təşəkkür edirik!" if az else "Спасибо!"])
                message = "\n".join(lines)
            drafts.append(save(db, registry, user, dict(id=uuid4().hex, kind="rfq", source=str(shipment.id), generation=generation,
                recipient=supplier["email"], subject=f"RFQ: {fields.reference}", body=message, status="draft")))
    return {"drafts": drafts}


def extract(settings: Settings, brief: agent.Brief) -> dict:
    return agent.extract_brief(settings, brief)
