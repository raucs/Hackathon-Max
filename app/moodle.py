"""Темы лекций из Moodle через его веб-службу, ту же, которой пользуется мобильное приложение Moodle.

История: при запуске и дальше раз в шесть часов читаем все курсы учётки, в том числе прошлых семестров,
и берём из них названия тем (load_history).

Пока идёт лекция, раз в минуту смотрим в курс этого предмета. Тема берётся из раздела, у которого
в названии или описании стоит дата лекции, а если такого нет, из раздела, который преподаватель
выделил в курсе («Выделить» в меню раздела).

Файлы лекции скачиваем, только когда студент сам попросил об этом в теме (lecture).
"""
import html
import json
import logging
import re
import time
from datetime import datetime
from pathlib import PurePath
from urllib.parse import urlsplit

import httpx

from . import config, extract, schedule, split, topics
from .db import connect, tx

log = logging.getLogger("moodle")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
LATE = 3 * 3600  # Moodle бывает недоступен: пробуем ещё три часа после лекции
_state = {"token": "", "user": 0}
_checked: dict[tuple, float] = {}
_history = {"next": 0.0, "state": "loading", "text": ""}
_choices: dict[str, tuple[float, list[str]]] = {}


class MoodleError(Exception):
    pass


def enabled() -> bool:
    return bool(config.MOODLE_URL.startswith("https://") and config.MOODLE_GROUP
                and (config.MOODLE_TOKEN or (config.VYATSU_LOGIN and config.VYATSU_PASSWORD)))


def _code(e: Exception, asked: str) -> str:
    """asked: какой запрос не удался, для журнала. Данные запроса сюда не передаём: в них пароль и ключ.

    Название сбоя. У ответа с ошибкой важен код: 503 это техработы, а 404 неверный адрес."""
    if not isinstance(e, httpx.HTTPStatusError):
        log.warning("Moodle, запрос %s: %s", asked, type(e).__name__)
        return type(e).__name__
    log.warning("Moodle, запрос %s: код ответа %s%s", asked, e.response.status_code, f", перенаправляет на {urlsplit(e.response.headers['location']).netloc or 'другую страницу'}"
                if e.response.headers.get("location") else "")
    return f"http{e.response.status_code}"


def _post(path: str, data: dict, wait: int = 60):
    try:
        r = httpx.post(config.MOODLE_URL + path, data=data, timeout=wait, headers={"User-Agent": "vyatguru"})
        r.raise_for_status()
        out = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise MoodleError(_code(e, data.get("wsfunction") or path)) from e
    if isinstance(out, dict) and (out.get("exception") or out.get("error")):
        raise MoodleError(str(out.get("errorcode") or "отказ"))
    return out


def _login() -> None:
    if time.time() < _state.get("blocked", 0):  # повторы с неверным паролем заблокировали бы учётку
        raise MoodleError("invalidlogin")
    try:
        _get_token()
    except MoodleError as e:
        if str(e) == "invalidlogin":
            _state["blocked"] = time.time() + 3600
        raise


def _get_token() -> None:
    _state["token"] = config.MOODLE_TOKEN or _post("/login/token.php", {
        "username": config.VYATSU_LOGIN, "password": config.VYATSU_PASSWORD, "service": "moodle_mobile_app"})["token"]
    _state["user"] = call("core_webservice_get_site_info")["userid"]


def call(function: str, wait: int = 60, **params):
    if not _state["token"]:
        _login()
    try:
        return _post("/webservice/rest/server.php",
                     {"wstoken": _state["token"], "wsfunction": function, "moodlewsrestformat": "json", **params}, wait)
    except MoodleError as e:
        if str(e) == "invalidtoken":  # срок ключа вышел, в следующий раз получим новый
            _state["token"] = ""
        raise


def _words(s: str) -> list[str]:
    return re.findall(r"[a-zа-я0-9]+", html.unescape(s).lower().replace("ё", "е"))


def pick_course(courses: list[dict], subject: str) -> dict | None:
    """Курс, в названии которого есть все слова предмета. Из нескольких берём самый точный, затем самый новый."""
    need = set(_words(subject))
    fit = [c for c in courses if need and need <= set(_words(c["fullname"]))]
    if not fit:  # «Экономика организаций (предприятий)» в Moodle может называться «Экономика организации»
        # «защита информации» и «обеспечение информационной безопасности» в названиях предметов одно и то же
        same = {"защита": "безопа", "защиты": "безопа", "обеспе": ""}
        stem = lambda words: {same.get(w[:6], w[:6]) for w in words if len(w) > 2} - {""}  # noqa: E731
        near = stem(need)
        share = lambda c: len(near & (own := stem(_words(course_name(c["fullname"]))))) / max(len(near | own), 1)  # noqa: E731
        fit = [c for c in courses if share(c) >= 0.6]
    return min(fit, key=lambda c: (len(_words(c["fullname"])), -(c.get("startdate") or 0)), default=None)


