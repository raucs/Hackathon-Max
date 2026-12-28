"""Ответы бота на вопросы обычными словами.

Правил ВятГУ бот не сочиняет. Условия (стипендии, долги, отчисление, академ) лежат выдержками из документов
в app/rules.json, контакты и бланки в app/directory.json, у каждой записи есть источник. Не нашлось, так и говорит
и даёт телефон отдела, который работает со студентами.
"""
import json
import re
from datetime import date, timedelta

from . import config, phrases, schedule
from .phrases import clean

DIRECTORY = json.loads((config.ROOT / "app" / "directory.json").read_text(encoding="utf-8"))
RULES = json.loads((config.ROOT / "app" / "rules.json").read_text(encoding="utf-8"))["rules"]
RULE_ASK = [(re.compile(x["ask"]), x) for x in RULES]
PLACES = {b["n"]: b for b in DIRECTORY["buildings"]}
# Как спрашивают студенты → начала названий записей: «что сделать» и бланки. Берётся первая подошедшая строка.
TOPICS = [(re.compile(ask), help_, forms) for ask, help_, forms in (
    (r"восстанов\w* (в|после|на учеб|на обуч)|восстановиться|восстановлени\w* (в|после)|отчислили", (), ("Заявление о восстановлении в число обучающихся ФГБОУ ВО \"Вятский государственный университет\"",)),
    (r"из друго\w* (вуз|универ|институт)", (), ("Заявление о зачислении в порядке перевода",)),
    (r"(перев[её]?[дс]|перейти|уйти)\w*.*друго\w* (вуз|универ|институт)", (), ("Заявление об отчислении из ФГБОУ ВО «ВятГУ» в порядке перевода",)),
    (r"перев[её]?[дс]\w* (в|к вам в) (вятгу|вятский)", (), ("Заявление о зачислении в порядке перевода",)),
    (r"отчислиться|отчисл[яю]\w*сь|(как|заявлени|бланк|документ)\w* .*отчислени|по собственному|забрать документы|(брос|уйти|уход)\w* (из |с )?(учеб|вуз|универ|вятгу)", (), ("Заявление об отчислении по инициативе обучающегося",)),
    (r"академ(?!ическ)|академическ\w* отпуск", ("Академический отпуск",), ()),
    (r"беремен|декрет|по уходу за реб", (), ("Заявление о предоставлении отпуска по беременности и родам", "Заявление о предоставлении отпуска по уходу за ребенком")),
    (r"военк|военн|отсрочк|арми[юия]", ("Справка для военкомата",), ()),
    (r"(справк|выписк)\w* .*(оценк|оценок|предмет|период|дисциплин)|академическ\w* справк", ("Справка об оценках",), ()),
    (r"справк\w* .*(доход|ндфл|стипенди)", (), ("Заявление о предоставлении справки о доходах",)),
    (r"справк\w* .*оплат|налогов\w* вычет", ("Оплата обучения",), ("Заявление на выдачу справки, подтверждающей оплату",)),
    (r"(оплат|плат[аеи]|заплат|долг)\w* .*(обучени|учеб|договор)|(обучени|учеб|договор)\w* .*(оплат|заплат)|^(как |где |куда )?(оплат|заплат|платить)\w*( обучение| учебу)?$|бухгалтери|отдел по расчет", ("Оплата обучения",), ()),
    (r"справк\w* .*(пособи|пенси|пфр|сфр|соцзащит|банк|виз[уы]|детск)", ("Справка, что я учусь",), ()),
    (r"справк\w* .*архив|архив\w* .*справк|\bархив(а|е|у|ы|ов)?\b", ("Архив",), ()),
    (r"(дубликат|потер|утер|восстанов|украл)\w* .*(диплом|документ\w* об образован|приложени)", (), ("Заявление о выдаче дубликата документа об образовании",)),
    (r"психологическ\w* (служб|помощ|поддержк)|\bпсихолог(а|у|и|ом)?\b", ("Психологическая помощь",), ()),
    (r"техподдержк|тех\w* поддержк|служб\w* поддержки|системн\w* администратор", ("Не работает Moodle",), ()),
    (r"спорт\w* (клуб|секци)|спортклуб|\bсекци[ияй]|тренажерн\w* зал|спортзал", ("Спортивный клуб",), ()),
    (r"аспирантур|аспирант\b", ("Аспирантура",), ()),
    (r"инвалид|\bовз\b|ограниченн\w* возможност", ("Учёба с инвалидностью",), ()),
    (r"международн\w* отдел|отдел\w* международн|иностранн\w* студент|учеб\w* за границ|программ\w* обмен", ("Международный отдел",), ()),
    (r"отдел\w* кадров|(работа|работать|устроиться) в вятгу|ваканси", ("Отдел кадров",), ()),
    (r"(потер|утер|украл|дубликат|восстанов)\w* .*(студенческ|студак|студик|зачетк|зачетн)", ("Потерял студенческий",), ()),
    (r"^(?!.*(wi-?fi|вай-? ?фай)).*(парол|логин)|не (могу|получается) (войти|зайти)|учетн\w* запис", ("Забыл логин",), ()),
    (r"мат\w* ?помощ", ("Материальная помощь",), ()),
    (r"на бюджет|бюджетн\w* мест|с платного", ("Перевод на бюджет",), ()),
    (r"(перев[её]?[дс]|перейти|сменить|поменять)\w* .*(групп|направлени|специальност|программ|заочн|факультет)", ("Перевод в другую группу",), ()),
    (r"перезач", (), ("Заявление о перезачете",)),
    (r"диплом\w* с отличием|красн\w* диплом", (), ("Заявление о повторном прохождении промежуточной аттестации",)),
    (r"пересда|хвост|долг|задолженност|не сда[лм]|не успева|продлить сесс|перен\w+ сесс|игппа", ("Не могу сдать сессию",), ()),
    (r"расписани\w* .*(сесси|экзамен)|(когда|во сколько) .*(сесси|экзамен)|^(сесси|экзамен)\w* когда|(ошибк|вопрос)\w* .*расписани", ("Вопрос по расписанию",), ()),
    (r"библиотек|читальн\w* зал|учебник\w* .*(взять|получить|сдать)|(взять|получить|сдать) учебник", ("Библиотека",), ()),
    (r"медпункт|здравпункт|медкабинет|к врачу|медосмотр|флюорограф", ("Медпункт",), ()),
    (r"(на|пройти|место|попасть|устроиться|отчет по|найти) .*практик[уиае]\b|трудоустрой|центр карьер|найти (работу|подработку)|стажировк", ("Практика и",), ()),
    (r"приемн\w* комисси|как поступить|поступлени", ("Поступление",), ()),
    (r"профком|профсоюз", ("Профком",), ()),
    (r"(смен|помен|измен)\w* .*(фамили|паспорт)", (), ("Заявление об изменении фамилии", "Заявление об изменении персональных данных")),
    (r"маткапитал|материнск\w* капитал", (), ("Заявление об оплате обучения за счет средств материнского",)),
    (r"(вернуть|возврат)\w* .*(деньг|денег|средств|оплат)", (), ("Заявление о возврате денежных средств",)),
    (r"справк\w* .*(учусь|учеб|обучени|место|работ)|(взять|получить|заказать|нужна) справк\w*( в вятгу)?$", ("Справка, что я учусь",), ()),
)]
NOISE = set("как где что кто мне мой моя можно нужно надо или для при про это есть куда когда почему зачем сколько какой какая какие"
            " группа группе группу институт институте факультет факультете хочу буду быть если вятгу университет университета университету университете студент студента студенты я ты он не вуза вузу универ вуз находится телефон телефоны номер почта адрес адреса контакты кабинет расположен работает находятся найти сделать получить взять подскажи подскажите скажи скажите пожалуйста".split())
