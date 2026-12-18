"""Only these read-only pages may be opened by chat."""

import re

PAGES = {
    "comparison": (
        r"compar|сравн|сопостав|müqayis|muqayis",
        "Compare offers on the same route and terms. Check fees and validity before selecting one.",
        "Здесь сравнивают ставки на одном маршруте и одинаковых условиях. Перед выбором проверьте доплаты и срок действия.",
        "Eyni marşrut və şərtlər üzrə təklifləri müqayisə edin. Seçimdən əvvəl əlavə xərcləri və qüvvədə olma müddətini yoxlayın.",
    ),
    "drafts": (
        r"draft|чернов|qaralama",
        "Review draft questions, check the recipient and edit the text. Sending is a separate manual step.",
        "Здесь хранятся черновики вопросов поставщикам. Проверьте адресата и текст. Отправка выполняется отдельно вручную.",
        "Burada təchizatçılara ünvanlanan sualların qaralamaları var. Ünvanı və mətni yoxlayın. Məktubu özünüz göndərirsiniz.",
    ),
    "performance": (
        r"supplier history|истори\w* (?:по )?поставщик|təchizatçı tarix",
        "Review prior quotations and the evidence behind each supplier score.",
        "Здесь видны предыдущие ставки и данные, на основании которых рассчитана оценка поставщика.",
        "Əvvəlki təkliflərə və təchizatçının qiymətləndirilməsində istifadə olunan məlumatlara baxın.",
    ),
    "requests": (
        r"rfq|freight request|запрос\w* (?:на )?перевоз|заявк|запросы|daşıma sorğu",
        "Create a request for a route and share its RFQ reference so supplier replies can be grouped.",
        "Создайте запрос на перевозку и сообщите поставщикам его номер RFQ. По нему можно собрать ответы в одну группу.",
        "Daşıma sorğusu yaradın. Cavabları qruplaşdırmaq üçün RFQ nömrəsini təchizatçılara bildirin.",
    ),
    "supplier": (
        r"connect|подключ|qoşul|bağlant",
        "Connect Gmail and check the last synchronization.",
        "Здесь можно подключить Gmail и проверить время последней синхронизации.",
        "Gmail hesabınızı qoşun və son sinxronlaşdırma vaxtını yoxlayın.",
    ),
    "inbox": (
        r"mail|inbox|входящ|письм|писем|письм|почт|məktub|poçt|gələn",
        "Open incoming quotes and replies. Sync checks for new mail and does not send anything.",
        "Здесь входящие ставки и ответы. Синхронизация проверяет новые письма, ничего не отправляя.",
        "Burada daxil olan təkliflər və cavablar var. Sinxronlaşdırma yalnız yeni məktubları yoxlayır.",
    ),
    "suppliers": (
        r"supplier|carrier|поставщик|перевозчик|təchizatçı|daşıyıcı",
        "Search by supplier or route and open a profile to check contacts and rates.",
        "Найдите поставщика по названию или маршруту. В карточке есть контакты и ставки.",
        "Ad və ya marşrut üzrə axtarın. Təchizatçının profilində əlaqə məlumatları və tariflər var.",
    ),
    "settings": (
        r"setting|настрой|параметр|tənzim|ayar",
        "Manage your account and workspace preferences.",
        "Здесь меняют настройки аккаунта и рабочего пространства.",
        "Hesab və iş sahəsi parametrlərini dəyişin.",
    ),
    "archived": (
        r"archiv|архив|arxiv",
        "Look up offers removed from active review.",
        "Здесь предложения, снятые с рассмотрения.",
        "Artıq baxılmayan təkliflər buradadır.",
    ),
    "notifications": (
        r"notification|уведомлен|bildiriş",
        "See recent changes and open the related record.",
        "Здесь можно проверить изменения и перейти к нужной записи.",
        "Son dəyişikliklərə baxın və müvafiq qeydi açın.",
    ),
    "desk": (
        r"approvals?|одобрени|подтверждени|согласован|təsdiqlər",
        "Check items awaiting your review.",
        "Здесь собраны записи, требующие проверки.",
        "Yoxlama gözləyən qeydlərə baxın.",
    ),
    "quotations": (
        r"quot|offer|rates|ставк|котиров|предлож|təklif",
        "Check extracted fields against the original, clarify gaps and approve before importing.",
        "Сверьте данные с оригиналом, уточните пропуски и подтвердите проверку. Импорт выполняется отдельно.",
        "Məlumatları orijinalla tutuşdurun, çatışmayanları dəqiqləşdirin və təsdiqləyin. İdxal ayrıca aparılır.",
    ),
    "": (
        r"overview|dashboard|home|главн|обзор|icmal|ana səhifə",
        "Check deadlines, mail and tasks awaiting review.",
        "Здесь сроки действия ставок, почта и задачи на проверку.",
        "Burada tariflərin qüvvədə olma müddəti, məktublar və gözləyən işlər görünür.",
    ),
}

