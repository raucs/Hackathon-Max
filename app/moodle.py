"""Темы лекций из Moodle через его веб-службу, ту же, которой пользуется мобильное приложение Moodle.

Пока идёт лекция, раз в минуту смотрим в курс этого предмета. Тема берётся из раздела, у которого
в названии или описании стоит дата лекции, а если такого нет, из раздела, который преподаватель
выделил в курсе («Выделить» в меню раздела). Из курса берём только название темы, не материалы.
"""
import html
import logging
import re
import time

import httpx

from . import config, schedule, topics
from .db import connect, tx

log = logging.getLogger("moodle")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
LATE = 3 * 3600  # Moodle бывает недоступен: пробуем ещё три часа после лекции
_state = {"token": "", "user": 0}
_checked: dict[tuple, float] = {}
_choices: dict[str, tuple[float, list[str]]] = {}


class MoodleError(Exception):
    pass


def enabled() -> bool:
    return bool(config.MOODLE_URL.startswith("https://") and config.MOODLE_GROUP
                and (config.MOODLE_TOKEN or (config.VYATSU_LOGIN and config.VYATSU_PASSWORD)))


def _post(path: str, data: dict):
    try:
        r = httpx.post(config.MOODLE_URL + path, data=data, timeout=20)
        r.raise_for_status()
        out = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise MoodleError(type(e).__name__) from e
    if isinstance(out, dict) and (out.get("exception") or out.get("error")):
        raise MoodleError(str(out.get("errorcode") or "отказ"))
    return out


def _login() -> None:
    _state["token"] = config.MOODLE_TOKEN or _post("/login/token.php", {
        "username": config.VYATSU_LOGIN, "password": config.VYATSU_PASSWORD, "service": "moodle_mobile_app"})["token"]
    _state["user"] = call("core_webservice_get_site_info")["userid"]


def call(function: str, **params):
    if not _state["token"]:
        _login()
    try:
        return _post("/webservice/rest/server.php",
                     {"wstoken": _state["token"], "wsfunction": function, "moodlewsrestformat": "json", **params})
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
    return min(fit, key=lambda c: (len(_words(c["fullname"])), -(c.get("startdate") or 0)), default=None)


def _plain(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|h\d)>", "\n", s or "")
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")


_DATE = rf"\d{{1,2}}\.\d{{2}}(?:\.\d{{2,4}})?(?:\s*г\.?)?|\d{{1,2}}\s+(?:{'|'.join(MONTHS)})(?:\s+\d{{4}})?"


def _has_day(text: str, day: str) -> bool:
    y, m, d = map(int, day.split("-"))
    return bool(re.search(rf"(?<![\d.])0?{d}\.{m:02d}(?:\.(?:{y}|{y % 100:02d}))?(?!\.?\d)", text)
                or re.search(rf"(?<!\d)0?{d}\s+{MONTHS[m - 1]}(?!\s+(?!{y})\d{{4}})", text.lower()))


def section_title(section: dict) -> str:
    """Название темы без даты и слова «Лекция 5». Если от названия ничего не осталось, первая строка описания."""
    for line in [_plain(section.get("name", "")), *_plain(section.get("summary", "")).split("\n")]:
        line = re.sub(_DATE, " ", line, flags=re.I)
        line = re.sub(r"(?i)^[\s\W]*(?:(?:лекция|тема|раздел|неделя|занятие|topic|section|week)(?!\w)\s*(?:№\s*)?[\d.]*)+", "", line)
        line = " ".join(line.split()).strip(" -–—.,:;()")
        if len(re.findall(r"[^\W\d_]", line)) >= 3:
            return line[:120]
    return ""


def pick_topic(sections: list[dict], marker: int, day: str, used: set[str]) -> str:
    """used: темы прошлых лекций. Забытое выделение не должно повторить вчерашнюю тему."""
    seen = [s for s in sections if s.get("uservisible", True) and s.get("section")]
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
    course = pick_course(call("core_enrol_get_users_courses", userid=_state["user"]), subject)
    if not course:
        return None, []
    return course, call("core_course_get_contents", courseid=course["id"],
                        **{"options[0][name]": "excludemodules", "options[0][value]": "1"})


def choices(subject: str) -> list[str]:
    """Темы курса по порядку, чтобы преподаватель выбрал из них. Ответ помним пять минут."""
    at, found = _choices.get(subject, (0, []))
    if time.time() - at > 300:
        sections = course_sections(subject)[1]
        titles = [section_title(s) for s in sections if s.get("uservisible", True) and s.get("section")]
        found = list(dict.fromkeys(t for t in titles if t))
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
