"""Расписание из официальных PDF ВятГУ: группа, неделя, пары по подгруппам.

Сайт публикует страницу со списком групп и по одному PDF на две недели. Разобранное хранится
в таблице cache, поэтому при недоступном сайте показывается последняя удачная копия.
"""
import io
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pdfplumber

from . import config
from .db import connect

log = logging.getLogger("schedule")
INDEX = "/studentu-1/spravochnaya-informatsiya/raspisanie-zanyatiy-dlya-studentov.html"
TZ = ZoneInfo("Europe/Moscow")
INDEX_TTL, PDF_TTL, PAST_TTL = 6 * 3600, 2 * 3600, 30 * 86400  # прошедшие недели почти не меняются
RETRY = 300  # после сбоя сайт ВятГУ не дёргаем пять минут
SITE_RETRY = 60  # сайт не ответил совсем: минуту не ждём его и ради других файлов
SILENT = "Сайт ВятГУ с расписанием сейчас не отвечает"
KINDS = "Лекция|Практическое занятие|Лабораторная работа|Семинарское занятие|Семинар|Консультация|Экзамен|Зачет|Зачёт"
_lock = threading.Lock()
_failed: dict[str, float] = {}
_updating: set[str] = set()

_GROUP = re.compile(r'data-grp_period_id="\d+"\s*>\s*([^<\s]+)\s*</div>(.*?)(?=data-grp_period_id=|\Z)', re.S)
_PDF = re.compile(r"/reports/schedule/Group/(\d+_\d+_(\d{8})_(\d{8}))\.pdf")
_LESSON = re.compile(
    rf"^(?:(?P<grp>\S+),\s*(?P<sub>\d+)\s*подгруппа\s+)?(?P<subject>.+?)\s+(?P<kind>{KINDS})\b\s*(?P<rest>.*)$", re.I)
_NAME = r"[А-ЯЁ][\w-]+(?:\s+[А-ЯЁ]\w*)?\s+[А-ЯЁ]\.\s?(?:[А-ЯЁ]\.)?"
_TEACHER = re.compile(rf"^(?P<teacher>{_NAME})\s*(?P<room>.*)$")