ORDER = "перв втор трет четверт пят шест седьм восьм девят десят".split()
DAYS = "понедельник вторник сред[ауеы] четверг пятниц суббот воскресен".split()
MONTHS = "янв фев мар апр ма[йя] июн июл авг сен окт ноя дек".split()


ABOUT = ("Я ВятГУру, помощник студентов ВятГУ в MAX.\n\n"
         "Главное в приложении: граф тем, краткие конспекты по лекциям и тесты с рейтингом. Видно, как темы связаны и что стоит повторить.\n\n"
         "Здесь, в чате, отвечаю на вопросы: «условия ПГАС», «сколько раз можно пересдать», «пары завтра», «где корпус 5».\n\n"
         "Сервис сделала команда студентов, он не официальный.")
SMALL_TALK = {
    **phrases.TEXTS,
    "thanks": "Пожалуйста! Спрашивайте ещё.",
    "about": ABOUT,
    "hi": "Привет! Спросите меня об учёбе, например: «условия ПГАС» или «сколько раз можно пересдать».",
    "mood": "Всё хорошо, спасибо! Чем помочь с учёбой?",
    "bye": "До встречи! Удачи на парах.",
    "ok": "Хорошо. Если что, спрашивайте.",
    "robot": "Да, я бот. На вопросы о ВятГУ отвечаю по справочнику и документам. Нейросеть помогает, только если вы её разрешили.",
    "here": "Я на связи. Спросите, например: «условия ПГАС» или «сколько раз можно пересдать».",
    "howqueue": "Приём открывают и закрывают преподаватель и староста в приложении ВятГУру, вкладка «Приём». Напишите «приёмы», покажу открытые.",
    "hownotice": "Объявление группе пишет преподаватель в приложении ВятГУру: на экране «Сегодня» кнопка «Написать группе».",
    "howtopic": "Тему занятия ставит преподаватель в приложении ВятГУру: на экране «Сегодня» нажмите на пару.",
    "howsub": "Напишите мне в личку «группа» и шифр, например «группа ИВТб-1301», потом выберите подгруппу. Для официального перевода в другую группу спросите «как перевестись в другую группу».",
    "rude": "Жаль, что не помог. Напишите вопрос чуть подробнее, например «условия ПГАС» или «сколько раз можно пересдать».",
    "joke": "Студент спрашивает: «Можно сдать зачёт завтра?» Преподаватель: «Можно. Но вчера было проще».",
    "tired": "Бывает, сессия выматывает. Сделайте перерыв и отдохните. Если копятся долги, спросите меня про пересдачи или академ.",
    "unwell": "Если плохо себя чувствуете, позвоните 103 или 112. Медпункт ВятГУ: Ломоносова, 16а, корпус 2, (8332) 49-38-49. Если тяжело на душе, не оставайтесь с этим одни: поговорите с тем, кому доверяете.",
}
PHRASES = (
    ("howqueue", r".*(открыть|начать|создать|запланировать|закрыть|закончить) .*(прием|очередь).*"),
    ("hownotice", r".*(отправить|написать|сделать|послать) .*(объявлени|группе\b).*"),
    ("howtopic", r".*(поставить|указать|добавить|поменять) .*тем[уы] .*(пар|заняти|лекци).*"),
    ("howsub", r".*(сменить|поменять|выбрать|изменить) (мою |свою )?(под)?групп[уы]"),
    ("ok", r"ок|окей|хорошо|ясно|понятно|понял|поняла|ладно|круто|класс|супер|отлично|молодец|норм|да|нет|неа|ага|угу|пон|(ты )?(красавчик|умница|лучший|крутой)"),
    ("robot", r"(а )?ты (бот|робот|человек|живой|нейросеть|нейронка|ии|мужчина|женщина|мальчик|девочка|gpt|chatgpt|gigachat|гигачат|алиса)( или .*)?|сколько тебе лет|у тебя есть (чувства|имя)|ты любишь .*"),
    ("here", r"тест|проверка|ты (тут|здесь|работаешь|живой|спишь)|алло|эй|ау|\W*|[а-я]"),
    ("rude", r"(ты )?(тупой|дурак|глупый|плохой|бесполезный|тупишь)( бот)?|(почему|зачем|чего) (ты )?(всегда |постоянно )?(отвечаешь|пишешь) (одно и то же|одинаково|ерунду|бред|чушь)|(почему )?(ты )?не (отвечаешь|понимаешь|помог|помогло)|опять не то|не то|бред|чушь"),
    ("joke", r"(расскажи|скажи|давай|знаешь)( мне| нам)? (анекдот|шутку|что-нибудь смешное)|пошути|анекдот|рассмеши( меня)?"),
    ("tired", r"(я )?(хочу спать|устал|устала|задолбался|задолбалась|ничего не успеваю|надоела учеба|не хочу учиться|скучно|мне скучно)"),
    ("unwell", r"(мне )?(очень )?(плохо|грустно|тяжело|страшно|одиноко)|я (заболел|заболела)|(мне )?плохо себя чувствую|.*(депресси|паническ|паник|тревожно|нервный срыв).*"),
)
TALK = {*SMALL_TALK, "graph", "tests", "rating", "notes", "model", "date", "mygroup", "rooms", "bells", "danger", "outage"}  # на это можно ответить и без группы