def _plain(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|h\d)>", "\n", s or "")
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")


_DATE = rf"\d{{1,2}}\.\d{{2}}(?:\.\d{{2,4}})?(?:\s*г\.?)?|\d{{1,2}}\s+(?:{'|'.join(MONTHS)})(?:\s+\d{{4}})?"


def _has_day(text: str, day: str) -> bool:
    y, m, d = map(int, day.split("-"))
    return bool(re.search(rf"(?<![\d.])0?{d}\.{m:02d}(?:\.(?:{y}|{y % 100:02d}))?(?!\.?\d)", text)
                or re.search(rf"(?<!\d)0?{d}\s+{MONTHS[m - 1]}(?!\s+(?!{y})\d{{4}})", text.lower()))


# В курсах ВятГУ у разделов бывают коды занятий: «Л1.2» лекция, «П3.2» практика, «С1.1» самостоятельная работа
_LECTURE_CODE = re.compile(r"\W*(?:Лекция\s+)?Л\s?\d+(?:\.\d+)*(?!\w)")
_OTHER_CODE = re.compile(r"\W*(?:(?:[РПСЗЭКPC3K]|КВР|КР|ЛР|ЛЗ|ПЗ|ПР|СРС?|ТР|ТК)\s?\d+(?:\.\d+)*(?!\w)|(?:[РПСЗЭ]|КВР|ЛР|ПЗ|СРС?)\s+[А-ЯЁ])")


def only_lectures(sections: list[dict]) -> list[dict]:
    """Разделы, в которых может быть тема лекции. Если лекции в курсе помечены кодом, берём только их."""
    seen = [s for s in sections if s.get("uservisible", True)]
    coded = [s for s in seen if _LECTURE_CODE.match(_plain(s.get("name", "")))]
    return coded or [s for s in seen if not _OTHER_CODE.match(_plain(s.get("name", "")))]


def section_title(section: dict) -> str:
    """Название темы без даты и слова «Лекция 5». Если от названия ничего не осталось, первая строка описания."""
    for line in [_plain(section.get("name", "")), *_plain(section.get("summary", "")).split("\n")]:
        line = re.sub(r"^\W*(?:[А-ЯЁ]{1,3}\s?\d+(?:\.\d+)+(?!\w)\.?|Л\s?\d+(?!\w)\.?|(?i:модуль)\s*№?\s*\d+[\d.]*|\d+(?:(?:\.\d+)+\.?|[.)])(?=\s))\s*", "", line)
        line = re.sub(_DATE, " ", line, flags=re.I)
        line = re.sub(r"(?i)^[\s\W]*(?:(?:(?:видео)?лекция|лекции(?=\s*(?:№\s*)?\d)|тема|раздел|неделя|занятие|глава|topic|section|week)(?!\w)\s*(?:№\s*)?[\d.]*(?:\s*[-–—,]\s*\d+(?![\w-]))*)+", "", line)
        line = " ".join(re.sub(r"\(\s*\)", " ", line).split()).strip(" -–—.,:;")
        if len(re.findall(r"[^\W\d_]", line)) >= 3:
            return line[:120]
    return ""


def pick_topic(sections: list[dict], marker: int, day: str, used: set[str]) -> str:
    """used: темы прошлых лекций. Забытое выделение не должно повторить вчерашнюю тему."""
    seen = [s for s in only_lectures(sections) if s.get("section")]
    for s in seen:
        if _has_day(_plain(s.get("name", "")) + "\n" + _plain(s.get("summary", "")), day):
            title = section_title(s)
            if title:
                return title
    title = next((section_title(s) for s in seen if marker and s["section"] == marker), "")
    return "" if title.lower() in used else title


def course_sections(subject: str) -> tuple[dict | None, list[dict]]:
    """Курс предмета и его разделы. Нет подходящего курса: (None, [])."""
    if not _state["token"]:
        _login()
    courses = call("core_enrol_get_users_courses", userid=_state["user"], returnusercount=0)
    course = pick_course([c for c in courses if c["id"] not in _state.get("past", ())], subject)
    if not course:
        return None, []
    return course, call("core_course_get_contents", courseid=course["id"],
                        **{"options[0][name]": "excludemodules", "options[0][value]": "1"})


