"""Обычная работа: двое нажали одновременно, ответ потерялся по дороге, двухнедельное расписание кончилось."""
from datetime import timedelta

from app import bot, schedule
from app.db import connect
from app.demo import GROUP as ROOM_GROUP
from tests.test_api import c, demo, fresh_limits  # noqa: F401
from tests.test_safety import GROUP, queue_of

TEXT = "Матрица — это прямоугольная таблица чисел из строк и столбцов"


def test_two_taps_at_once_accept_one_student(c):
    host = demo(c, role="teacher")
    room = c.get("/api/me", headers=host).json()["room"]
    url = queue_of(c, host)
    for x in (demo(c, room), demo(c, room), demo(c, room)):
        c.post(url + "/join", json={}, headers=x)
    c.post(url + "/close", json={}, headers=host)
    line = c.post(url + "/draw/number", json={"number": "5"}, headers=host).json()["entries"]
    seen = {"entry": next(e["id"] for e in line if e["state"] == "now")}
    assert c.post(url + "/finished", json=seen, headers=host).status_code == 200
    # второе нажатие пришло с экрана, где отвечает ещё прежний студент
    assert [c.post(f"{url}/{x}", json=seen, headers=host).status_code for x in ("finished", "skip")] == [409, 409]
    states = [e["state"] for e in c.get(url, headers=host).json()["entries"]]
    assert sorted(states) == ["done", "now", "waiting"]
    assert c.post(url + "/finished", json={}, headers=host).status_code == 200  # открытая до обновления страница шлёт пустой запрос


def test_repeated_material_is_saved_once(c):
    u = demo(c)
    note = {"subject": "Математика", "title": "Матрицы", "body": TEXT}
    save = lambda **x: c.post("/api/materials", json={**note, **x}, headers=u)  # noqa: E731
    first = save().json()["id"]
    assert save().json()["id"] == first and save(title=" Матрицы ").json()["id"] == first
    assert save(body=TEXT + ".").json()["id"] != first
    assert c.post("/api/materials", json=note, headers=demo(c)).json()["id"] != first  # у другого человека свой конспект
    send = lambda: c.post("/api/materials/upload", data={"subject": "Математика"}, files={"files": ("Ряды.txt", TEXT.encode())}, headers=u)  # noqa: E731
    count = lambda: len(c.get("/api/graph", headers=u).json()["nodes"])  # noqa: E731
    assert send().status_code == 200
    was = count()
    assert send().status_code == 200 and count() == was


def test_blank_names_are_refused(c):
    u = demo(c)
    note = {"subject": "Математика", "title": "Матрицы", "body": TEXT}
    assert [c.post("/api/materials", json={**note, k: "   "}, headers=u).status_code for k in ("title", "subject")] == [422, 422]
    assert c.post("/api/materials/upload", data={"subject": "  "}, files={"files": ("Ряды.txt", TEXT.encode())}, headers=u).status_code == 422


def test_repeated_notice_is_sent_once(c, monkeypatch):
    monkeypatch.setattr(schedule, "for_group", lambda g, d=None: {"lessons": [{
        "date": schedule.today().isoformat(), "start": "08:20", "end": "09:50", "subject": "Математика", "kind": "Лекция", "teacher": "", "room": "", "sub": 0}]})
    t = demo(c, role="teacher")
    say = lambda text="Приходите к десяти", **x: c.post("/api/notices", data={"text": text, "grp": ROOM_GROUP}, headers=t, **x).status_code  # noqa: E731
    pdf = {"files": {"attached": ("план.txt", b"plan")}}
    assert [say(), say(), say("Приходите к девяти"), say(**pdf), say(**pdf)] == [200, 409, 200, 200, 409]
    db = connect()
    db.execute("UPDATE notices SET created_at=created_at-61 WHERE text='Приходите к десяти'")
    db.close()
    assert say() == 200  # через минуту это уже осознанный повтор


def test_bot_sees_next_period(monkeypatch):
    """В последние выходные двух недель следующая пара уже в новом файле расписания."""
    day = schedule.today()
    monday = (day + timedelta(days=1)).isoformat()
    x = {"date": monday, "start": "08:20", "end": "09:50", "subject": "Физика", "kind": "Лекция", "teacher": "", "room": "1-109", "sub": 0}
    old = {"lessons": [], "from": day.isoformat(), "to": day.isoformat(), "next": monday}
    new = {"lessons": [x], "from": monday, "to": monday, "next": None}
    monkeypatch.setattr(schedule, "for_group", lambda g, d=None: new if d and d.isoformat() >= monday else old)
    db = connect()
    text, _ = bot.lessons(db, "now", GROUP, None)
    db.close()
    assert "Дальше" in text and "Физика" in text
