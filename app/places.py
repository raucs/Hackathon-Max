"""Свободные аудитории и пары преподавателей по открытым страницам ВятГУ.

Обе страницы сайта устроены одинаково: список файлов по корпусам или кафедрам, а в файле таблица на две недели,
где строка это пара, а столбец это аудитория или преподаватель. Скачанное лежит в таблице cache рядом с расписанием групп.
"""
import json
import logging
import re
import threading
from datetime import date
from html.parser import HTMLParser

from fastapi import APIRouter, Depends, HTTPException, Query

from . import auth, config, schedule

log = logging.getLogger("places")
router = APIRouter(prefix="/api")
ROOMS = "/studentu-1/spravochnaya-informatsiya/zanyatost-auditoriy.html"
TEACHERS = "/studentu-1/spravochnaya-informatsiya/teacher.html"
SLOTS = [("08:20", "09:50"), ("10:00", "11:30"), ("11:45", "13:15"), ("14:00", "15:30"), ("15:45", "17:15"), ("17:20", "18:50"), ("18:55", "20:25")]
_FILE = re.compile(r"/reports/schedule/([A-Za-z]+)/(\d+)_\d+_(\d{8})_(\d{8})\.html$")
_PERIOD = re.compile(r"\d\d[. ]\d\d[. ]\d{4}")
_DATE = re.compile(r"(\d\d)\.(\d\d)\.(\d\d(?:\d\d)?)")
_warming = threading.Lock()


class _Links(HTMLParser):
    """Ссылки на файлы и заголовок, под которым они стоят: корпус или кафедра."""

    def __init__(self):
        super().__init__()
        self.title, self.found, self.link, self.skip = "", [], False, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "a":
            self.link = True
            m = _FILE.search((dict(attrs).get("href") or "").strip())
            if m:
                self.found.append((self.title, m[0], m[2], schedule._iso(m[3]), schedule._iso(m[4])))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        if tag == "a":
            self.link = False

    def handle_data(self, data):
        text = " ".join(data.split())
        if len(text) > 3 and not self.link and not self.skip and not _PERIOD.search(text) and re.search(r"[А-Яа-яЁё]{3}", text):
            self.title = text


def parse_links(html: str) -> list[dict]:
    p = _Links()
    p.feed(html)
    out: dict[str, dict] = {}
    for title, path, pid, start, end in p.found:
        unit = out.setdefault(pid, {"id": pid, "title": title, "files": []})
        if all(f["path"] != path for f in unit["files"]):
            unit["files"].append({"path": path, "from": start, "to": end})
    return list(out.values())