# разделы, в которых нет темы: объявления, контроль, списки материалов
_SERVICE = re.compile(r"""(?xi)^(?:общ(?:ее|ая\ информация|ие\ сведения)\b | новост | объявлени | форум | о\ курсе | информация\b | сведения\b
  | введение$ | заняти[ея]$ | содержание\ (?:дисциплины|курса|модуля) | анкет | обратная\ связь | о\ (?:модуле|дисциплине) | вводн\w+\ (?:раздел|часть)
  | общие\ материалы | подготовка\ (?:к\b|и\ прохождение|выпускной) | сдача\ | выпускная\ квалификац | документы\ по | модули\b | норматив\w*\ гто | раздел$ | модуль$ | дисциплина$ | лекци(?:и|онн) | теори[яи]$ | теоретическ\w+\ (?:материал|част|раздел)\w* | практика$ | практическ\w+\ (?:заняти|работ|задани|част|материал)\w*
  | лабораторн | семинар | самостоятельн | контрольн | контроль(?:\ знаний)?$ | итогов | промежуточн | текущ | экзамен | зач[её]т
  | тест(?:ы|ирование)?$ | тесты?\ | (?:\w+\ )?литература$ | список | учебн | методическ | (?:дополнительн|полезн)\w+\ (?:материал|ссылк|информац|литератур)\w*
  | материалы\b | вопросы | билеты | курсов(?:ая|ой|ые|ое)\b | рабочая\ программа | рпд\b | фос\b | преподавател | посещаемость | журнал\b
  | задани[ея]\b | консультаци | вебинар | записи\b | аттестаци | аннотация | глоссарий | чат\b | новый\ раздел | new\ section
  | презентаци[ия]$ | документы?$ | оценки$ | оценивание | отч[её]т | файлы | ссылки | календар | архив$ | расписание)""")
# курсы без лекций целиком: физкультура, практики, итоговая аттестация, объявления для студентов
_NO_LECTURES = re.compile(r"""(?xi)физическ\w+\ (?:культур|подготовк) | физкультур | физ\.\s?культур | общефизическ | \bофп\b | элективн.*\bспорт | ^практика(?:$|\ (?:по\b|учебн|производств|преддиплом))
  | ^(?:учебная|производственная|преддипломная|технологическая|эксплуатационная|ознакомительная|проектн\w+|научно\S*)\b.*\bпрактика\b
  | итогов\w+\ аттестаци | ^гиа\b | ^проверка\ остаточных\ знаний | выпускн\w+\ квалификационн | ^информация\ для\ (?:студент|обучающ)""")
_PART = re.compile(r"(?i)\W*модуль\s*№?\s*\d")  # «Модуль 1. Линейная алгебра» обычно заголовок над лекциями
_LECTURES = re.compile(r"(?i)лекци|теори|теоретическ|конспект")
_READABLE = {"resource", "page", "book", "lesson", "url", "folder", "imscp", "scorm", "h5pactivity"}


def course_topics(sections: list[dict]) -> list[tuple[str, str]]:
    """[(ключ, тема)] по порядку курса. Если раздел называется просто «Лекции», темы берём из названий материалов в нём."""
    out: dict[str, tuple[str, str]] = {}
    parts: dict[str, tuple[str, str]] = {}
    for s in only_lectures(sections):
        title = section_title(s) if s.get("section") else ""
        if title and not _SERVICE.match(title):
            part = _PART.match(_plain(s.get("name", "")))
            (parts if part else out).setdefault(title.lower(), (f"s{s.get('id', s['section'])}", title))
            if not part:
                continue
        for m in s.get("modules") or []:
            if _OTHER_CODE.match(_plain(m.get("name", ""))):
                continue
            name = re.sub(r"(?i)\.(?:pdf|pptx?|docx?|odt|odp|djvu|zip|rar|mp4)$", "", _plain(m.get("name", "")).strip())
            if m.get("modname") not in _READABLE or not m.get("uservisible", True):
                continue
            if re.match(r"(?i)\W*(?:лекция|лекции\s*(?:№\s*)?\d|тема)\b", name) or _LECTURES.search(_plain(s.get("name", ""))):
                found = section_title({"name": name})
                if found and not _SERVICE.match(found):
                    out.setdefault(found.lower(), (f"m{m['id']}", found))
    # заголовки модулей нужны, только если без них от курса почти ничего не остаётся
    return [*parts.values(), *out.values()] if len(parts) > len(out) else list(out.values())


_LAB, _PRACTICE = re.compile(r"(?i)\W*(?:ЛР|ЛЗ)\s?\d|\W*лаб"), re.compile(r"(?i)\W*(?:П|P|ПЗ|ПР)\s?\d|\W*(?:практи|семинар)")