def plain(text: str) -> str:
    return " ".join(text.lower().replace("ё", "е").split())


def exact_day(q: str) -> date | str | None:
    """Число из вопроса: «28 декабря», «28.12», «вчера», «в среду на следующей неделе». Неделя целиком: week, thisweek, nextweek. nodate: такого числа нет."""
    today = schedule.today()
    m = re.search(r"\b(\d{1,2})(?:-?го)? (" + "|".join(MONTHS) + r")", q)
    month = next(i for i, x in enumerate(MONTHS, 1) if re.fullmatch(x, m[2])) if m else 0
    m = m or re.search(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?![\d])", q)
    if m:
        near = []
        for year in (today.year - 1, today.year, today.year + 1):  # год не пишут, берём ближайший
            try:
                near.append(date(year, month or int(m[2]), int(m[1])))
            except ValueError:
                pass
        return min(near, key=lambda d: abs(d - today)) if near else "nodate"
    if "вчера" in q:
        return today - timedelta(days=2 if "позавчера" in q else 1)
    monday = today + timedelta(days=7 - today.weekday())
    if re.search(r"следующ\w* недел", q):
        day = next((i for i, d in enumerate(DAYS) if re.search(r"\b" + d, q)), None)
        return "nextweek" if day is None else monday + timedelta(days=day)
    if re.search(r"\bнедел", q) and not any(re.search(r"\b" + d, q) for d in DAYS):
        return "thisweek" if re.search(r"эт\w* недел", q) else "week"
    return None


def intent(question: str) -> str | int | date | None:
    """О чём из умений самого бота спросили: команда, день недели, число, неделя, after (послезавтра). None: вопрос к справочнику."""
    q = clean(question).strip(" ?!.,")
    if section_for(q) or named(q):
        return None
    if re.fullmatch(r"(большое )?(спасибо|спс|благодарю)( большое)?", q):
        return "thanks"
    if re.search(r"(расскажи|скажи|напиши) (мне |нам )?(про|о|об) (себя|себе)|кто ты\b|ты кто\b|^о (боте|тебе|себе)$|что ты такое|как тебя зовут|представься", q):
        return "about"
    talk = next((k for k, ask in PHRASES if re.fullmatch(ask, q)), None) or phrases.guard(q)
    if talk:
        return talk
    if re.search(r"в какой .*групп\w* .*(учусь|состою|числюсь)|в какой (я|мы) групп|(какая|какой) (у меня|моя|я) групп|^моя групп|номер моей групп", q):
        return "mygroup"
    if re.fullmatch(r"(скажи|передай|напиши) (всем |нам |мне )?привет\w*", q):
        return "hi"
    if re.fullmatch(r"(привет\w* )?(как (у тебя )?(дела|жизнь|настроение)|как ты|ты как)", q):
        return "mood"
    if re.fullmatch(r"(пока|до свидания|до встречи|спокойной ночи|хорошего (дня|вечера)|удачи)( всем)?", q):
        return "bye"
    if re.search(r"^(привет|здравствуй|добрый (день|вечер)|хай\b)|что (ты )?(умеешь|можешь)|как (тобой|ботом) пользоваться", q):
        return "help"
    if re.fullmatch(r"(помоги|помогите|команды|help)( мне)?( пожалуйста)?", q):
        return "help"
    if re.search(r"беспилот|бпла|(воздушн|ракетн)\w* (тревог|опасност)", q):
        return "danger"
    system, down = r"(moodle|мудл|кабинет|сайт)\w*", r"(не (работа|открыва|груз|доступ)\w*|упал\w*|лежит|работает ли)"
    if re.search(rf"\b{system} .*{down}|{down} .*\b{system}", q):
        return "outage"
    if re.search(r"свобод\w* .*(аудитор|кабинет)|(аудитор|кабинет)\w* .*свобод", q):
        return "rooms"
    if re.search(r"\bзвонк(и|ов|ам)\b|сколько (длится|идет) пара$|(во сколько|когда) (начина|заканчива|конча)\w* (\d|" + "|".join(ORDER) + r")\w*(-?я)? пара$", q):
        return "bells"
    if re.search(r"^(какие |покажи |есть )?(ли |новые |последние )*объявлени[яе]( группы| преподавател\w*)?$|что (писал|написал)\w* преподавател|^(что|какие|есть) (нового|новости)$|что (нам )?задали|домашн\w* (задани|работ)|\bдз\b", q):
        return "notices"
    if re.search(r"ссылк\w* на чат|чат\w* (моей |нашей )?группы", q):
        return "chat"
    if re.search(r"\bочеред|кто (?!.*(пересда|комисси)).*принимает|открыт\w* прием|прием\w* .*открыт|(сда|защи|запис)\w* .*(лаб|практич)|запис\w* .*защит", q):
        return "queue"
    if re.search(r"экзамен|сесси|зачет|ошибк|вопрос|деканат|работает", q):
        return None
    if re.search(r"пропус|прогул|не (ходить|ходил|хожу|посещ)", q):
        return None
    if re.search(r"(на|пройти|отчет по|место|попасть|устроиться) .*практик[уиае]\b", q) and not re.search(r"сегодня|завтра", q):
        return None
    lesson = re.search(r"\bпар[аыуе]?\b|\bпарах\b|расписани|заняти|\bлекци|\bпрактик", q)
    if not lesson and not re.search(r"^(а )?(что|во сколько|к скольки|ко скольки|куда|когда|есть ли)\b.*(завтра|сегодня|сейчас)", q):
        return None
    if exact := exact_day(q):
        return exact
    if "послезавтра" in q:
        return "after"
    if "завтра" in q:
        return "tomorrow"
    day = next((i for i, d in enumerate(DAYS) if re.search(r"\b" + d, q)), None)
    if day is not None:
        return day
    return "now" if re.search(r"сейчас|следующ|ближайш|идет", q) else "today"


