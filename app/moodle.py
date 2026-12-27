"""Темы лекций из Moodle через его веб-службу, ту же, которой пользуется мобильное приложение Moodle.

История: при запуске и дальше раз в шесть часов читаем все курсы учётки, в том числе прошлых семестров,
и берём из них названия тем (load_history).

Пока идёт лекция, раз в минуту смотрим в курс этого предмета. Тема берётся из раздела, у которого
в названии или описании стоит дата лекции, а если такого нет, из раздела, который преподаватель
выделил в курсе («Выделить» в меню раздела). Из курса берём только название темы, не материалы.
"""
import html
import logging
import re
import time
from datetime import datetime

import httpx

from . import config, schedule, topics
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


def _post(path: str, data: dict, wait: int = 60):
    try:
        r = httpx.post(config.MOODLE_URL + path, data=data, timeout=wait)
        r.raise_for_status()
        out = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise MoodleError(type(e).__name__) from e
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
    course = pick_course(call("core_enrol_get_users_courses", userid=_state["user"], returnusercount=0), subject)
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


def reason(e: Exception) -> str:
    """Почему темы не загрузились, словами для студента."""
    code = str(e)
    if code == "invalidlogin":
        return "Moodle не принял логин и пароль учётки."
    if code in ("enablewsdescription", "servicenotavailable", "accessexception", "invalidtoken", "missingparam"):
        return "Moodle ВятГУ не пускает к себе приложения: вход для них закрыт или нужен ключ доступа."
    if code in ("ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "RemoteProtocolError", "ProxyError"):
        return "Moodle не отвечает с нашего сервера."
    if code in ("HTTPStatusError", "JSONDecodeError"):
        return "По адресу Moodle нет входа для приложений."
    return "Moodle ответил ошибкой."


def history_state() -> dict:
    return {"state": _history["state"], "text": _history["text"]}


SLOW = ("ReadTimeout", "ConnectTimeout", "ReadError", "RemoteProtocolError")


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
        plan = sorted({x["subject"] for x in schedule.for_group(config.MOODLE_GROUP)["lessons"]})
    except LookupError:
        plan = []
    # предмет из расписания называем так же, как в расписании: у него общий цвет и общие темы
    current = {c["id"]: s for s in plan if (c := pick_course(courses, s))}
    count, failed = 0, 0
    db = connect()
    try:
        for c in courses:
            try:
                empty = _NO_LECTURES.search(course_name(c["fullname"]))
                found = [] if empty else course_topics(patient("core_course_get_contents", courseid=c["id"]))
            except (MoodleError, KeyError, TypeError) as e:  # один закрытый курс не мешает остальным
                log.warning("курс %s не прочитан: %s", c.get("id"), e)
                failed += 1
                continue
            begin = int(c.get("startdate") or 0)
            count += len(found)
            with tx(db):
                topics.forget_history(db, config.MOODLE_GROUP, c["id"], [item for item, _ in found])
                for i, (item, title) in enumerate(found):
                    topics.put_history(db, config.MOODLE_GROUP, c["id"], item, current.get(c["id"]) or course_name(c["fullname"]),
                                       title, course_term(c, c["id"] in current), max(begin, 1) + i, c["id"] in current)
    finally:
        db.close()
    log.warning("из Moodle: курсов %d, тем %d, не прочитано %d", len(courses), count, failed)
    if count:
        _history.update(next=time.time() + 6 * 3600, state="ok", text="")
    else:
        _history.update(next=time.time() + 600, state="empty", text="В Moodle у учётки нет курсов." if not courses else
                        "Курсы в Moodle есть, но открыть их не получилось." if failed == len(courses) else
                        "Курсы в Moodle есть, но названий тем в них не нашлось.")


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