def course_work(sections: list[dict]) -> dict[str, list[str]]:
    """Темы практик и лабораторных по порядку курса: из названий разделов с кодом «П1.2», «ЛР3» и из заданий."""
    out: dict[str, dict[str, None]] = {"practice": {}, "lab": {}}
    for s in sections:
        if not s.get("uservisible", True):
            continue
        name = _plain(s.get("name", ""))
        kind = "lab" if _LAB.match(name) else "practice" if _PRACTICE.match(name) else ""
        title = section_title({"name": _OTHER_CODE.sub("", name, count=1)}) if kind else ""
        if title and not _SERVICE.match(title):
            out[kind][title] = None
            continue
        for m in s.get("modules") or []:
            work = " ".join(_plain(m.get("name", "")).split())
            if m.get("modname") != "assign" or not m.get("uservisible", True) or not work:
                continue
            of = "lab" if _LAB.match(work) else "practice" if _PRACTICE.match(work) else kind or "practice"
            out[of][work[:120]] = None
    return {k: list(v) for k, v in out.items() if v}


def course_name(fullname: str) -> str:
    """Название предмета без шифров групп, кодов направлений и годов."""
    full = " ".join(_plain(fullname).split())
    s = re.sub(r"\([^()]*\)|\[[^\]]*\]|\b\d{2}\.\d{2}\.\d{2}\b|\b20\d\d(?:\s*[-/–]\s*(?:20)?\d\d)?\b(?:\s*(?:(?:уч\.?|учебный)\s*)?(?:год|г\.?)(?!\w))?"
               r"|\b[А-ЯЁа-яё]{2,6}-\d{3,4}(?:-\d\d)*\b", " ", full)
    s = " ".join(s.replace("_", " ").split()).strip(" -–—.,:;/|")
    return (s if len(s) >= 3 else full)[:120]


def term(start: int) -> str:
    if not start:
        return ""
    d = datetime.fromtimestamp(start, topics.MSK)
    if d.month == 1:  # январская сессия относится к осеннему семестру
        return f"осень {d.year - 1}"
    return f"{'осень' if d.month >= 8 else 'весна'} {d.year}"


def course_term(course: dict, current: bool) -> str:
    """Семестр предмета. Надёжно известен только текущий, по расписанию: дате начала в Moodle ВятГУ верить нельзя."""
    return term(int(time.time())) if current else ""


def target() -> tuple[str, int] | None:
    """Семестр из настройки MOODLE_TERM: («осень», 2022). None: берём все курсы."""
    m = re.fullmatch(r"(осень|весна)\s+(20\d\d)", config.MOODLE_TERM)
    if not m and config.MOODLE_TERM not in ("", "все", "всё"):
        log.warning("MOODLE_TERM не понят, пишите «осень 2022», «весна 2023» или «все»")
    return (m[1], int(m[2])) if m else None


def first_autumns(at: float | None = None) -> list[tuple[str, int]]:
    """Когда группа могла быть на первом курсе: по первой цифре шифра и на год раньше, если человек потерял год."""
    m = re.match(r"[А-ЯЁа-яё]+-(\d)", config.MOODLE_GROUP)
    if not m:
        return []
    d = datetime.fromtimestamp(at or time.time(), topics.MSK)
    year = (d.year if d.month >= 8 else d.year - 1) - max(int(m[1]), 1) + 1
    return [("осень", year), ("осень", year - 1)]


def freshman() -> list[str]:
    """Предметы, которые этой осенью идут у первого курса того же направления. Учебный план год от года почти не меняется.

    LookupError, если сайт с расписанием не ответил.
    """
    m = re.match(r"[А-ЯЁа-яё]+-", config.MOODLE_GROUP)
    out: set[str] = set()
    for g in schedule.index() if m else ():
        if g.startswith(m[0] + "1"):
            lessons, complete = split.semester(g)
            if not complete:
                raise LookupError(schedule.SILENT)
            out |= {x["subject"] for x in lessons if x["kind"]}
    return sorted(out)


def _alike(a: str, b: str) -> bool:
    one, two = ({w[:6] for w in _words(x) if len(w) > 2} for x in (a, b))
    return len(one & two) >= 0.6 * len(one | two) > 0


def _named_otherwise(course: dict, season: str, year: int) -> bool:
    """В названии курса прямо указан другой учебный год или другая половина года."""
    text = _plain(f"{course.get('fullname', '')} {course.get('shortname') or ''}").lower()
    y, word = re.search(r"\b20(\d\d)\s*[-/–]\s*(?:20)?(\d\d)\b", text), re.search(r"\b(осен|весен|весн)", text)
    return bool(y and int(y[2]) == int(y[1]) + 1 and 2000 + int(y[1]) != (year if season == "осень" else year - 1)
                or word and (word[1] == "осен") != (season == "осень"))