def about_teacher(question: str) -> tuple[list[str], str | int | date] | None:
    """Фамилия и день из вопроса о занятости преподавателя. None: вопрос о другом."""
    q = plain(question).replace(".", " ").strip(" ?!")
    if not re.search(r"преподават|препод\b|препода\b|занятост", q) or not re.search(r"занят|расписани|\bпар[аыу]?\b|\bгде\b|когда|свобод", q):
        return None
    if re.search(r"аудитор|кабинет|корпус|\bпо\b|\bкак\b", q):
        return None
    exact = exact_day(plain(question))
    when = exact if isinstance(exact, date) else "after" if "послезавтра" in q else "tomorrow" if "завтра" in q else next((i for i, d in enumerate(DAYS) if re.search(r"\b" + d, q)), "today")
    skip = r"преподават\w*|препод\w*|занят\w*|расписани\w*|свобод\w*|пар[аыу]?|найти|напиши|покажи|скажи|подскажи|узнать|мне|какая|какие|какое|сколько|где|когда|будет|есть|ли|у|на|в|во|сейчас|сегодня|завтра|послезавтра|пожалуйста|это|этой|день|и|недел\w*|следующ\w*|вчера|позавчера|" + "|".join(d + r"\w*" for d in [*DAYS, *MONTHS])
    words = [w for w in re.findall(r"[а-я-]+", q) if not re.fullmatch(skip, w)]
    return (words, when) if words and len(words[0]) + len(words) > 2 and len(words) <= 3 else None


def where_is(question: str) -> list[str] | None:
    """«Где сейчас Наумович»: слово может оказаться фамилией. Есть ли такой преподаватель, решает таблица занятости."""
    q = plain(question).replace(".", " ").strip(" ?!")
    m = re.fullmatch(r"где (?:сейчас |сегодня |найти |искать )*([а-я-]{4,}(?: [а-я]){0,2})(?: сейчас| сегодня)?", q)
    return m[1].split() if m and not by_rule(q) else None


# ---------- карточки: текст и кнопки со ссылками ----------
def link(text: str, url: str) -> list[dict]:
    return [{"type": "link", "text": text[:100], "url": url}]


def form_card(f: dict) -> tuple[str, list]:
    return f"{f['name']}\nБланк откроется кнопкой ниже.", [link("Бланк: " + f["name"][0].lower() + f["name"][1:], f["url"])]


def help_card(x: dict) -> tuple[str, list]:
    rows = [form_card(f)[1][0] for f in DIRECTORY["forms"] if x["form"] and x["form"] in f["name"]][:3]
    if x.get("url"):
        rows.append(link("Открыть страницу", x["url"]))
    return "\n".join(filter(None, (x["q"], f"{x['where']}. {x['how']}", ", ".join(x["phones"])))), rows + [link("Источник на сайте ВятГУ", x["source"])]


def rule_card(x: dict) -> tuple[str, list]:
    """Выдержка из документа, контакт и кнопки: бланк, документ ВятГУ, источник."""
    rows = [form_card(f)[1][0] for f in DIRECTORY["forms"] if x["form"] and f["name"].startswith(x["form"])][:1]
    about, call = "", ""
    if x["help"]:
        h = next(h for h in DIRECTORY["help"] if h["q"].startswith(x["help"]))
        about, call = f"\n\nВ ВятГУ: {h['where']}. {h['how']}", ", ".join(h["phones"])
        rows += [r for r in help_card(h)[1] if r[0]["text"].startswith("Бланк")]
    if x["local"]:
        rows.append(link(x["local"]["name"], x["local"]["url"]))
    rows += [link("Источник: " + d["name"], d["url"]) for d in x["docs"]]
    source = "Источник: " + "; ".join(d["name"] for d in x["docs"]) + "."
    return f"{x['title']}\n\n{x['text']}{about}" + (f"\n{call}" if call else "") + f"\n\n{source}", rows[:5]


def rule_for(q: str) -> dict | None:
    if re.search(r"\bперев[ео]?[дс]|(перейти|уйти)\w* .*друго|справк|дубликат|студенческ\w* билет|студак|зачетк", q):
        return None  # переводы, справки и документы ведёт справочник
    if re.search(r"(долг|задолженност)\w* .*(обучени|учебу|оплат|договор|общежит)", q):
        return None  # это про деньги, а не про сессию
    return next((x for ask, x in RULE_ASK if ask.search(q)), None)


def faculty_card(f: dict) -> tuple[str, list]:
    room = f", каб. {f['room']}" if f["room"] else ""
    head = f"\n{f['post']}: {f['head']}" if f.get("head") else ""
    return f"{f['name']}{head}\nКорпус {f['building']}, {PLACES[f['building']]['address']}{room}\n{f['phone']}\n{', '.join(f['email'])}", []


def chair_card(c: dict) -> tuple[str, list]:
    head = f"\n{c['post']}: {c['head']}" if c["head"] else ""
    return "\n".join(filter(None, (c["name"] + head, c["where"], c["phone"], ", ".join(c["email"])))), [link("Контакты на сайте ВятГУ", DIRECTORY["sources"]["phones"])]


def dorm_card(x: dict) -> tuple[str, list]:
    return f"Общежитие № {x['n']}\n{x['address']}\n{x['phone']}\nhostel@vyatsu.ru", [link("Контакты на сайте ВятГУ", DIRECTORY["sources"]["phones"])]


