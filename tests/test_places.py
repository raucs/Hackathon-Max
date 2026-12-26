from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import main, places, schedule
from app.db import connect

DAY = schedule.today()
D, FAR = DAY.isoformat(), (DAY + timedelta(days=400)).isoformat()
STAMP = lambda d: d.strftime("%d%m%Y")  # noqa: E731
PERIOD = f"{STAMP(DAY)}_{STAMP(DAY + timedelta(days=13))}"
SECOND_FILE = f"/reports/schedule/prepod/78_1_{PERIOD}.html"
ROOM_FILE, STAFF_FILE = f"/reports/schedule/room/1_1_{PERIOD}.html", f"/reports/schedule/prepod/77_1_{PERIOD}.html"
INDEX = f'<div>Учебный корпус № 1</div><a href="{ROOM_FILE}">c 01 01 2026 по 14 01 2026</a><a href="{ROOM_FILE[:-4]}xls">xls</a>'
STAFF = f'<div>Кафедра примеров</div><a href="https://old.vyatsu.ru{STAFF_FILE}">период</a><div>Кафедра образцов</div><a href="{SECOND_FILE}">период</a>'


def table(names, *rows):
    head = "".join(f"<td>{n}</td>" for n in names)
    body = "".join("<tr>" + (f'<td rowspan="{len(rows)}">Сб {DAY:%d.%m.%y}</td>' if not i else "") + f"<td>{n} пара</td>" + "".join(f"<td>{x}</td>" for x in cells) + "</tr>"
                   for i, (n, *cells) in enumerate(rows))
    return f"<table><tr><td>День</td><td>Интервал</td>{head}</tr>{body}</table>"


PAGES = {places.ROOMS: INDEX, places.TEACHERS: STAFF,
         ROOM_FILE: table(["1-10", "1-9", "1-10_", "_"], (1, "ИВТб-1301<br>Физика", "&nbsp;", "", ""), (2, "", "", "Б1 ИВТб-1302-06-00 Физика", "х")),
         STAFF_FILE: table(["Примеров П.П."], (1, "1-237 Физика ИВТб-2301-06-00 ИВТб-2301-06-00, 01 подгруппа 1-237_ Физика ИВТб-2301-06-00, 02 подгруппа"), (2, "")),
         SECOND_FILE: table(["Примеров П.П."], (1, ""), (2, "1-109 Лекция ИВТб-2302-06-00"))}


@pytest.fixture(scope="module")
def c():
    with TestClient(main.app) as client:
        yield client


@pytest.fixture
def who(c, monkeypatch):
    class Page:
        def __init__(self, text): self.text = text  # noqa: E704
    monkeypatch.setattr(schedule, "_get", lambda path: Page(PAGES[path]))
    db = connect()
    db.execute("DELETE FROM cache WHERE key LIKE 'grid:%' OR key LIKE 'list:%'")
    db.close()
    schedule._failed.clear()
    yield {"Authorization": "Bearer " + c.post("/api/login/demo", json={"room": "", "role": "student", "code": "demo-1"}).json()["token"]}
    schedule._failed.clear()


def test_grid_keeps_columns_under_rowspan():
    g = places.parse_grid(PAGES[ROOM_FILE])
    assert g["names"] == ["1-10", "1-9", "1-10_", "_"]
    assert g["rows"] == [[D, "08:20", "09:50", {"0": "ИВТб-1301 Физика"}], [D, "10:00", "11:30", {"2": "Б1 ИВТб-1302-06-00 Физика", "3": "х"}]]


def test_page_without_table_is_an_error():
    with pytest.raises(ValueError):
        places.parse_grid("<p>Ведутся работы</p>")


def test_free_rooms(c, who):
    r = c.get("/api/places/rooms?building=1", headers=who).json()
    assert r["buildings"] == ["1"] and [x["start"] for x in r["slots"]] == ["08:20", "10:00"]
    assert r["rooms"] == [{"name": "1-9", "busy": ["", ""]}, {"name": "1-10", "busy": ["ИВТб-1301 Физика", "Физика, ИВТб-1302"]}]


def test_unknown_day_is_not_called_free(c, who):
    r = c.get(f"/api/places/rooms?building=1&day={FAR}", headers=who).json()
    assert r["slots"] == [] and r["rooms"] == []
    tomorrow = (DAY + timedelta(days=1)).isoformat()  # период есть, а строк этого дня в таблице нет
    assert c.get(f"/api/places/rooms?building=1&day={tomorrow}", headers=who).json()["slots"] == []


def test_teacher_search_and_day(c, who):
    first = c.get("/api/places/teachers?q=прим", headers=who).json()
    assert first == {"items": [], "ready": 0, "total": 2}
    for u in places.units(places.TEACHERS):
        places.grid(places.file_for(u, D))
    got = c.get("/api/places/teachers?q=примеров п", headers=who).json()
    assert got["items"] == [{"name": "Примеров П.П.", "departments": ["Кафедра примеров", "Кафедра образцов"]}]
    t = c.get("/api/places/teacher", params={"name": "Примеров П.П."}, headers=who).json()
    assert [x["lessons"] for x in t["slots"]] == [[{"room": "1-237", "text": f"Физика, ИВТб-2301, {n} подгруппа"} for n in (1, 2)],
                                                   [{"room": "1-109", "text": "Лекция, ИВТб-2302"}]]  # вторая пара стоит у другой кафедры


def test_site_down(c, who, monkeypatch):
    def down(path):
        raise ConnectionError(path)
    monkeypatch.setattr(schedule, "_get", down)
    assert c.get("/api/places/rooms", headers=who).status_code == 503
    assert c.get("/api/places/teachers?q=прим", headers=who).status_code == 503


def test_closed_without_login(c):
    assert c.get("/api/places/rooms").status_code == 401


def test_text_without_plan_codes():
    assert places.tidy("Б1 ИВТб-1301-06-00, 01 подгруппа Программирование Лекция Примеров П.П.") == "Программирование Лекция Примеров П.П., ИВТб-1301, 1 подгруппа"
    assert places.tidy("резервирование Колледж") == "резервирование Колледж"
    assert places.tidy("_ Экология Лекция https://example.com/abc Бб-1101-04-00") == "Экология Лекция онлайн, Бб-1101"
