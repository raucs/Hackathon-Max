"""Ответы бота на вопросы обычными словами.

Правил ВятГУ бот не сочиняет: он узнаёт тему вопроса и показывает запись из app/directory.json, где у каждой
есть источник на сайте вуза. Не нашлось, так и говорит и даёт телефон отдела, который работает со студентами.
"""
import json
import re

from . import config

DIRECTORY = json.loads((config.ROOT / "app" / "directory.json").read_text(encoding="utf-8"))
PLACES = {b["n"]: b for b in DIRECTORY["buildings"]}
# Как спрашивают студенты → начала названий записей: «что сделать» и бланки. Берётся первая подошедшая строка.
TOPICS = [(re.compile(ask), help_, forms) for ask, help_, forms in (
    (r"восстанов\w* (в|после|на учеб|на обуч)|восстановиться|восстановлени\w* (в|после)|отчислили", (), ("Заявление о восстановлении в число обучающихся ФГБОУ ВО \"Вятский государственный университет\"",)),
    (r"(перев[её]?[дс]|перейти|уйти)\w*.*друго\w* (вуз|универ|институт)", (), ("Заявление об отчислении из ФГБОУ ВО «ВятГУ» в порядке перевода",)),
    (r"перев[её]?[дс]\w* (в|к вам в) (вятгу|вятский)", (), ("Заявление о зачислении в порядке перевода",)),
    (r"отчислиться|отчисл[яю]\w*сь|(как|заявлени|бланк|документ)\w* .*отчислени|по собственному|забрать документы|(брос|уйти|уход)\w* (из |с )?(учеб|вуз|универ|вятгу)", (), ("Заявление об отчислении по инициативе обучающегося",)),
    (r"академ(?!ическ)|академическ\w* отпуск", ("Академический отпуск",), ()),
    (r"беремен|декрет|по уходу за реб", (), ("Заявление о предоставлении отпуска по беременности и родам", "Заявление о предоставлении отпуска по уходу за ребенком")),
    (r"военк|военн|отсрочк|арми[юия]", ("Справка для военкомата",), ()),
    (r"справк\w* .*(оценк|предмет|период)", ("Справка об оценках",), ()),
    (r"справк\w* .*доход", (), ("Заявление о предоставлении справки о доходах",)),
    (r"справк\w* .*оплат", (), ("Заявление на выдачу справки, подтверждающей оплату",)),
    (r"(потер|утер|украл|дубликат|восстанов)\w* .*(студенческ|студак|студик|зачетк|зачетн)", ("Потерял студенческий",), ()),
    (r"парол|логин|не (могу|получается) (войти|зайти)|учетн\w* запис", ("Забыл логин",), ()),
    (r"соц\w* стип|стип\w* .*малоимущ", ("Социальная стипендия",), ()),
    (r"повышен\w* .*стип|пгас|стип\w* .*повышен", ("Повышенная академическая",), ()),
    (r"стипенд|стипух|степух", ("Социальная стипендия", "Повышенная академическая"), ()),
    (r"мат\w* ?помощ", ("Материальная помощь",), ()),
    (r"на бюджет|бюджетн\w* мест|с платного", ("Перевод на бюджет",), ()),
    (r"(перев[её]?[дс]|перейти|сменить|поменять)\w* .*(групп|направлени|специальност|программ|заочн|факультет)", ("Перевод в другую группу",), ()),
    (r"диплом\w* с отличием|красн\w* диплом", (), ("Заявление о повторном прохождении промежуточной аттестации",)),
    (r"пересда|хвост|долг|задолженност|не сда[лм]|не успева|продлить сесс|перен\w+ сесс|игппа", ("Не могу сдать сессию",), ()),
    (r"расписани\w* .*(сесси|экзамен)|(когда|во сколько) .*(сесси|экзамен)|(ошибк|вопрос)\w* .*расписани", ("Вопрос по расписанию",), ()),
    (r"общаг|общежит|заселени|поселени|студгородок", ("Общежитие",), ()),
    (r"профком|профсоюз", ("Профком",), ()),
    (r"(смен|помен|измен)\w* .*(фамили|паспорт)", (), ("Заявление об изменении фамилии", "Заявление об изменении персональных данных")),
    (r"маткапитал|материнск\w* капитал", (), ("Заявление об оплате обучения за счет средств материнского",)),
    (r"(вернуть|возврат)\w* .*(деньг|денег|средств|оплат)", (), ("Заявление о возврате денежных средств",)),
    (r"справк\w* .*(учусь|учеб|обучени|место|работ)|(взять|получить|заказать|нужна) справк\w*( в вятгу)?$", ("Справка, что я учусь",), ()),
)]
NOISE = set("как где что кто мне мой моя можно нужно надо или для при про это есть куда когда почему зачем сколько какой какая какие"
            " группа группе группу институт институте факультет факультете хочу буду быть если вятгу университет универ вуз находится найти сделать получить взять подскажи подскажите скажи скажите пожалуйста".split())