class _Table(HTMLParser):
    """Таблицы страницы как списки строк. Ячейка на несколько строк или столбцов повторяется в каждом из них."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.span, self.held = [], None, None, (1, 1), {}

    def _fill(self):
        while len(self.row) in self.held:
            i = len(self.row)
            text, left = self.held[i]
            self.row.append(text)
            self.held[i] = (text, left - 1)
            if left == 1:
                del self.held[i]

    def _end_cell(self):
        if self.cell is None:
            return
        text, (rows, cols) = " ".join("".join(self.cell).split()), self.span
        self.cell = None
        for _ in range(cols):
            self._fill()
            if rows > 1:
                self.held[len(self.row)] = (text, rows - 1)
            self.row.append(text)

    def _end_row(self):
        if self.row is not None:
            self._end_cell()
            self._fill()
            self.rows.append(self.row)
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._end_row()
            self.held = {}
        elif tag == "tr":
            self._end_row()
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self._end_cell()
            self._fill()
            a, size = dict(attrs), lambda v: min(int(v), 500) if (v or "").isdigit() and int(v) else 1
            self.span, self.cell = (size(a.get("rowspan")), size(a.get("colspan"))), []
        elif self.cell is not None:  # <br> и вложенные блоки разделяют слова
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._end_cell()
        elif tag in ("tr", "table"):
            self._end_row()

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def parse_grid(html: str) -> dict:
    """{"names": столбцы, "rows": [[дата, начало, конец, {номер столбца: занятие}]]}. Строк без даты или пары не выдумываем."""
    t = _Table()
    t.feed(html)
    t.close()
    head = next((i for i, r in enumerate(t.rows) if len(r) > 2 and r[0].lower().startswith("день") and "интервал" in r[1].lower()), None)
    if head is None:
        raise ValueError("нет таблицы с днями и парами")
    names, rows, day = t.rows[head][2:], [], ""
    for r in t.rows[head + 1:]:
        if len(r) < 3:
            continue
        m = _DATE.search(r[0])
        if m:
            day = f"{m[3] if len(m[3]) == 4 else '20' + m[3]}-{m[2]}-{m[1]}"
        times, n = re.search(r"(\d?\d:\d\d)\s*-\s*(\d?\d:\d\d)", r[1]), re.match(r"\s*([1-7])\b", r[1])
        if not day or not (times or n):
            continue
        start, end = (times[1].zfill(5), times[2].zfill(5)) if times else SLOTS[int(n[1]) - 1]
        rows.append([day, start, end, {str(i): x for i, x in enumerate(r[2:2 + len(names)]) if x.strip(" _-")}])
    if not rows:
        raise ValueError("в таблице нет ни одной пары")
    return {"names": names, "rows": rows}


# ---------- загрузка ----------
def units(page: str) -> list[dict]:
    return schedule._cached("list:" + page, schedule.INDEX_TTL, lambda: parse_links(schedule._get(page).text))[0]


def file_for(unit: dict, day: str) -> dict | None:
    return next((f for f in unit["files"] if f["from"] <= day <= f["to"]), None)


def grid(f: dict) -> tuple[dict, dict]:
    """Таблица и сведения о копии: откуда, когда получена, не сорвалось ли обновление."""
    key = "grid:" + f["path"]
    ttl = schedule.PAST_TTL if f["to"] < schedule.today().isoformat() else schedule.PDF_TTL
    value, at = schedule._cached(key, ttl, lambda: parse_grid(schedule._get(f["path"]).text))
    return value, {"source": config.SCHEDULE_HOST + f["path"], "updated_at": at, "stale": key in schedule._failed}


def warm() -> None:
    """Загружает текущие две недели: поиск преподавателя по фамилии работает только по загруженным кафедрам."""
    if not _warming.acquire(blocking=False):
        return
    try:
        day = schedule.today().isoformat()
        for page in (ROOMS, TEACHERS):
            for unit in units(page):
                f = file_for(unit, day)
                try:
                    f and grid(f)
                except LookupError:
                    if "site" in schedule._failed:
                        raise
    except LookupError:
        pass  # сайт не ответил: продолжим при следующем запросе
    finally:
        _warming.release()


def warm_later() -> None:
    if not _warming.locked():
        threading.Thread(target=warm, daemon=True).start()


def loaded(day: str) -> tuple[list[tuple[dict, list[str]]], int]:
    """Кафедры, которые уже скачаны на эту дату, с их преподавателями, и сколько кафедр всего."""
    db = schedule.connect()
    try:
        files = [(u, f) for u in units(TEACHERS) if (f := file_for(u, day))]
        # читаем копии напрямую: обращение через grid() запустило бы обновление всех кафедр сразу
        have = {r["key"]: json.loads(r["names"]) for r in db.execute(
            "SELECT key, json_extract(value, '$.names') AS names FROM cache WHERE key LIKE 'grid:%/prepod/%'")}
    finally:
        db.close()
    return [(u, have["grid:" + f["path"]]) for u, f in files if "grid:" + f["path"] in have], len(files)


# ---------- как показать ----------
_GROUP = re.compile(r"([^\s,()]+-\d{4})-\d\d-\d\d(?:,\s*0?(\d+)\s*подгруппа)?")
_ROOM = re.compile(r"(?:^|\s+)(?=\d+-\d{3}\S*\s)")


def tidy(text: str) -> str:
    """«Б1 ИВТб-1301-06-00, 01 подгруппа Физика» → «Физика, ИВТб-1301, 1 подгруппа». Коды учебного плана убираем."""
    subs: dict[str, set] = {}
    for grp, sub in _GROUP.findall(text):
        subs.setdefault(grp, set()).update({sub} - {""})
    what = _GROUP.sub(" ", text)
    if subs:
        what = re.sub(r"^\s*(?:Б\d|ДВ|ФТД)\s", " ", what)
    what = re.sub(rf"\([\d ]+\)\s*(?:{schedule.KINDS})?", " ", what, flags=re.I)
    who = [g + (f", {min(x)} подгруппа" if len(x) == 1 else "") for g, x in subs.items()]
    what = re.sub(r"https?://\S+", "онлайн", what)  # ссылка на встречу нужна только её участникам
    return ", ".join(filter(None, [" ".join(what.split()).strip(" ,._") + ("." if re.search(r"[А-ЯЁ]\.[А-ЯЁ]\.\s*$", what) else ""), *who]))


def by_room(text: str) -> list[dict]:
    """Занятия преподавателя на одной паре. Две подгруппы сайт пишет подряд, каждую со своей аудиторией."""
    found: dict[str, dict] = {}
    for part in filter(None, _ROOM.split(text)):
        m = re.match(r"(\d+-\d{3}\S*)\s+(.*)$", part)
        room, what = (_room(m[1]), tidy(m[2])) if m else ("", tidy(part))
        found.setdefault(room + what, {"room": room, "text": what})
    return list(found.values())


def _room(name: str) -> str:
    """«1-106_» это вторая запись той же аудитории 1-106, когда в ней сразу две группы."""
    return name.rstrip("_.")


# ---------- запросы ----------
def _number(unit: dict) -> str:
    m = re.search(r"\d+", unit["title"])
    return m[0] if m else unit["id"]


def _natural(s: str) -> list:
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s) if x]


@router.get("/places/rooms")
def rooms(building: str = Query("", max_length=10), day: date | None = None, _=Depends(auth.current_user)):
    today = schedule.today().isoformat()
    day = day.isoformat() if day else today
    try:
        all_units = sorted(units(ROOMS), key=lambda u: _natural(_number(u)))
        unit = next((u for u in all_units if _number(u) == building), all_units[0])
        out = {"today": today, "day": day, "building": _number(unit), "buildings": [_number(u) for u in all_units], "slots": [], "rooms": []}
        f = file_for(unit, day)
        if not f:
            return out
        g, about = grid(f)
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    rows = [r for r in g["rows"] if r[0] == day]
    # пары, которых нет в таблице, не показываем вовсе: про них неизвестно, свободна ли аудитория
    out["slots"] = [{"start": r[1], "end": r[2]} for r in rows]
    columns: dict[str, list[str]] = {}
    for i, n in enumerate(g["names"]):
        if any(ch.isdigit() for ch in n):
            columns.setdefault(_room(n), []).append(str(i))
    out["rooms"] = [{"name": n, "busy": ["; ".join(dict.fromkeys(tidy(r[3][i]) for i in cols if i in r[3])) for r in rows]}
                    for n, cols in sorted(columns.items(), key=lambda x: _natural(x[0]))]
    return {**out, **about}


def _plain(s: str) -> str:
    return s.lower().replace("ё", "е")


def named(ready: list, asked: list[str]) -> list[str]:
    """Преподаватели, которых назвали словами: «Наумович», «у Иванова П. С.», «Анна Петрова». Падеж фамилии и порядок слов не важны."""
    out = set()
    for name in {n for _, names in ready for n in names if n}:
        last, *rest = _plain(name).replace(".", " ").split()
        for i, w in enumerate(asked):
            forms = {w, w[:-1], w[:-1] + "а", w[:-1] + "я", w[:-2], w[:-2] + "а", w[:-2] + "ая", w[:-3] + "ий", w[:-3] + "ый", w[:-3] + "ой"} if len(w) > 4 else {w}
            others = asked[:i] + asked[i + 1:]
            if last in forms and (not others or [x[0] for x in others] == [x[0] for x in rest][:len(others)]):
                out.add((last != w, name))
    exact = [n for near, n in out if not near]  # «Иванова» это сама Иванова, а не Иванов в родительном падеже, если есть обе
    return sorted(exact or [n for _, n in out])


@router.get("/places/teachers")
def teachers(q: str = Query("", max_length=60), _=Depends(auth.current_user)):
    try:
        ready, total = loaded(schedule.today().isoformat())
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    words = _plain(q).replace(".", " ").split()
    found: dict[str, list[str]] = {}
    for unit, names in ready if words else []:
        for name in names:
            have = _plain(name).replace(".", " ").split()
            if name and all(any(h.startswith(w) for h in have) for w in words):
                found.setdefault(name, []).append(unit["title"])
    if len(ready) < total:
        warm_later()
    return {"items": [{"name": n, "departments": d} for n, d in sorted(found.items())[:30]], "ready": len(ready), "total": total}


@router.get("/places/teacher")
def teacher(name: str = Query(max_length=120), day: date | None = None, _=Depends(auth.current_user)):
    return day_of(name, day.isoformat() if day else schedule.today().isoformat())


def day_of(name: str, day: str) -> dict:
    """Один человек бывает записан на двух кафедрах, и пары каждая показывает только свои, поэтому складываем все."""
    today = schedule.today().isoformat()
    out = {"today": today, "day": day, "name": name, "departments": [], "slots": [], "sources": [], "stale": False}
    slots: dict[tuple, list] = {}
    try:
        mine = [u for u, names in loaded(today)[0] if name in names]
        if not mine:
            raise HTTPException(404, "Этого преподавателя нет в загруженном расписании, найдите его ещё раз")
        for u in mine:
            out["departments"].append(u["title"])
            f = file_for(u, day)
            if not f:
                continue
            g, about = grid(f)
            out["sources"].append(about["source"])
            out["updated_at"] = min(about["updated_at"], out.get("updated_at", about["updated_at"]))
            out["stale"] |= about["stale"]
            i = str(g["names"].index(name)) if name in g["names"] else ""
            for r in g["rows"]:
                if r[0] == day:
                    have = slots.setdefault((r[1], r[2]), [])
                    have += [x for x in by_room(r[3].get(i, "")) if x not in have]
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    out["slots"] = [{"start": a, "end": b, "lessons": x} for (a, b), x in sorted(slots.items())]
    return out