def past(courses: list[dict], season: str, year: int, plan: list[str]) -> tuple[dict[int, str], dict[int, str]]:
    """Курсы прошедшего семестра и те, что похожи, но не точно. Значение: почему.

    Дате начала курса в Moodle ВятГУ одной верить нельзя. Для первой осени сверяем название с предметами первого
    курса (plan), а дата помогает выбрать между курсами с одинаковым названием. Не уверены, значит не берём.
    """
    sure, doubt = {}, {}
    fit = [c for c in courses if not _named_otherwise(c, season, year) and not _NO_LECTURES.search(course_name(c["fullname"]))]
    dated = {c["id"] for c in fit if term(int(c.get("startdate") or 0)) == f"{season} {year}"}
    for subject in plan:
        same = [c["id"] for c in fit if _alike(course_name(c["fullname"]), subject)]
        near = [i for i in same if i in dated]
        if near or len(same) == 1:
            sure |= dict.fromkeys(near or same, "предмет первого курса, дата совпала" if near else "предмет первого курса, дата другая")
        else:
            doubt |= dict.fromkeys(same, "курсов с таким названием несколько, дата не подходит ни у одного")
    for i in dated - sure.keys():
        if plan:
            doubt[i] = "подходит только дата начала"
        else:
            sure[i] = "по дате начала"
    return sure, {i: w for i, w in doubt.items() if i not in sure}


def choose(courses: list[dict], current: dict[int, str]) -> tuple[dict[int, str], bool]:
    """({номер курса: семестр} для графа, можно ли убирать остальные). Решение пишем в журнал, по нему заполняют MOODLE_COURSES."""
    want, now, names = target(), term(int(time.time())), {c["id"]: course_name(c["fullname"]) for c in courses}
    show = lambda ids: "; ".join(f"{names[i]} (курс {i}, {why})" for i, why in ids.items()) or "ничего"  # noqa: E731
    firsts = first_autumns()
    if want and " ".join(map(str, want)) == now:
        found, doubt, plan = dict.fromkeys(current, "есть в расписании"), {}, None
    else:
        try:
            plan = freshman() if want is None and firsts or want in firsts else []
        except LookupError:
            log.warning("отбор курсов Moodle: расписание первого курса недоступно, на графе всё остаётся как было")
            return ({} if want else {c["id"]: course_term(c, c["id"] in current) for c in courses}), False
        if want is None:  # ничего не убираем, только показываем, что выбрали бы
            for season, year in firsts:
                found, doubt = past(courses, season, year, plan)
                log.warning("проба, MOODLE_TERM=%s %s: предметов %d: %s. Под вопросом: %s", season, year, len(found), show(found), show(doubt))
            return {c["id"]: course_term(c, c["id"] in current) for c in courses}, False
        found, doubt = past(courses, *want, plan)
    found |= {i: "указан в MOODLE_COURSES" for i in names if i in config.MOODLE_COURSES}
    log.warning("семестр %s %s: предметов %d: %s. Под вопросом, не взяли: %s", *want, len(found), show(found), show({i: w for i, w in doubt.items() if i not in found}))
    return dict.fromkeys(found, " ".join(map(str, want))), bool(found)