ORDER = "перв втор трет четверт пят шест седьм восьм девят десят".split()
DAYS = "понедельник вторник сред[ауеы] четверг пятниц суббот воскресен".split()


ABOUT = ("Я ВятГУру, помощник студентов ВятГУ в MAX. Показываю пары и темы занятий, говорю, кто принимает защиты и какая очередь, "
         "нахожу преподавателя и отвечаю на вопросы об учёбе по справочнику вуза.\n\n"
         "Например: «пары завтра», «занятость преподавателя Иванов на среду», «как взять академ», «декан ФАВТ».\n\n"
         "Меня сделала команда студентов, это не официальный сервис университета.")
SMALL_TALK = {
    "thanks": "Пожалуйста! Спрашивайте ещё.",
    "about": ABOUT,
    "hi": "Привет! Подскажу пары, приёмы и дела в вузе. Спросите, например: «какие пары завтра».",
    "mood": "Всё хорошо, спасибо! Чем помочь с учёбой?",
    "bye": "До встречи! Удачи на парах.",
}
TALK = {*SMALL_TALK, "app", "mygroup"}  # на это можно ответить и без группы


def plain(text: str) -> str:
    return " ".join(text.lower().replace("ё", "е").split())


def intent(question: str) -> str | int | None:
    """О чём из умений самого бота спросили: команда, номер дня недели, after (послезавтра). None: вопрос к справочнику."""
    q = plain(question).strip(" ?!.")
    if re.fullmatch(r"(большое )?(спасибо|спс|благодарю)( большое)?", q):
        return "thanks"
    if re.search(r"(расскажи|скажи|напиши) (мне |нам )?(про|о|об) (себя|себе)|кто ты\b|ты кто\b|кто тебя (сделал|создал)|^о (боте|тебе|себе)$|что ты такое|как тебя зовут|представься", q):
        return "about"
    if re.search(r"в какой .*групп\w* .*(учусь|состою|числюсь)|в какой (я|мы) групп|(какая|какой) (у меня|моя|я) групп|^моя групп|номер моей групп", q):
        return "mygroup"
    if re.fullmatch(r"(скажи|передай|напиши) (всем |нам |мне )?привет\w*", q):
        return "hi"
    if re.fullmatch(r"(привет\w* )?(как (у тебя )?(дела|жизнь|настроение)|как ты|ты как)", q):
        return "mood"
    if re.fullmatch(r"(пока|до свидания|до встречи|спокойной ночи|хорошего (дня|вечера))( всем)?", q):
        return "bye"
    if re.search(r"^(привет|здравствуй|добрый (день|вечер)|хай\b)|что (ты )?(умеешь|можешь)|как (тобой|ботом) пользоваться", q):
        return "help"
    if re.search(r"конспект|пройти тест|граф\w* (тем|конспект|знани)", q):
        return "app"
    if re.search(r"^(какие |покажи |есть )?(ли |новые |последние )*объявлени[яе]( группы| преподавател\w*)?$|что (писал|написал)\w* преподавател", q):
        return "notices"
    if re.search(r"ссылк\w* на чат|чат\w* (моей |нашей )?группы", q):
        return "chat"
    if re.search(r"\bочеред|кто .*принимает|открыт\w* прием|прием\w* .*открыт|(сда|защи|запис)\w* .*(лаб|практич)", q):
        return "queue"
    if re.search(r"экзамен|сесси|зачет|ошибк|вопрос|деканат|работает", q):
        return None
    lesson = re.search(r"\bпар[аыуе]?\b|\bпарах\b|расписани|заняти|\bлекци|\bпрактик", q)
    if not lesson and not re.search(r"^(а )?(что|во сколько|к скольки|ко скольки|куда|когда|есть ли)\b.*(завтра|сегодня|сейчас)", q):
        return None
    if "послезавтра" in q:
        return "after"
    if "завтра" in q:
        return "tomorrow"
    day = next((i for i, d in enumerate(DAYS) if re.search(r"\b" + d, q)), None)
    if day is not None:
        return day
    return "now" if re.search(r"сейчас|следующ|ближайш|идет", q) else "today"


def about_teacher(question: str) -> tuple[list[str], str | int] | None:
    """Фамилия и день из вопроса о занятости преподавателя. None: вопрос о другом."""
    q = plain(question).replace(".", " ").strip(" ?!")
    if not re.search(r"преподават|препод\b|препода\b|занятост", q) or not re.search(r"занят|расписани|\bпар[аыу]?\b|\bгде\b|когда|свобод", q):
        return None
    if re.search(r"аудитор|кабинет|корпус|\bпо\b|\bкак\b", q):
        return None
    when = "after" if "послезавтра" in q else "tomorrow" if "завтра" in q else next((i for i, d in enumerate(DAYS) if re.search(r"\b" + d, q)), "today")
    skip = r"преподават\w*|препод\w*|занят\w*|расписани\w*|свобод\w*|пар[аыу]?|найти|напиши|покажи|скажи|подскажи|узнать|мне|какая|какие|какое|сколько|где|когда|будет|есть|ли|у|на|в|во|сейчас|сегодня|завтра|послезавтра|пожалуйста|это|день|и|недел\w*|" + "|".join(d + r"\w*" for d in DAYS)
    words = [w for w in re.findall(r"[а-я-]+", q) if not re.fullmatch(skip, w)]
    return (words, when) if words and len(words[0]) + len(words) > 2 and len(words) <= 3 else None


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