def boss(x: dict, call: bool) -> str:
    """Должность и имя, а если спросили об одном человеке, то и как связаться."""
    return f"{x['post']}: {x['name']}" + (f"\n{x['where']}\n{x['phone']}\n{x['email']}" if call and x.get("phone") else "")


def building_card(b: dict) -> tuple[str, list]:
    return f"Корпус {b['n']}\n{b['address']}\n{b['phone']}", []


def okr() -> str:
    x = DIRECTORY["okr"]
    return f"отделе координации работы со студентами: {x['phone']}, корпус {x['building']}, {x['room']}"


def short_names(name: str) -> set[str]:
    words = re.findall(r"\w+", name.lower())
    return {"".join(w[0] for w in words), "".join(w[0] for w in words if w != "и")}


CHAIRS = [(short_names(c["name"].removeprefix("Кафедра ")), c) for c in DIRECTORY["chairs"]]
SHORT = [(short_names(f["name"]) | ({"этф"} if f["name"].startswith("Электротехн") else set()), f) for f in DIRECTORY["faculties"]]


# ---------- разделы ----------
def ask_button(text: str, question: str = "") -> list[dict]:
    """Кнопка отправляет боту вопрос. В общем чате таких кнопок нет, поэтому текст раздела понятен и без них."""
    return [{"type": "callback", "text": text, "payload": question or text.lower()}]


def pairs(*names: tuple[str, str]) -> list[list[dict]]:
    row = [ask_button(*n)[0] for n in names]
    return [row[i:i + 2] for i in range(0, len(row), 2)]


def section(name: str) -> tuple[str, list]:
    d, back, check = DIRECTORY, [ask_button("Все разделы", "справочник")], "Данные с сайта ВятГУ, перед визитом позвоните."
    if name == "menu":
        return ("Справочник ВятГУ. Нажмите раздел или напишите вопрос своими словами.\n\n"
                "• стипендии, пересдачи, академ, отчисление\n• справки и бланки заявлений\n• деканаты, кафедры, корпуса, общежития\n• контакты отделов и ректората",
                pairs(("Стипендии", "какие бывают стипендии"), ("Сессия и долги", ""), ("Справки", ""), ("Бланки", ""), ("Деканаты", ""), ("Кафедры", ""), ("Корпуса", ""), ("Общежития", ""),
                      ("Отделы и телефоны", "контакты"), ("Ректорат", "")))
    if name == "study":
        return ("Сессия и долги. Спросите, например:\n\n• сколько раз можно пересдать\n• не успеваю сдать сессию\n• за что могут отчислить\n• как взять академ\n• как восстановиться",
                pairs(("Пересдачи", "сколько раз можно пересдать"), ("Не успеваю", "не успеваю сдать сессию"), ("Отчисление", "за что могут отчислить"),
                      ("Академ", "как взять академ"), ("Восстановление", "как восстановиться"), ("Пропуски", "пропуски занятий")) + back)
    if name == "certs":
        okr_ = d["okr"]
        return ("Большинство справок заказывают в личном кабинете ВятГУ, раздел «Документы», или по бланку.\n\n• об обучении, по месту требования\n• об оценках и пройденных предметах\n"
                "• об оплате обучения\n• о доходах\n• для военкомата\n• из архива, если вы уже не учитесь\n\n"
                f"Общие вопросы о справках: {okr_['name']}, корпус {okr_['building']}, {okr_['room']}, {okr_['phone']}.",
                pairs(("Об обучении", "справка что я учусь"), ("Об оценках", "справка об оценках"), ("Об оплате", "справка об оплате"), ("О доходах", "справка о доходах"),
                      ("В военкомат", "справка в военкомат"), ("Из архива", "справка из архива")) + [link("Личный кабинет, документы", d["cabinet"])] + back)
    if name == "forms":
        return (f"Бланков на сайте ВятГУ {len(d['forms'])}. Напишите, что нужно, и я дам ссылку, например «бланк на материальную помощь».\n\nЧаще всего ищут:\n• академический отпуск\n"
                "• перевод в другую группу\n• перевод на бюджет\n• материальная помощь\n• дубликат студенческого\n• отчисление по своему желанию\n\nТе же заявления есть в личном кабинете, раздел «Документы».",
                pairs(("Академ", "бланк академический отпуск"), ("Другая группа", "перевод в другую группу"), ("На бюджет", "перевод на бюджет"), ("Матпомощь", "материальная помощь"))
                + [link("Все бланки на сайте ВятГУ", d["sources"]["forms"]), link("Личный кабинет, документы", d["cabinet"])] + back)
    if name == "deans":
        lines = [f"• {f['name']}: корпус {f['building']}" + (f", каб. {f['room']}" if f["room"] else "") + f", {f['phone'].removeprefix('8 ')}" for f in d["faculties"]]
        return "Институты, факультеты и колледж:\n\n" + "\n".join(lines) + f"\n\nПочта и руководитель: напишите, например, «деканат ФАВТ». {check}", [link("Источник на сайте ВятГУ", d["sources"]["contacts"])] + back
    if name == "chairs":
        lines = [f"• {c['name'].removeprefix('Кафедра ')}" for c in d["chairs"]]
        return (f"Кафедр в справочнике {len(lines)}. Напишите «кафедра» и название, пришлю кабинет, телефон и заведующего. Например: «кафедра физики», «кафедра ЭВМ».\n\n" + "\n".join(lines),
                [link("Источник на сайте ВятГУ", d["sources"]["phones"])] + back)
    if name == "buildings":
        return "Корпуса ВятГУ:\n\n" + "\n".join(f"{b['n']}. {b['address']}, {b['phone']}" for b in d["buildings"]) + "\n\nПервая цифра в номере аудитории это корпус: 5-108 значит корпус 5.", [link("Источник на сайте ВятГУ", d["sources"]["contacts"])] + back
    if name == "dorms":
        return ("Общежития ВятГУ:\n\n" + "\n".join(f"{x['n']}. {x['address']}, {x['phone']}" for x in d["dorms"]) + f"\n\nПочта для всех: hostel@vyatsu.ru. Куда идти за заселением: напишите «как получить общежитие». {check}",
                pairs(("Как получить место", "как получить общежитие")) + [link("Источник на сайте ВятГУ", d["sources"]["phones"])] + back)
    x = d["okr"]
    if name == "okr":
        return (f"{x['name']}\nКорпус {x['building']}, {PLACES[x['building']]['address']}, {x['room']}\n{x['phone']}\n{x['email']}\n\nСправки, бланки и общие вопросы об учёбе. {check}",
                [link("Источник на сайте ВятГУ", d["sources"]["okr"])] + back)
    show = sorted((h for h in d["help"] if h["q"] in CONTACTS), key=lambda h: CONTACTS.index(h["q"]))
    return ("Куда обратиться:\n\n" + "\n\n".join([f"Справки и общие вопросы: ОКР, корпус {x['building']}, {x['room']}, {x['phone']}"]
            + [f"{h['q']}: {h['where']}, {", ".join(h["phones"])}" for h in show]) + f"\n\n{check}", pairs(("Деканаты", ""), ("Кафедры", ""), ("Общежития", ""), ("Ректорат", "")) + [link("Все контакты ВятГУ", d["sources"]["phones"])] + back)