def reason(e: Exception) -> str:
    """Почему темы не загрузились, словами для студента."""
    code = str(e)
    if code == "invalidlogin":
        return "Moodle не принял логин и пароль учётки."
    if code in ("enablewsdescription", "servicenotavailable", "accessexception", "invalidtoken", "missingparam"):
        return "Moodle ВятГУ не пускает к себе приложения: вход для них закрыт или нужен ключ доступа."
    if code in ("ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "RemoteProtocolError", "ProxyError"):
        return "Moodle не отвечает с нашего сервера."
    if code.startswith("http5") or code == "sitemaintenance":
        return "Moodle ВятГУ сейчас не работает: сбой или технические работы. Скоро попробуем ещё раз."
    if code in ("http401", "http403", "http429"):
        return "Moodle ВятГУ не пускает к себе наш сервер."
    if code.startswith("http3"):
        return "Moodle ВятГУ переехал на другой адрес, на сервере указан старый."
    if code == "http404" or code == "JSONDecodeError":
        return "Moodle ответил обычной страницей вместо данных: на сервере указан неверный адрес или вход для приложений закрыт."
    return "Moodle ответил ошибкой."


def history_state() -> dict:
    return {"state": _history["state"], "text": _history["text"]}


# 502–504: Moodle думает слишком долго, и его собственный веб-сервер отвечает ошибкой за него
SLOW = ("ReadTimeout", "ConnectTimeout", "ReadError", "RemoteProtocolError", "http502", "http503", "http504")


def patient(function: str, **params):
    """Запрос в фоне: Moodle ВятГУ иногда думает дольше минуты, поэтому ждём до трёх и повторяем один раз."""
    try:
        return call(function, wait=180, **params)
    except MoodleError as e:
        if str(e) not in SLOW:
            raise
        log.warning("%s: %s, пробуем ещё раз", function, e)
        return call(function, wait=180, **params)


def load_history() -> None:
    """Темы всех курсов учётки. Каждый курс сохраняем сразу, поэтому граф наполняется по ходу загрузки."""
    if time.time() < _history["next"]:
        return
    try:
        if not _state["token"]:
            _login()
        courses = patient("core_enrol_get_users_courses", userid=_state["user"], returnusercount=0)
    except (MoodleError, KeyError, TypeError) as e:
        log.warning("курсы Moodle не загрузились: %s", e)
        _history.update(next=time.time() + (120 if str(e) in SLOW else 600), state="error", text=reason(e))
        return
    try:
        # весь семестр, а не ближайшие две недели: к концу семестра часть предметов из расписания уходит
        lessons, complete = split.semester(config.MOODLE_GROUP)
        plan = sorted({x["subject"] for x in lessons or schedule.for_group(config.MOODLE_GROUP)["lessons"]})
    except LookupError:
        plan, complete = [], False
    # предмет из расписания называем так же, как в расписании: у него общий цвет и общие темы
    current = {c["id"]: s for s in plan if (c := pick_course(courses, s))}
    chosen, only = choose(courses, current)
    narrow = target() is not None
    if narrow and " ".join(map(str, target())) != term(int(time.time())) and chosen:
        # «Математика» первого курса не должна попасть на пары нынешнего предмета с таким же названием
        _state["past"] = set(chosen)
        current = {c["id"]: s for s in plan if (c := pick_course([x for x in courses if x["id"] not in chosen], s))}
    elif not narrow:
        _state["past"] = set()
    if not chosen and courses:  # расписание недоступно или семестр указан с ошибкой: прежние темы не трогаем
        log.warning("ни один курс к семестру не отнесён, темы на графе оставили прежние")
    count, failed, whole = 0, 0, {}
    db = connect()
    try:
        for c in courses:
            if c["id"] not in chosen and c["id"] not in current:
                continue
            try:
                empty = _NO_LECTURES.search(course_name(c["fullname"]))
                sections = [] if empty else patient("core_course_get_contents", courseid=c["id"])
                found = course_topics(sections)
                if c["id"] in current:
                    whole[current[c["id"]]] = {"lecture": [t for _, t in found], **course_work(sections)}
            except (MoodleError, KeyError, TypeError) as e:  # один закрытый курс не мешает остальным
                log.warning("курс %s не прочитан: %s", c.get("id"), e)
                failed += 1
                continue
            if c["id"] not in chosen:  # предмет нужен только для тем на парах
                continue
            begin = int(c.get("startdate") or 0)
            count += len(found)
            with tx(db):
                topics.forget_history(db, config.MOODLE_GROUP, c["id"], [item for item, _ in found])
                for i, (item, title) in enumerate(found):
                    topics.put_history(db, config.MOODLE_GROUP, c["id"], item, current.get(c["id"]) or course_name(c["fullname"]),
                                       title, chosen[c["id"]], max(begin, 1) + i, narrow or c["id"] in current)
        if count and only and complete:  # новое загрузилось, теперь убираем курсы не того семестра
            for r in db.execute("SELECT DISTINCT course_id FROM moodle_topics WHERE grp=?", (config.MOODLE_GROUP,)).fetchall():
                if r["course_id"] not in chosen:
                    with tx(db):
                        topics.forget_history(db, config.MOODLE_GROUP, r["course_id"], [])
        if whole and (chosen or not narrow):  # из этого planner расставляет темы по парам
            db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", ("course:" + config.MOODLE_GROUP, json.dumps(whole, ensure_ascii=False), int(time.time())))
    finally:
        db.close()
    log.warning("из Moodle: курсов %d, тем %d, не прочитано %d", len(courses), count, failed)
    if count:
        _history.update(next=time.time() + 6 * 3600, state="ok", text="")
    else:
        _history.update(next=time.time() + 600, state="empty", text="В Moodle у учётки нет курсов." if not courses else
                        "Среди курсов Moodle не нашлось предметов нужного семестра." if not chosen else
                        "Курсы в Moodle есть, но открыть их не получилось." if failed >= len(chosen) else
                        "Курсы в Moodle есть, но названий тем в них не нашлось.")


# ---------- текст лекции ----------
MAX_FILES = 6
MAX_FILE = 80 * 1024 * 1024  # презентации с картинками бывают большими, а берёт их только сервер
_NOT_LECTURE = re.compile(r"(?i)задани|практич|лаборатор|семинар|вопрос|тест|литератур|методич|рабочая программа|\bрпд\b|\bфос\b")


class NoLecture(Exception):
    """Лекцию взять не вышло. Текст можно показать человеку. later: сбой, позже может получиться. nothing: файлов в теме нет совсем."""

    def __init__(self, text: str, later: bool = False, nothing: bool = False):
        super().__init__(text)
        self.later, self.nothing = later, nothing


def _download(url: str) -> bytes:
    """Файл курса. Ключ доступа отправляем только самому Moodle."""
    here, there = urlsplit(config.MOODLE_URL), urlsplit(url)
    if there.scheme != "https" or there.netloc != here.netloc:
        raise MoodleError("чужой адрес")
    try:
        data = b""
        with httpx.stream("GET", url, params={**dict(httpx.QueryParams(there.query)), "token": _state["token"]}, timeout=90) as r:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_FILE:
                    raise ValueError("файл больше 80 МБ")
    except httpx.HTTPError as e:
        raise MoodleError(_code(e, "файл лекции")) from e
    if data[:1] == b"{" and b'"errorcode"' in data[:2000]:  # отказ приходит с кодом 200
        raise MoodleError("accessexception")
    return data


def lecture_files(sections: list[dict], item: str) -> list[tuple[str, str]]:
    """[(имя, адрес)] файлов темы. item: «s» и номер раздела или «m» и номер материала, как в course_topics."""
    modules = [m for s in sections for m in s.get("modules") or [] if m.get("uservisible", True)
               and (f"s{s.get('id', s.get('section'))}" == item or f"m{m.get('id')}" == item)]
    # вложенный раздел в теме это материал subsection, а его файлы лежат в отдельном разделе курса
    inner = {m.get("instance") for m in modules if m.get("modname") == "subsection"}
    modules += [m for s in sections if s.get("component") == "mod_subsection" and s.get("itemid") in inner for m in s.get("modules") or [] if m.get("uservisible", True)]
    found = []
    for m in modules:
        name = _plain(m.get("name", "")).strip()
        if item[0] == "s" and _OTHER_CODE.match(name):
            continue
        for f in m.get("contents") or []:
            if f.get("type") == "file" and f.get("fileurl") and m.get("modname") in ("resource", "folder", "page", "book"):
                file = f.get("filename") or ""
                if m["modname"] in ("page", "book"):
                    if not file.lower().endswith((".html", ".htm")):
                        continue
                    found.append((name, f"{name}.html", f["fileurl"]))
                else:
                    found.append((name if m["modname"] == "resource" else file, file, f["fileurl"]))
    lectures = [x for x in found if not _NOT_LECTURE.search(x[0])] or found
    # одну лекцию часто кладут и презентацией, и в PDF: берём один файл, причём тот, который умеем читать
    best: dict[str, tuple[str, str]] = {}
    for i, (_, file, url) in enumerate(lectures):
        path = PurePath(file)
        stem = f"{i}" if path.suffix == ".html" else path.stem.lower()
        if stem not in best or PurePath(best[stem][0]).suffix.lower() not in extract.KINDS:
            best[stem] = (file, url)
    return list(best.values())


_whole: dict[int, tuple[float, list]] = {}


def _stems(text: str) -> set[str]:
    return {w[:6] for w in _words(text) if len(w) > 3 and not w.isdigit()} - {"лекция", "лекции"}


def elsewhere(sections: list[dict], title: str) -> str:
    """Где ещё в курсе лежит лекция по этой теме: материал, в названии которого почти все слова темы. Пусто, если такого нет или их несколько одинаково похожих."""
    need, found = _stems(title), []
    if len(need) < 2:
        return ""
    for s in sections:
        for m in s.get("modules") or []:
            name = _plain(m.get("name", ""))
            files = " ".join(f.get("filename") or "" for f in m.get("contents") or []) if m.get("modname") == "resource" else ""
            own = _stems(name + " " + files)
            share = len(need & own) / len(need)
            if share >= 0.7 and not _OTHER_CODE.match(name.strip()) and not _NOT_LECTURE.search(name) and lecture_files(sections, f"m{m.get('id')}"):
                found.append((share, f"m{m['id']}"))
    found.sort(reverse=True)
    return found[0][1] if found and (len(found) == 1 or found[0][0] > found[1][0]) else ""


def lecture(course: int, item: str, title: str = "") -> str:
    """Лекция темы. Если в самой теме файла нет или он не читается, ищем её по названию во всём курсе."""
    try:
        return _lecture(course, item)
    except NoLecture as e:
        if e.later or not title:
            raise
        at, sections = _whole.get(course, (0, []))
        try:
            if time.time() - at > 600:
                sections = patient("core_course_get_contents", courseid=course)
                _whole.clear()  # держим один курс: ответ бывает большим
                _whole[course] = time.time(), sections
        except (MoodleError, KeyError, TypeError) as x:
            raise NoLecture(reason(x), True) from x
        # весь курс нужен и для вложенных разделов: в ответе про одну тему их файлов нет
        other = item if e.nothing and lecture_files(sections, item) else elsewhere(sections, title)
        if not other or other == item and not e.nothing:
            raise
        return _lecture(course, other, sections)


def _lecture(course: int, item: str, sections: list[dict] | None = None) -> str:
    """Текст лекции из файлов курса. NoLecture с объяснением, если взять нечего."""
    try:
        if not _state["token"]:
            _login()
        only = {} if sections else {"options[0][name]": "sectionid" if item[0] == "s" else "cmid", "options[0][value]": item[1:]}
        try:
            sections = sections or patient("core_course_get_contents", courseid=course, **only)
        except MoodleError as e:
            if str(e) != "invalidtoken":
                raise
            sections = patient("core_course_get_contents", courseid=course, **only)  # срок ключа вышел, вошли заново
    except (MoodleError, KeyError, TypeError) as e:
        log.warning("тема %s курса %s не прочитана: %s", item, course, e)
        raise NoLecture(reason(e), True) from e
    files = lecture_files(sections, item)
    if not files:
        raise NoLecture("В этой теме курса нет файлов лекции: только название, ссылки или видео.", nothing=True)
    texts, errors, later = [], [], False
    for name, url in files[:MAX_FILES]:
        try:
            data = _download(url)
            if name.endswith(".html"):
                text = "\n".join(x for line in _plain(re.sub(r"(?is)<(script|style)\b.*?</\1>", "", data.decode("utf-8", "replace"))).split("\n") if (x := " ".join(line.split())))
                if len(text) < 40:
                    raise ValueError("на странице почти нет текста")
            else:
                text = extract.from_file(name, data, MAX_FILE)[2]
            texts.append(text)
        except (MoodleError, ValueError) as e:
            log.warning("файл курса %s не взят: %s", course, e)
            later = later or isinstance(e, MoodleError)
            why = (reason(e) if isinstance(e, MoodleError) else str(e)).rstrip(".")
            errors.append(f"«{name}»: {why[:1].lower() + why[1:]}")
    if not texts:
        raise NoLecture("Лекция в Moodle есть, но прочитать её не вышло. " + "; ".join(errors[:3]) + ".", later)
    return "\n\n".join(texts)[:extract.MAX_TEXT]


def choices(subject: str) -> list[str]:
    """Темы курса по порядку, чтобы преподаватель выбрал из них. Ответ помним пять минут."""
    at, found = _choices.get(subject, (0, []))
    if time.time() - at > 300:
        sections = course_sections(subject)[1]
        found = [title for _, title in course_topics(sections)]
        _choices[subject] = (time.time(), found)
    return found


def sync() -> None:
    """Один проход: лекции группы, которые идут сейчас или недавно закончились."""
    now = time.time()
    try:
        lessons = schedule.for_group(config.MOODLE_GROUP)["lessons"]
    except LookupError:
        return
    db = connect()
    try:
        for x in lessons:
            if x["kind"].lower() != "лекция":
                continue
            begin, end = topics.moment(x["date"], x["start"]), topics.moment(x["date"], x["end"])
            if not begin <= now <= end + LATE:
                continue
            k = topics.key("real", config.MOODLE_GROUP, x)
            old = db.execute(f"SELECT * FROM topics WHERE {topics.KEY}", k).fetchone()
            # тему преподавателя не перебиваем; найденную сверяем раз в пять минут, пока идёт лекция
            if old and (old["source"] != "moodle" or now > end or now - _checked.get(k, 0) < 300):
                continue
            _checked[k] = now
            try:
                course, sections = course_sections(x["subject"])
                if not course:
                    log.warning("в Moodle нет курса для предмета «%s»", x["subject"])
                    continue
            except (MoodleError, KeyError) as e:
                log.warning("Moodle не ответил: %s", e)
                return
            used = {r["title"].lower() for r in db.execute(
                "SELECT title FROM topics WHERE space='real' AND grp=? AND subject=? AND start_at<?",
                (config.MOODLE_GROUP, x["subject"], begin))}
            title = pick_topic(sections, course.get("marker") or 0, x["date"], used)
            if title and (not old or old["title"] != title):
                with tx(db):
                    # пока ждали Moodle, преподаватель мог вписать тему сам
                    fresh = db.execute(f"SELECT source FROM topics WHERE {topics.KEY}", k).fetchone()
                    if not fresh or fresh["source"] == "moodle":
                        topics.put(db, "real", config.MOODLE_GROUP, x, title, "moodle")
    finally:
        db.close()