def faculty_card(f: dict) -> tuple[str, list]:
    room = f", каб. {f['room']}" if f["room"] else ""
    head = f"\n{f['post']}: {f['head']}" if f.get("head") else ""
    return f"{f['name']}{head}\nКорпус {f['building']}, {PLACES[f['building']]['address']}{room}\n{f['phone']}\n{', '.join(f['email'])}", []


def building_card(b: dict) -> tuple[str, list]:
    return f"Корпус {b['n']}\n{b['address']}\n{b['phone']}", []


def okr() -> str:
    x = DIRECTORY["okr"]
    return f"отделе координации работы со студентами: {x['phone']}, корпус {x['building']}, {x['room']}"


def short_names(name: str) -> set[str]:
    words = re.findall(r"\w+", name.lower())
    return {"".join(w[0] for w in words), "".join(w[0] for w in words if w != "и")}


SHORT = [(short_names(f["name"]) | ({"этф"} if f["name"].startswith("Электротехн") else set()), f) for f in DIRECTORY["faculties"]]


# ---------- поиск ----------
def by_rule(q: str) -> list[tuple[str, list]]:
    """Точные признаки: номер аудитории или корпуса, сокращение факультета, известная тема."""
    room = re.search(r"(?<![\w-])(\d{1,2})-(\d{3}[а-я]?)(?![\w-])", q)
    if room and int(room[1]) in PLACES:
        text, rows = building_card(PLACES[int(room[1])])
        return [(f"Аудитория {room[0]}\n{text}", rows)]
    number = re.search(r"корпус\w* ?№? ?(\d{1,2})\b|\b(\d{1,2})(?:-?\w{1,2})? корпус", q)
    n = int(number[1] or number[2]) if number else next((i for i, w in enumerate(ORDER, 1) if re.search(rf"\b{w}\w* корпус", q)), 0)
    if n in PLACES:
        return [building_card(PLACES[n])]
    if re.search(r"\bректор", q):
        x = DIRECTORY["rector"]
        return [(f"{x['post']}: {x['name']}", [link("Страница на сайте ВятГУ", x["source"])])]
    words = set(re.findall(r"\w+", q))
    last = {w[:len(w) - n] for w in words if len(w) > 4 for n in range(3)}  # «Репкин», «Репкина», «Репкину»
    people = [f for f in DIRECTORY["faculties"] if f.get("head") and plain(f["head"]).split()[0] in last]
    if people:
        return [faculty_card(f) for f in people]
    found = [faculty_card(f) for short, f in SHORT if any(len(s) > 2 and s in words for s in short)]
    if not found and re.search(r"декан|дирекц|факультет|институт", q):
        named = {w[:6] for w in words if len(w) > 5} - {"декана", "дирекц", "факуль", "инстит"}
        found = [faculty_card(f) for f in DIRECTORY["faculties"] if any(w.startswith(tuple(named)) for w in plain(f["name"]).split())]
    if found:
        return found[:2]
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
    if re.match(r"(когда|сколько)\b", q):  # дат и цен в справочнике нет, похожее слово только запутает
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


def by_model(picked: dict | None) -> list[tuple[str, list]]:
    if not picked:
        return []
    return ([help_card(DIRECTORY["help"][i]) for i in picked["help"]] + [form_card(DIRECTORY["forms"][i]) for i in picked["forms"]]
            + [faculty_card(DIRECTORY["faculties"][i]) for i in picked["faculties"]])[:3]


def answer(question: str, model=None) -> tuple[str, list]:
    """Текст и кнопки. model(вопрос) выбирает номера записей, её зовём, только если тему не узнали сами."""
    q, note = plain(question), "Данные с сайта ВятГУ, перед визитом позвоните."
    if stems(q) and all(w.startswith(("декан", "дирекц")) for w in stems(q)):
        return "Деканат какого факультета? Напишите, например: деканат ФАВТ.", []
    found = by_rule(q)
    if not found and model:
        found = by_model(model(question))
        if found:
            note = "Записи подобрала нейросеть, сами данные с сайта ВятГУ. Перед визитом позвоните."
    found = found or by_words(q)
    if not found:
        return f"В справочнике такого не нашёл. Попробуйте другими словами или спросите в {okr()}.", []
    text = "\n\n".join(t for t, _ in found)
    if all("Бланк откроется" in t for t, _ in found):  # у бланка своего телефона нет
        text += f"\n\nКуда нести и что приложить, уточните в {okr()}."
    return f"{text}\n\n{note}", [row for _, rows in found for row in rows][:6]