CONTACTS = ("Вопрос по расписанию занятий или сессии", "Оплата обучения", "Не работает Moodle, кабинет или почта", "Справка для военкомата, отсрочка", "Общежитие", "Профком студентов", "Библиотека",
            "Медпункт", "Психологическая помощь", "Практика и трудоустройство", "Поступление, приёмная комиссия")
LEAD = r"(?:(?:где|какие|какой|есть|список|все|всех|весь|покажи|дай|открой|раздел|мне|нужн[ыа]|нужен|а|и|посмотреть|перечисли|сколько|найти|учебн\w+|в|справочник)\s+)*"
OF = r"(?:телефоны?|контакты|адреса?|номера|почт[аы]|расположение|карта)\s+"
TAIL = r"(?:\s+(?:вятгу|вуза|универа|университета|есть|в|студентов|студентам|студенту|для|находятся|список|ваши|заявлений|учебные))*"
SECTIONS = [(name, re.compile(LEAD + "(?:" + ask + ")" + TAIL)) for name, ask in (
    ("menu", r"справочник|справка|справочн\w* (?:центр|служба|информация)|поиск|разделы|все разделы|меню справочника"),
    ("study", r"сессия|сессия и долги|долги и сессия|про сессию|экзамены и зачеты"),
    ("certs", r"справки|(?:какие )?справки (?:можно )?(?:получить|взять|заказать|дают|выдают|выдаете)|справки и (?:заявления|документы)|где (?:взять|получить|заказать) справк[иу]"),
    ("forms", r"бланк[иов]*|(?:бланки )?(?:заявлени[яей]|документ(?:ы|ов))|шаблоны(?: заявлений| документов)?|заявление|образцы заявлений"),
    ("deans", rf"(?:{OF})?(?:деканат(?:ы|ов)|факультет(?:ы|ов)|институт(?:ы|ов)|деканы|факультеты и институты|институты и факультеты)"),
    ("chairs", rf"(?:{OF})?кафедр(?:ы|а)?"),
    ("buildings", rf"(?:{OF})?корпус(?:а|ов)|корпус"),
    ("dorms", rf"(?:{OF})?общежити(?:я|й)|(?:{OF})общежития|общаги|(?:адрес|телефон) общаги"),
    ("okr", r"окр|(?:телефон |адрес |контакты |кто такие |что такое )окр|отдел координации(?: работы со студентами)?"),
    ("contacts", r"контакты|телефон(?:ы|ов|ный справочник)|номера(?: телефонов)?|контакты и телефоны|телефоны и контакты|отделы(?: и телефоны)?|контакты отделов|телефоны отделов|адреса|"
                 r"куда (?:мне )?(?:обращаться|обратиться|звонить|позвонить|писать|идти)|с кем связаться|горячая линия|службы"),
)]


def section_for(q: str) -> str | None:
    q = re.sub(r"[^\w\s-]+", " ", q)
    return next((name for name, ask in SECTIONS if ask.fullmatch(" ".join(q.split()))), None)


# ---------- поиск ----------
def bare(text: str) -> str:
    return " ".join(re.findall(r"\w+", plain(text)))


FULL = [(re.sub(r"^заявление (о|об|на) ", "", bare(f["name"])), form_card, f) for f in DIRECTORY["forms"]]
FULL += [(bare(h["q"]), help_card, h) for h in DIRECTORY["help"] if len(h["q"].split()) > 1]
FULL += [(bare(c["name"]), chair_card, c) for c in DIRECTORY["chairs"]]
FULL.sort(key=lambda x: -len(x[0]))


def named(q: str) -> list[tuple[str, list]]:
    """В вопросе стоит полное название бланка, кафедры или записи: его и отдаём, самое длинное из подходящих."""
    q = f" {bare(q)} "
    return next(([card(x)] for name, card, x in FULL if f" {name} " in q), [])


def chair_for(q: str) -> list[tuple[str, list]]:
    if not re.search(r"\bкафедр|\bзав\w*каф", q):
        return []
    words = [w for w in re.findall(r"\w+", q) if not re.match(r"кафедр|завед|зав", w)]
    if found := [c for short, c in CHAIRS if short & {w for w in words if len(w) > 1}]:
        return [chair_card(c) for c in found[:2]]
    want = stems(" ".join(words))
    score = lambda c: sum(any(x.startswith(w) for x in re.findall(r"\w+", plain(c["name"] + " " + c["head"]))) for w in want)  # noqa: E731
    best = max(map(score, DIRECTORY["chairs"]))
    if not want or best * 2 < len(want) or not best:
        return [("Такой кафедры в моём справочнике нет. Напишите «кафедры», покажу список.", [ask_button("Кафедры")])]
    # из равных ближе та, чьё название короче: «кафедра физики» это не «медицинской физики»
    found = sorted((c for c in DIRECTORY["chairs"] if score(c) == best), key=lambda c: len(c["name"]))
    return [chair_card(c) for c in found[:1 if len(found) > 3 or len(want) == best and len(found[0]["name"].split()) - 1 == len(want) else 3]]