BUTTONS = {
    r"approve exact|точн\w* (?:текст|содерж)|mətni təsdiq": (
        "drafts",
        "Approves this recipient, subject and text. Check all three first. You must still send manually.",
        "Подтверждает адресата, тему и текущий текст. Проверьте все три поля. Чтобы отправить письмо, нужно отдельное действие.",
        "Ünvanı, mövzunu və mətni təsdiqləyir. Əvvəlcə hər üçünü yoxlayın. Göndərmə ayrıca addımdır.",
    ),
    r"import|импорт|idxal": (
        "quotations",
        "Import saves a reviewed and approved quotation for comparison. It does not accept the offer.",
        "«Импорт» сохраняет проверенную и одобренную ставку для сравнения. Это не означает согласия на перевозку.",
        "İdxal yoxlanılmış və təsdiqlənmiş təklifi müqayisə üçün saxlayır. Bu, təklifi qəbul etmək demək deyil.",
    ),
    r"approv|одобр|утверд|подтвер|təsdiq": (
        "quotations",
        "Approve records your review of extracted fields. Check the source first, then import separately.",
        "«Одобрить» фиксирует проверку данных. Сначала сверьте их с оригиналом, затем отдельно нажмите «Импорт».",
        "Təsdiq məlumatları yoxladığınızı qeyd edir. Əvvəlcə orijinalla tutuşdurun, sonra ayrıca idxal edin.",
    ),
    r"send|отправ|göndər": (
        "drafts",
        "Send submits the approved text to Gmail. Check the address, subject and body. Only you can send.",
        "«Отправить» передаёт одобренное письмо в Gmail. Сверьте адрес, тему и текст. Отправить можете только вы.",
        "Göndər düyməsi təsdiqlənmiş məktubu Gmail-ə ötürür. Ünvanı, mövzunu və mətni yoxlayın. Yalnız siz göndərə bilərsiniz.",
    ),
    r"sync|синхрон|sinxron": ("inbox", *PAGES["inbox"][1:]),
    r"upload|загруз|yüklə": (
        "quotations",
        "Upload adds a file for extraction. Review the detected fields before approval.",
        "«Загрузить» добавляет файл на разбор. Перед одобрением проверьте найденные поля.",
        "Yüklə düyməsi faylı təhlilə əlavə edir. Təsdiqdən əvvəl məlumatları yoxlayın.",
    ),
}


def navigation_blocked(q: str) -> bool:
    return bool(
        re.search(
            r"\b(?:не (?:откры|отвод|перевод|веди|надо|переход|перенос|переключ|направ)\w*|без перехода|without opening|do not|don't|dont|açma|keçmə|never|instead of)\b|https?://",
            q,
        )
    )


def wants_page(q: str) -> bool:
    if navigation_blocked(q):
        return False
    # A destination phrase can carry the intent even if the preceding verb is mistyped.
    destination = re.search(
        r"\b(?:меня\s+(?:туда|(?:на|в|к)\s+(?:(?:эт|нужн|соответствующ|так)\w+\s+)?"
        r"(?:секци|раздел|вкладк|страниц)\w*)|покажи(?:те)?\s+(?:мне\s+)?(?:раздел|вкладку|страницу)|"
        r"(?:take|bring|lead|send|direct) me (?:there|to)|show me (?:this|that|the) (?:page|section|tab)|"
        r"məni (?:ora|(?:bu|həmin) (?:səhifəyə|bölməyə)))\b",
        q,
    )
    return bool(
        destination
        or re.search(
            r"\b(?:open|take me to|go to|navigate to|bring up|switch to|jump to|pull up|launch|"
            r"открой\w*|открыть|перейди\w*|(?:отведи|переведи|приведи|направь|проведи)(?:те)? (?:меня|туда)|зайди|переключи\w*|перенеси|перейти|"
            r"aç|açın|keç|apar|yönləndir|gətir)\b",
            q,
        )
        or re.fullmatch(
            r"(?:please )?(?:show (?:me )?|покажи(?: мне)? )?(?:my |the |мои? )?"
            r"(?:dashboard|overview|comparison|settings|drafts|inbox|mailbox|notifications|supplier history|suppliers|quotations|archive|freight requests|"
            r"сравнение|настройки|почту|входящие|черновики|поставщиков|котировки|архив|обзор|уведомления|"
            r"icmal|qaralamalar|təkliflər|poçt qutusu|müqayisə|arxiv|tənzimləmələr|təchizatçılar)"
            r"(?: (?:page|tab|section|please|göstər))?[!.? ]*",
            q,
        )
    )


def guide(q: str, page: str, lang: int, company: bool) -> dict | None:
    navigate = wants_page(q)
    explain = re.search(
        r"how (?:do|can|to|does)|what does|button|where is|explain|what is the .+ (page|tab)|"
        r"как (?:мне |можно )?(?:откры|перей|работа|польз|нажа|отправ|подключ|созда|загру|добав|импорт)|что (?:за|делает|значит|такое)|"
        r"зачем|для чего|где |объясни|кнопк|necə|nədir|nə (?:edir|üçün)|düymə|izah|harada",
        q,
    )
    if not (navigate or explain):
        return None
    item = next(
        (v for pattern, v in BUTTONS.items() if explain and re.search(pattern, q)), None
    )
    if item:
        route, text = item[0], item[lang + 1]
    else:
        route = next((k for k, v in PAGES.items() if re.search(v[0], q)), None)
        if route is None and re.search(
            r"this page|эт\w+ (?:раздел|страниц)|bu səhifə", q
        ):
            route = page
        if route not in PAGES:
            return None
        text = PAGES[route][lang + 1]
    return page_reply(route, lang, company, bool(navigate and not explain), text)


def page_reply(
    route: str, lang: int, company: bool, navigate: bool, text: str | None = None
) -> dict:
    text = text or PAGES[route][lang + 1]
    if route in {"requests", "desk", "performance"} and not company:
        return {
            "topic": "help",
            "answer": (
                "Page unavailable.",
                "Раздел недоступен.",
                "Bölmə əlçatan deyil.",
            )[lang],
        }
    return {
        "topic": "help",
        "answer": text,
        "link": "#/" + route,
        "open": navigate,
    }
