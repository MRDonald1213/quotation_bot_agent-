"""Read the current preference even from long-running mailbox workers."""
import json
import sqlite3
from contextlib import closing
from ..config import Settings


def language_for(settings: Settings) -> str:
    if not settings.company_scope:
        return "en"
    with closing(sqlite3.connect(settings.company_pilot_dir.resolve() / "registry.sqlite3")) as db:
        row = db.execute("SELECT profile FROM companies WHERE id=?", (settings.company_scope,)).fetchone()
    return json.loads(row[0]).get("language", "en") if row else "en"


LABELS = {
    "Quotation_Reference": ("Təklif nömrəsi", "Номер предложения"),
    "Supplier_Name": ("Təchizatçının adı", "Название поставщика"),
    "Origin_City": ("Göndəriş şəhəri", "Город отправления"),
    "Origin_Country": ("Göndəriş ölkəsi", "Страна отправления"),
    "Destination_City": ("Təyinat şəhəri", "Город назначения"),
    "Destination_Country": ("Təyinat ölkəsi", "Страна назначения"),
    "Transport_Mode": ("Nəqliyyat növü", "Вид транспорта"),
    "Cargo_Type": ("Yük növü", "Тип груза"),
    "Quoted_Price": ("Daşıma qiyməti", "Стоимость перевозки"),
    "Currency": ("Valyuta", "Валюта"),
    "Pricing_Basis": ("Hesablaşma vahidi", "Единица тарификации"),
    "Delivery_Time": ("Çatdırılma müddəti", "Срок доставки"),
    "Quotation_Valid_Until": ("Təklifin bitmə tarixi", "Срок действия предложения"),
    "Payment_Terms": ("Ödəniş şərtləri", "Условия оплаты"),
    "Additional_Charges": ("Əlavə xərclər", "Дополнительные сборы"),
    "Weight": ("Çəki", "Вес"), "Volume": ("Həcm", "Объём"),
    "Included_Services": ("Daxil olan xidmətlər", "Включённые услуги"),
    "Excluded_Services": ("Daxil olmayan xidmətlər", "Исключённые услуги"),
}


def localized_body(language: str, reference: str, values: dict, evidence: dict, schema: dict,
                   names: list[str], uncertain: bool, follow_up: bool, stated) -> str:
    az = language == "az"
    lines = ["Salam," if az else "Здравствуйте!", ""]
    if follow_up:
        lines.append(f"{reference} nömrəli təkliflə bağlı cavabınız üçün təşəkkür edirik." if az else
                     f"Спасибо за ответ по предложению {reference}.")
    else:
        lines.append(f"{reference} nömrəli təklifiniz üçün təşəkkür edirik." if az else
                     f"Спасибо за предложение {reference}.")
    if stated("Origin_City") and stated("Destination_City"):
        lines.append(("Marşrut: " if az else "Маршрут: ") + stated("Origin_City") + " → " + stated("Destination_City"))
    if stated("Quoted_Price") and stated("Currency"):
        lines.append(("Tarif: " if az else "Ставка: ") +
                     f"{stated('Currency')} {stated('Quoted_Price')} {stated('Pricing_Basis')}".strip())
    lines.append("")
    if uncertain:
        lines.append("Zəhmət olmasa, məlumatı yoxlayın və səhv varsa düzəldin." if az else
                     "Пожалуйста, проверьте данные и исправьте неточности.")
    elif follow_up:
        lines.append("Aşağıdakı məlumatlar hələ də çatışmır." if az else "Нам по-прежнему не хватает следующих сведений.")
    else:
        lines.append("Təklifdə bu məlumatları tapa bilmədik." if az else "В предложении не нашли следующие сведения.")
    for name in names:
        raw = schema[name].get("label") or name.replace("_", " ")
        label = LABELS.get(name, (raw, raw))[0 if az else 1]
        if uncertain and values.get(name) is not None:
            question = f"{label} — {values[name]}. Düzdür?" if az else f"{label} — {values[name]}. Всё верно?"
        elif uncertain and evidence.get(name):
            excerpt = " ".join(str(evidence[name]).split())[:180]
            question = f"{label} — «{excerpt}». Hansı dəyəri qeyd edək?" if az else f"{label} — «{excerpt}». Что указать?"
        elif name == "Additional_Charges":
            question = ("Hər əlavə xərcin məbləğini və ya əlavə xərc olmadığını qeyd edin." if az else
                        "Укажите сумму каждого дополнительного сбора или подтвердите, что сборов нет.")
        else:
            question = f"Zəhmət olmasa, bu məlumatı qeyd edin: {label}." if az else f"Пожалуйста, укажите: {label.lower()}."
        lines.append("• " + question)
    return "\n".join([*lines, "", "Təşəkkür edirik!" if az else "Заранее спасибо!"])