def by_rule(q: str) -> list[tuple[str, list]]:
    """Точные признаки: номер аудитории или корпуса, сокращение факультета, известная тема."""
    if x := named(q):
        return x
    room = re.search(r"(?<![\w-])(\d{1,2})-(\d{3}[а-я]?)(?![\w-])", q)
    if room and int(room[1]) in PLACES:
        text, rows = building_card(PLACES[int(room[1])])
        return [(f"Аудитория {room[0]}\n{text}", rows)]
    dorm = re.search(r"общ(?:ежити|аг)\w* ?№? ?(\d{1,2})\b|\b(\d{1,2})(?:-?\w{1,2})? общ(?:ежити|аг)", q)
    k = int(dorm[1] or dorm[2]) if dorm else next((i for i, w in enumerate(ORDER, 1) if re.search(rf"\b{w}\w* общ(ежити|аг)", q)), 0)
    if k:
        return [dorm_card(x) for x in DIRECTORY["dorms"] if x["n"] == k] or [(f"Общежития № {k} в справочнике нет. Напишите «общежития», покажу все адреса.", [ask_button("Общежития")])]
    number = re.search(r"корпус\w* ?№? ?(\d{1,2})\b|\b(\d{1,2})(?:-?\w{1,2})? корпус", q)
    n = int(number[1] or number[2]) if number else next((i for i, w in enumerate(ORDER, 1) if re.search(rf"\b{w}\w* корпус", q)), 0)
    if n in PLACES:
        return [building_card(PLACES[n])]
    if n or room and re.search(r"аудитор|кабинет|\bгде\b", q):
        return [(f"Корпуса {n or int(room[1])} в справочнике нет. Напишите «корпуса», покажу все адреса.", [ask_button("Корпуса")])]
    x, lead = DIRECTORY["rector"], DIRECTORY["vice"]
    if re.search(rf"\bректор(?!ат)|\b{plain(x['name']).split()[0]}", q):
        return [(boss(x, True), [link("Страница на сайте ВятГУ", x["source"])])]
    if re.search(r"проректор|ректорат|руководств\w* (вятгу|вуз|универ)", q) or any(re.search(rf"\b{plain(v['name']).split()[0]}", q) for v in lead["people"]):
        some = [v for v in lead["people"] if re.search(rf"\b{plain(v['name']).split()[0]}", q) or any(
            w[:6] in q for w in re.findall(r"\w{5,}", plain(v["post"]).removeprefix("проректор")) if w[:6] not in ("образо", "деятел") or "проректор по образованию" == plain(v["post"]) and w[:6] == "образо")]
        if re.search(r"учебн", q) and not some:
            some = lead["people"][:1]
        people = some or [{"post": x["post"], "name": x["name"]}, *lead["people"]]
        return [("\n".join(boss(v, len(people) == 1) for v in people), [link("Руководство на сайте ВятГУ", lead["source"])])]
    if x := chair_for(q):
        return x
    words = set(re.findall(r"\w+", q))
    if re.search(r"(адрес|сайт|телефон|позвонить|контакт|расскажи)\w* .*(вятгу|вуза?|вуз|универ\w*)$|главн\w* (корпус|здани)|телефон приемной", q):
        text, rows = building_card(PLACES[1])
        return [(f"{text}\n\nНужен другой корпус, факультет или отдел? Напишите, например: «корпус 5», «деканат ФАВТ», «приёмная комиссия».", rows + [link("Сайт ВятГУ", "https://www.vyatsu.ru")])]
    last = {w[:len(w) - n] for w in words if len(w) > 4 for n in range(3)}  # «Репкин», «Репкина», «Репкину»
    people = [f for f in DIRECTORY["faculties"] if f.get("head") and plain(f["head"]).split()[0] in last]
    if people:
        return [faculty_card(f) for f in people]
    found = [faculty_card(f) for short, f in SHORT if any(len(s) > 2 and s in words for s in short)]
    if not found and re.search(r"декан|дирекц|факультет|институт|колледж", q):
        about = {w[:6] for w in words if len(w) > 5} - {"декана", "дирекц", "факуль", "инстит"}
        found = [faculty_card(f) for f in DIRECTORY["faculties"] if any(w.startswith(tuple(about)) for w in plain(f["name"]).split())]
    if found:
        return found[:2]
    if x := rule_for(q):
        return [rule_card(x)]
    for ask, helps, forms in TOPICS:
        if ask.search(q):
            return ([help_card(next(x for x in DIRECTORY["help"] if x["q"].startswith(h))) for h in helps]
                    + [form_card(next(x for x in DIRECTORY["forms"] if x["name"].startswith(f))) for f in forms])
    return []


def stems(text: str) -> list[str]:
    words = [w for w in re.findall(r"[а-яa-z0-9]+", plain(text)) if w not in NOISE]
    return [w if w.isdigit() or len(w) < 5 else w[:max(4, len(w) - 2)] for w in words if w.isdigit() or len(w) > 2]


def by_words(q: str) -> list[tuple[str, list]]:
    """Сколько слов вопроса встретилось в записи, вопрос и название весят больше описания."""
    if re.match(r"(когда|сколько)\b", q) or "оплат" in q or not re.search(r"[а-я]{3}", q) or re.search(r"истори\w* (вятгу|вуза|универ)", q):  # дат, цен и порядка оплаты в справочнике нет, похожее слово только запутает
        return []
    want, d = stems(q), DIRECTORY
    cards = [(x["q"], f"{x['where']} {x['how']}", help_card, x) for x in d["help"]]
    cards += [(f"{f['name']} деканат факультет", f["institute"], faculty_card, f) for f in d["faculties"]]
    cards += [(f"корпус {b['n']}", b["address"], building_card, b) for b in d["buildings"]]
    cards += [(f"{f['name']} бланк заявление", "", form_card, f) for f in d["forms"]]

    def score(card) -> float:
        a, b = (re.findall(r"[а-яa-z0-9]+", plain(s)) for s in card[:2])
        hit = lambda w, words: w in words if w.isdigit() else any(x.startswith(w) for x in words)  # noqa: E731
        got = [1 if hit(w, a) else 0.4 if hit(w, b) else 0 for w in want]
        return sum(got) if sum(map(bool, got)) * 2 > len(want) else 0

    ranked = sorted(((score(c), -i) for i, c in enumerate(cards)), reverse=True)
    return [cards[-i][2](cards[-i][3]) for s, i in ranked[:3] if s and s >= ranked[0][0] * 0.8]