def parse_index(html: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for m in _GROUP.finditer(html):
        periods = groups.setdefault(m[1], [])
        for pid, start, end in _PDF.findall(m[2]):
            periods.append({"id": pid, "from": _iso(start), "to": _iso(end)})
    return {g: sorted(p, key=lambda x: x["from"]) for g, p in groups.items() if p}


def parse_faculties(html: str) -> dict[str, str]:
    out = {}
    for part in re.split(r'class="fak_name"[^>]*>', html)[1:]:
        name = re.sub(r"\s*\((?:ОРУ|факультет)\)", "", " ".join(part.split("<", 1)[0].split()))
        for m in _GROUP.finditer(part):
            out[m[1]] = name
    return out


def _iso(ddmmyyyy: str) -> str:
    return f"{ddmmyyyy[4:]}-{ddmmyyyy[2:4]}-{ddmmyyyy[:2]}"


def split_cell(text: str) -> list[str]:
    """В одной ячейке бывает несколько подгрупп подряд, каждая начинается с шифра группы."""
    text = re.sub(r"-\n(?=\d)", "-", text)  # «2-\n209» это аудитория 2-209
    return re.split(r"(?<=\S)\s+(?=\S+-\d{4}-\d\d-\d\d,\s*\d+\s*подгруппа)", " ".join(text.split()))


def parse_lesson(text: str) -> dict:
    m = _LESSON.match(text)
    if not m:  # «Час с куратором», практика: вида занятия нет
        t = re.match(rf"^(?P<subject>.+?)\s+(?P<teacher>{_NAME})\s*(?P<room>.*)$", text)
        t = t.groupdict() if t else {"subject": text, "teacher": "", "room": ""}
        return {"subject": t["subject"], "kind": "", "teacher": t["teacher"], "room": t["room"].strip(" _."), "sub": 0}
    # у физкультуры дальше идёт код потока и повтор вида занятия
    rest = re.sub(rf"^\([\d ]+\)\s*(?:{KINDS})?\s*|^в рамках практической подготовки\s*", "", m["rest"], flags=re.I)
    t = _TEACHER.match(rest)
    return {"subject": m["subject"], "kind": m["kind"].capitalize(), "sub": int(m["sub"] or 0),
            "teacher": t["teacher"] if t else "", "room": (t["room"] if t else rest).strip(" _")}


def parse_rows(rows: list[list], start: date) -> list[dict]:
    """Каждый день в таблице начинается с пары 08:20, по ней и считаем дни."""
    out, day, slot = [], -1, ""
    for row in rows:
        cells = row
        if len(cells) < 3 or (cells[1] or "").strip() == "Интервал":
            continue
        if cells[1]:
            slot = cells[1].strip()
            if slot.startswith("08:20"):
                day += 1
        text = next((c for c in cells[2:] if c and c.strip()), "")
        if text and day >= 0 and re.match(r"\d\d:\d\d-\d\d:\d\d$", slot):
            a, b = slot.split("-")
            when = {"date": (start + timedelta(days=day)).isoformat(), "start": a, "end": b}
            out += [{**when, **parse_lesson(part)} for part in split_cell(text)]
    return out


def parse_pdf(data: bytes, start: date) -> list[dict]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        rows = [r for page in pdf.pages for table in page.extract_tables() for r in table]
    return parse_rows(rows, start)


def _get(path: str) -> httpx.Response:
    r = httpx.get(config.SCHEDULE_HOST + path, timeout=httpx.Timeout(25, connect=8), headers={"User-Agent": "VyatGuru-student-project"})
    r.raise_for_status()
    return r


def _load(db, key: str, load) -> tuple[object, int]:
    """Скачивает и сохраняет. Вызывать под _lock."""
    try:
        value, now = load(), int(time.time())
        if not value:
            raise ValueError("пустой результат разбора")
        db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", (key, json.dumps(value, ensure_ascii=False), now))
        _failed.pop(key, None)
        return value, now
    except Exception as e:
        _failed[key] = time.time()
        if isinstance(e, httpx.TransportError):  # не отвечает весь сайт: остальные файлы ждать нет смысла
            _failed["site"] = time.time()
        log.warning("не обновили %s: %s", key, type(e).__name__)
        raise LookupError(SILENT) from e


def _refresh(key: str, load) -> None:
    db = connect()
    try:
        with _lock:
            _load(db, key, load)
    except LookupError:
        pass  # на экране остаётся прежняя копия с пометкой
    finally:
        _updating.discard(key)
        db.close()


def _cached(key: str, ttl: int, load) -> tuple[object, int]:
    """Возвращает данные и время их получения. Устаревшую копию отдаёт сразу, а обновляет в фоне."""
    db = connect()
    try:
        def read():
            return db.execute("SELECT value, at FROM cache WHERE key=?", (key,)).fetchone()

        row = read()
        if row:
            if time.time() - row["at"] >= ttl and time.time() - _failed.get(key, 0) >= RETRY and key not in _updating:
                _updating.add(key)
                threading.Thread(target=_refresh, args=(key, load), daemon=True).start()
            return json.loads(row["value"]), row["at"]
        with _lock:
            row = read()
            if row:
                return json.loads(row["value"]), row["at"]
            if time.time() - _failed.get(key, 0) < RETRY or time.time() - _failed.get("site", 0) < SITE_RETRY:
                raise LookupError(SILENT)
            return _load(db, key, load)
    finally:
        db.close()


def index() -> dict[str, list[dict]]:
    return _cached("index", INDEX_TTL, lambda: parse_index(_get(INDEX).text))[0]


def faculties() -> dict[str, str]:
    """Группа и её факультет: на странице расписания группы сложены по факультетам."""
    return _cached("faculties", INDEX_TTL, lambda: parse_faculties(_get(INDEX).text))[0]


def today() -> date:
    return datetime.now(TZ).date()


def for_group(group: str, day: date | None = None) -> dict:
    periods = index().get(group)
    if not periods:
        raise KeyError("Такой группы нет в расписании ВятГУ")
    day = (day or today()).isoformat()
    period = next((p for p in periods if p["from"] <= day <= p["to"]), None)
    if not period:  # между периодами показываем ближайший будущий, иначе последний
        period = next((p for p in periods if p["from"] > day), periods[-1])
    path = f"/reports/schedule/Group/{period['id']}.pdf"
    start = date.fromisoformat(period["from"])
    lessons, at = _cached("pdf:" + period["id"], PAST_TTL if period["to"] < today().isoformat() else PDF_TTL, lambda: {"v": parse_pdf(_get(path).content, start)})
    i = periods.index(period)
    return {"group": group, "from": period["from"], "to": period["to"], "lessons": lessons["v"], "updated_at": at,
            "source": config.SCHEDULE_HOST + path,
            "stale": "index" in _failed or "pdf:" + period["id"] in _failed,  # последняя попытка обновить не удалась
            "prev": periods[i - 1]["from"] if i else None,
            "next": periods[i + 1]["from"] if i + 1 < len(periods) else None}


def subgroup_sets(lessons: list[dict]) -> dict[str, list[int]]:
    """Предмет и номера его подгрупп: на физкультуре их бывает три, на лабораторных две."""
    out: dict[str, set] = {}
    for x in lessons:
        if x["sub"]:
            out.setdefault(x["subject"], set()).add(x["sub"])
    return {k: sorted(v) for k, v in sorted(out.items())}


def is_mine(lesson: dict, subgroup: int, subs: dict[str, int]) -> bool:
    mine = subs.get(lesson["subject"], subgroup)
    return not lesson["sub"] or not mine or lesson["sub"] == mine
