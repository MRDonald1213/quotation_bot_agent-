"""Shared explanations for the comparison page and read-only assistant."""

_NOTES = {
    "request": (
        "No freight request linked",
        "Нет привязки к заявке",
        "Daşıma sorğusuna bağlanmayıb",
    ),
    "import": ("Import pending", "Ожидает импорта", "İdxal gözlənilir"),
    "validity": (
        "Check validity dates",
        "Проверьте срок действия",
        "Qüvvədə olma müddətini yoxlayın",
    ),
    "evidence": (
        "Missing or unverified shipment details",
        "Не все параметры перевозки подтверждены",
        "Daşıma məlumatları tam təsdiqlənməyib",
    ),
    "service": (
        "Different service levels or pickup points on this route",
        "На этом маршруте различаются условия перевозки или пункты приёма груза",
        "Bu marşrutda xidmət növü və ya yükün qəbul yeri fərqlənir",
    ),
    "cargo": (
        "Cargo details differ",
        "Различаются параметры груза",
        "Yük məlumatları fərqlənir",
    ),
    "equipment": (
        "Equipment or quantity differs",
        "Различается тип или количество оборудования",
        "Avadanlığın növü və ya sayı fərqlənir",
    ),
    "terms": (
        "Other transport or pricing terms differ",
        "Различаются другие условия перевозки или расчёта ставки",
        "Digər daşıma və ya tarif şərtləri fərqlənir",
    ),
    "supplier": (
        "Supplier approval required",
        "Поставщик не одобрен",
        "Təchizatçı təsdiqlənməyib",
    ),
    "review_total": (
        "Shipment total received — review the supplier’s terms before ranking",
        "Сумма за всю перевозку получена — проверьте условия перед сравнением",
        "Ümumi daşıma haqqı bildirilib — müqayisədən əvvəl şərtləri yoxlayın",
    ),
    "cost": (
        "Total unconfirmed — check rate and surcharges",
        "Итог не подтверждён — проверьте ставку и доплаты",
        "Yekun məbləğ təsdiqlənməyib — tarifi və əlavə xərcləri yoxlayın",
    ),
    "tie": (
        "Lowest confirmed totals are tied",
        "Минимальные итоговые ставки совпадают",
        "Ən aşağı yekun məbləğlər eynidir",
    ),
    "pool": (
        "Fewer than two eligible offers with confirmed totals",
        "Меньше двух подходящих предложений с подтверждённой суммой",
        "Yekun məbləği təsdiqlənmiş ikidən az uyğun təklif var",
    ),
    "single": (
        "Only one offer in this view",
        "В выборке одно предложение",
        "Seçimdə yalnız bir təklif var",
    ),
    "pair": (
        "No matching offer in this selection",
        "Нет сопоставимой ставки в выборке",
        "Seçimdə müqayisə üçün uyğun təklif yoxdur",
    ),
}


def notes_for(quotes: list[dict]) -> dict[str, dict[str, str]]:
    return {
        code: dict(zip(("en", "ru", "az"), _NOTES[code]))
        for code in {reason for q in quotes for reason in q["ranking_blockers"]}
    }