def by_model(picked: dict) -> list[tuple[str, list]]:
    return ([help_card(DIRECTORY["help"][i]) for i in picked["help"]] + [form_card(DIRECTORY["forms"][i]) for i in picked["forms"]]
            + [faculty_card(DIRECTORY["faculties"][i]) for i in picked["faculties"]])[:3]


def unknown(q: str) -> str:
    """Ответа нет. По вопросу об учёбе даём контакт, на остальное говорим, о чём можно спросить."""
    if q.startswith("/"):
        return "Такой команды я не нашёл. Напишите вопрос обычными словами, например «условия ПГАС», или /help."
    if re.search(r"^(реши|объясни|напиши|сделай|составь|переведи|посчитай|вычисли|придумай|нарисуй|сочини|сколько будет)\b|\d ?[+*/=] ?\d", q):
        return "Готового ответа не нашёл: задачи и тексты я сам не делаю. Подготовиться помогут конспекты и тесты по темам в приложении ВятГУру."
    if re.search(r"вятгу|\bвуз|универ|студент|студак|студенческ|препод|экзамен|зачет|зачислени|оплат|кафедр|декан|факультет|институт|корпус|аудитор|курсов|диплом|учеб|учит|обучени|стипенд|справк|документ|заявлени"
                 r"|сесси|пар[аыу]\b|лекци|практик|куратор|старост|пропуск|распечат|столов|буфет|поесть|вай|wi-?fi|спорт|общаг|общежит|каникул|кабинет|оценк|характеристик|льгот|договор", q):
        return f"Проверенного ответа на это не нашёл, а выдумывать не буду. Точно подскажут в {okr()}."
    return ("Такого не нашёл, я отвечаю про учёбу в ВятГУ. Спросите, например:\n• условия ПГАС\n"
            "• сколько раз можно пересдать\n• как взять академ\n• пары завтра\n• где корпус 5")


def answer(question: str, model=None) -> tuple[str, list]:
    """Текст и кнопки. model(вопрос) это ответ нейросети из talk.ask, его просим, только если готового ответа мало."""
    q, note = clean(question), "Данные с сайта ВятГУ, перед визитом позвоните."
    if name := section_for(q):
        return section(name)
    exact = named(q)
    rule, found = None if exact else rule_for(q), exact or by_rule(q)
    ready = rule is not None and len(found) == 1 and found[0][0].startswith(rule["title"] + "\n\n")
    if not found and re.search(r"\b(декан|дирекци)", q) and len(stems(q)) < 3:  # «кто декан», «как позвонить в деканат»
        return "Деканат какого факультета? Напишите, например: деканат ФАВТ.", [ask_button("Все деканаты", "деканаты")]
    # «Дадут ли ПГАС, если есть тройка»: выдержка подойдёт, но прямой ответ удобнее
    picked = model(question) if model and (not found or ready and len(q.split()) > 5) else None
    if picked and picked["reply"]:
        rows = [link("Источник: " + d["name"], d["url"]) for r in RULES if r["id"] in picked["rules"] for d in r["docs"]]
        cards = [] if picked["rules"] else by_model(picked)
        text = "\n\n".join([picked["reply"], *(t for t, _ in cards)])
        about = (f"Ответила нейросеть по выдержкам из документов. Точно подскажут в {okr()}." if picked["rules"] else "Ответила нейросеть, она может ошибаться.")
        return f"{text}\n\n{about}", (rows + [row for _, r in cards for row in r])[:6]
    if ready:
        if re.search(r"сколько .*(плат|руб|получ|дают)|размер|сумм|как(ая|ой) .*(выплат|сумм)", q):  # спросили про деньги: сумма первой
            size = next((x for x in rule["text"].split("\n") if x.startswith("Размер")), "")
            if size:
                found = [(found[0][0].replace("\n" + size, "", 1).replace("\n\n", f"\n{size}\n\n", 1), found[0][1])]
        text = found[0][0]
        if any(d["name"].startswith(("Приказ", "Закон")) for d in rule["docs"]):  # чтобы федеральное правило не приняли за правило ВятГУ
            text = text.replace("\n\n", "\n\nУсловия общие для вузов России, у ВятГУ могут быть свои уточнения.\n\n", 1)
        return f"{text}\n\nПорядок в ВятГУ уточните " + ("по телефону выше." if rule["help"] else f"в {okr()}."), found[0][1]
    if not found and picked:
        found = by_model(picked) or [rule_card(r) for r in RULES if r["id"] in picked["rules"]][:1]
        if found:
            note = "Записи подобрала нейросеть, сами данные с сайта ВятГУ. Перед визитом позвоните."
    found = found or by_words(q)
    if not found and re.fullmatch(r"(где |телефон |адрес |какой )*(факультет|институт)\w* [\w\s-]+", q):
        return "Такого факультета или института в справочнике нет. Напишите «деканаты», покажу весь список.", [ask_button("Все деканаты", "деканаты")]
    if not found:
        return unknown(q), []
    text = "\n\n".join(t for t, _ in found)
    if text.endswith(("покажу все адреса.", "покажу список.")):  # записи нет, источник указывать не у чего
        return text, found[0][1]
    if all("Бланк откроется" in t for t, _ in found):  # у бланка своего телефона нет
        text += f"\n\nКуда нести и что приложить, уточните в {okr()}."
    return f"{text}\n\n{note}", [row for _, rows in found for row in rows][:6]
