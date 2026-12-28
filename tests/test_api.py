import hashlib
import hmac
import json
import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app import auth, config, files, main, schedule, split
from app.db import connect

REAL_DEFENDED = split.defended


@pytest.fixture(scope="module")
def c():
    with TestClient(main.app) as client:
        yield client


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    monkeypatch.setattr(split, "defended", lambda grp: None)  # тесты не ходят за расписанием на сайт вуза
    for x in (main.login_fails, main.account_fails, main.demo_logins):
        x.hits.clear()


SECOND = "Вариантов Глеб"  # в прошлый раз его не успели принять


def head(token):
    return {"Authorization": "Bearer " + token}


def demo(c, room="", role="student"):
    r = c.post("/api/login/demo", json={"room": room, "role": role, "code": "demo-1"})
    assert r.status_code == 200, r.text
    return head(r.json()["token"])


def office(room):
    """Администратор комнаты, вошедший своим логином: кнопкой «Сменить» им не стать."""
    with main.connect() as db:
        return head(auth.new_session(db, main.enter_room(db, room, "a1"), via="a1"))


def init_data(uid=5, token="test-token", age=0):
    data = {"auth_date": str(int(time.time()) - age), "query_id": "q", "user": json.dumps({"id": uid, "first_name": "Макс"})}
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    sign = hmac.new(secret, "\n".join(f"{k}={data[k]}" for k in sorted(data)).encode(), hashlib.sha256).hexdigest()
    return "&".join(f"{k}={quote(v)}" for k, v in data.items()) + "&hash=" + sign


def test_closed_without_login(c):
    for path in ("me", "graph", "receptions", "schedule"):
        assert c.get("/api/" + path).status_code == 401


def test_account_login_and_limit(c):
    ok = c.post("/api/login/account", json={"login": "STUD000001@vyatsu.ru", "password": "local-test", "init_data": init_data(4)})
    me = c.get("/api/me", headers=head(ok.json()["token"])).json()
    assert me["grp"] == "ИВТб-1301-06-00" and me["subgroup"] == 1 and not me["demo"]
    codes = [c.post("/api/login/account", json={"login": "stud000001", "password": "x", "init_data": init_data(4)}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_max_login_binds_account(c):
    assert c.post("/api/login/max", json={"init_data": init_data(token="other")}).status_code == 401
    assert c.post("/api/login/max", json={"init_data": init_data(age=7200)}).status_code == 401
    c.post("/api/login/max", json={"init_data": init_data()})
    c.post("/api/login/account", json={"login": "stud000001", "password": "local-test", "init_data": init_data()})
    again = c.post("/api/login/max", json={"init_data": init_data()}).json()["token"]
    assert c.get("/api/me", headers=head(again)).json()["account"]


def account(c, uid, password="local-test"):
    return c.post("/api/login/account", json={"login": "stud000001", "password": password, "init_data": init_data(uid)})


def by_max(c, uid):
    return head(c.post("/api/login/max", json={"init_data": init_data(uid)}).json()["token"])


def test_only_through_max(c):
    plain = {"login": "stud000001", "password": "local-test"}
    assert c.post("/api/login/account", json=plain).status_code == 401  # одного пароля мало
    assert c.post("/api/login/account", json={**plain, "init_data": init_data(token="other")}).status_code == 401
    forged = init_data(5).replace("%3A%205", "%3A%206")  # свой вход с чужим id
    assert forged != init_data(5) and c.post("/api/login/max", json={"init_data": forged}).status_code == 401
    for code in ("", "мимо"):
        assert c.post("/api/login/demo", json={"code": code}).status_code == 403
        assert c.post("/api/login/demo", json={"code": code, "room": "demo_123456789012"}).status_code == 403
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    assert c.post("/api/login/demo", json={"room": room}).status_code == 200


def test_account_moves_with_password_only(c):
    first = head(account(c, 21).json()["token"])
    guest = by_max(c, 22)
    text = "Матрица — это прямоугольная таблица чисел, в ней есть строки и столбцы."
    c.post("/api/materials", json={"subject": "М", "title": "Мой конспект", "body": text}, headers=guest)
    assert account(c, 22, "x").status_code == 401 and c.get("/api/me", headers=first).json()["account"]
    second = head(account(c, 22).json()["token"])
    assert c.get("/api/me", headers=first).status_code == 401  # прежний профиль потерял доступ
    assert not c.get("/api/me", headers=by_max(c, 21)).json()["account"]
    assert c.get("/api/me", headers=second).json()["name"] == "Тест Тестов"
    assert "Мой конспект" in [n["title"] for n in c.get("/api/graph", headers=second).json()["nodes"]]


def test_name_and_group_come_from_account(c):
    me = head(account(c, 23).json()["token"])
    for body in ({"name": "Другой Студент"}, {"grp": "ИВТб-1302-06-00"}):
        assert c.patch("/api/me", json=body, headers=me).status_code == 403
    assert c.patch("/api/me", json={"subgroup": 2}, headers=me).status_code == 200


def test_teacher_code_is_personal(c):
    u = by_max(c, 31)
    code = auth.teacher_code("Иванова А.И.")
    url = "/api/me/teacher"
    assert c.post(url, json={"code": code, "name": "Петров П.П."}, headers=u).status_code == 403
    assert c.post(url, json={"code": "teach-1", "name": "Иванова А.И."}, headers=u).status_code == 403
    assert c.post(url, json={"code": code.lower(), "name": "Иванова Анна Ильинична"}, headers=u).status_code == 200
    r = c.post("/api/receptions", headers=u, json={"teacher": "Петров П.П.", "subject": "Физика", "room": "1-1",
                                                   "minutes": 60, "grp": "ИВТб-1301-06-00"}).json()
    assert c.get("/api/receptions/" + r["code"], headers=u).json()["teacher"] == "Иванова А.И."


def test_stranger_sees_no_notices(c):
    db = connect()
    db.execute("UPDATE users SET grp='ИВТб-1301-06-00' WHERE max_id='31'")
    db.execute("INSERT INTO notices(space,author_id,author,grp,text,created_at) SELECT 'real',id,'И','ИВТб-1301-06-00',"
               "'Только своим',? FROM users WHERE max_id='31'", (int(time.time()),))
    stranger = by_max(c, 32)
    db.execute("UPDATE users SET grp='ИВТб-1301-06-00' WHERE max_id='32'")
    db.close()
    assert c.get("/api/notices", headers=stranger).json() == []
    mine = c.get("/api/notices", headers=head(account(c, 33).json()["token"])).json()
    assert [n["text"] for n in mine] == ["Только своим"]


def test_demo_rooms_are_isolated(c):
    a, b = demo(c), demo(c)
    room = c.get("/api/me", headers=a).json()["room"]
    assert len(room) == 17 and c.get("/api/me", headers=demo(c, room)).json()["room"] == room
    mid = c.get("/api/graph", headers=a).json()["nodes"][0]["id"]
    m = c.get(f"/api/materials/{mid}", headers=a).json()
    code = m["link"].split(room + "m_", 1)[1]
    assert c.get(f"/api/materials/{mid}", headers=b).status_code == 404
    assert c.get("/api/shared/" + code, headers=b).status_code == 404
    guest = demo(c, room)
    assert c.post("/api/shared/" + code, json={}, headers=guest).json()["id"] == mid
    assert c.patch(f"/api/materials/{mid}", json={"subject": "a", "title": "b", "body": "c" * 50}, headers=guest).status_code == 403
    c.delete(f"/api/materials/{mid}", headers=guest)
    assert c.get(f"/api/materials/{mid}", headers=a).status_code == 200


def test_upload_quiz_and_gap(c):
    u = demo(c)
    text = "Предел — это число, к которому стремится функция.\nПредел производной функции равен скорости изменения."
    r = c.post("/api/materials/upload", headers=u, data={"subject": "Математика"},
               files=[("files", ("Предел.md", text.encode())), ("files", ("bad.exe", b"0" * 99))]).json()
    assert len(r["added"]) == 1 and len(r["errors"]) == 1
    g = c.get("/api/graph", headers=u).json()
    assert any(r["added"][0] in (x["a"], x["b"]) for x in g["links"])
    quiz = c.post("/api/quiz", json={"material_id": r["added"][0]}, headers=u).json()
    assert "right" not in quiz["items"][0]
    url = f"/api/quiz/{quiz['id']}/answer"
    first = c.post(url, json={"n": 0, "choice": 0}, headers=u).json()
    second = c.post(url, json={"n": 0, "choice": first["right"]}, headers=u).json()
    assert first["quote"] in text
    assert second["level"] == ("ok" if first["right"] == 0 else "gap")  # повторный ответ не засчитан
    assert c.post(url, json={"n": 0, "choice": 0}, headers=demo(c)).status_code == 404


def test_honest_queue(c):
    teacher = demo(c, role="teacher")
    room = c.get("/api/me", headers=teacher).json()["room"]
    code = c.get("/api/receptions", headers=teacher).json()[0]["code"]
    url, student = "/api/receptions/" + code, demo(c, room)
    r = c.post(url + "/join", json={"work": "Лаба"}, headers=student).json()
    assert not r["drawn"] and len(r["entries"]) == 4 and not {"secret", "commitment", "number"} & set(r)
    assert c.post(url + "/close", json={}, headers=student).status_code == 403
    assert c.post(url + "/draw", headers=teacher).status_code == 409
    c.post(url + "/close", json={}, headers=teacher)
    assert c.post(url + "/draw", headers=student).status_code == 403
    assert c.post(url + "/join", json={}, headers=demo(c, room)).status_code == 409
    r = c.post(url + "/draw", headers=teacher).json()
    assert c.post(url + "/draw", headers=teacher).status_code == 409
    order = [e["name"] for e in r["entries"]]
    assert r["drawn"] and order == [e["name"] for e in c.get(url, headers=student).json()["entries"]]  # порядок сразу у всех один
    assert r["entries"][0]["name"] == SECOND and r["entries"][0]["state"] == "now"  # не приняли в прошлый раз
    assert [e["drawn_pos"] for e in r["entries"]] == [1, 2, 3, 4]
    late = demo(c, room)
    assert c.post(url + "/join", json={}, headers=late).json()["entries"][-1]["me"]
    assert c.post(url + "/finished", json={}, headers=late).status_code == 409
    r = c.post(url + "/skip", json={}, headers=teacher).json()
    assert r["entries"][-1]["name"] == SECOND
    for _ in range(5):
        r = c.post(url + "/finished", json={}, headers=teacher).json()
    assert all(e["state"] == "done" for e in r["entries"])


def test_reception_for_subgroup(c):
    teacher = demo(c, role="teacher")
    room = c.get("/api/me", headers=teacher).json()["room"]
    body = {"teacher": "Препод", "subject": "Физика", "room": "1-1", "minutes": 60, "subgroup": 2}
    url = "/api/receptions/" + c.post("/api/receptions", json=body, headers=teacher).json()["code"] + "/join"
    student = demo(c, room)
    assert c.post(url, json={}, headers=student).status_code == 403
    c.patch("/api/me", json={"subs": {"Физика": 2}}, headers=student)
    assert c.post(url, json={}, headers=student).status_code == 200


def test_schedule_survives_site_failure(c, monkeypatch):
    period = {"id": "1_1_21122026_03012027", "from": "2026-12-21", "to": "2027-01-03"}
    lesson = {"date": "2026-12-21", "start": "08:20", "end": "09:50", "subject": "Физика", "kind": "Лекция", "teacher": "", "room": "", "sub": 2}
    db = main.connect()
    for key, value in (("index", {"ИНБб-1301-02-00": [period]}), ("pdf:" + period["id"], {"v": [lesson]})):
        db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,1)", (key, json.dumps(value)))
    db.close()
    monkeypatch.setattr(config, "SCHEDULE_HOST", "http://127.0.0.1:9")
    schedule._failed.clear()
    r = c.get("/api/schedule?day=2026-12-26", headers=demo(c)).json()
    assert r["lessons"][0]["mine"] is False and r["subgroups"] == {"Физика": [2]}
    assert c.get("/api/groups?q=инбб13").json() == ["ИНБб-1301-02-00"]
    # копия отдаётся сразу, обновление идёт в фоне, после неудачи на экране появляется пометка
    for _ in range(100):
        if not schedule._updating:
            break
        time.sleep(0.05)
    assert "index" in schedule._failed and c.get("/api/schedule?day=2026-12-26", headers=demo(c)).json()["stale"] is True
    # без копии честный отказ, остальные разделы работают, повторно сайт не ждём
    db = main.connect()
    db.execute("DELETE FROM cache WHERE key LIKE 'pdf:%'")
    db.close()
    monkeypatch.setattr(schedule, "_get", lambda path: pytest.fail("сайт только что не ответил, спрашивать рано"))
    u = demo(c)
    gone = c.get("/api/schedule", headers=u)
    assert gone.status_code == 503 and "не отвечает" in gone.json()["detail"]
    assert all(c.get("/api/" + path, headers=u).status_code == 200 for path in ("receptions", "graph", "notices", "chat"))
    schedule._failed.clear()


def test_page_and_policy(c):
    r = c.get("/")
    assert "ВятГУру" in r.text and "https://st.max.ru" in r.headers["content-security-policy"]
    d = c.get("/api/directory").json()
    assert len(d["faculties"]) > 15 and all(h["source"].startswith("https://") for h in d["help"])
    assert c.post("/api/me/teacher", json={"code": "bad", "name": "Иванова А.И."}, headers=demo(c)).status_code == 403


def test_directory_answers_like_bot(c):
    """Поиск в «Справке» ничего не нашёл: приходит готовый ответ бота, без кнопок самого бота."""
    u, ask = demo(c), lambda q: c.get("/api/directory/answer", params={"q": q}, headers=u).json()
    r = ask("условия ПГАС")
    assert "10%" in r["text"] and all(x["url"].startswith("https://") for x in r["links"])
    assert "Пугач" in ask("ректор")["text"] and ask("корпуса")["links"]
    assert ask("фывапролдж") == {"text": "", "links": []}
    assert c.get("/api/directory/answer", params={"q": "ПГАС"}).status_code in (401, 403)


def test_delete_me(c):
    u = demo(c)
    c.delete("/api/me", headers=u)
    assert c.get("/api/me", headers=u).status_code == 401


def test_reception_only_for_labs_and_practice(c, monkeypatch):
    """Записываются на защиту практик и лабораторных, на лекцию нельзя."""
    lesson = lambda subject, kind: {"subject": subject, "kind": kind, "teacher": "Петров П.П.", "sub": 0}  # noqa: E731
    plan = [lesson("Химия", "Лекция"), lesson("История", "Лекция"), lesson("Химия", "Практическое занятие"), lesson("Сети", "Лабораторная работа")]
    monkeypatch.setattr(split, "semester", lambda grp: (plan, True))
    monkeypatch.setattr(split, "defended", REAL_DEFENDED)
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    new = lambda u, subject, name="Петров П.П.": c.post("/api/receptions", headers=u, json={"teacher": name, "subject": subject, "room": "1-1", "minutes": 60})  # noqa: E731
    elder, teacher, student = who("s102"), who("t1"), who("s101")
    assert [x["subject"] for x in c.get("/api/receptions/subjects", headers=elder).json()] == ["Сети", "Химия"]
    for u in (elder, teacher):
        assert [new(u, x).status_code for x in ("История", "Выдуманный", "Химия", "Сети")] == [409, 409, 200, 200]
    # обычный студент очередь не открывает, староста не может вписать чужое имя, а при недоступном расписании ждёт преподавателя
    assert new(student, "Химия").status_code == 403 and c.get("/api/receptions/subjects", headers=student).status_code == 403
    assert new(elder, "Химия", "Мельников М.М.").status_code == 409
    code = new(elder, "Химия").json()["code"]
    assert c.get("/api/receptions/" + code, headers=student).json()["by_teacher"] is False
    assert c.post(f"/api/receptions/{code}/join", json={}, headers=student).status_code == 200
    monkeypatch.setattr(split, "defended", lambda grp: None)
    assert new(elder, "Химия").status_code == 503 and new(teacher, "Химия").status_code == 200
    # очередь, которую студент открыл до этого правила, закрывается при запуске, остальные остаются
    db = connect()
    db.execute("UPDATE receptions SET host_id=(SELECT id FROM users WHERE space=? AND person='s101') WHERE code=?", (room, code))
    main.close_foreign_queues(db)
    db.close()
    left = c.get("/api/receptions", headers=student).json()
    assert code not in [r["code"] for r in left] and any(r["by_teacher"] for r in left) and any(not r["by_teacher"] for r in left)


def test_demo_is_filled(c):
    """У каждого студента комнаты готовые конспекты и файлы своей группы, названия конспектов не повторяются."""
    pairs = [(s, t) for s, t, _ in main.demo.NOTES]
    assert len(pairs) == len(set(pairs)) and all(s and 40 <= len(b) for s, _, b in main.demo.NOTES)
    first = demo(c)
    room = c.get("/api/me", headers=first).json()["room"]
    for pid in ("s101", "s201", "s301"):
        who = {"Authorization": "Bearer " + c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"]}
        assert len(c.get("/api/graph", headers=who).json()["nodes"]) == len(pairs)
        f = [f for n in c.get("/api/notices", headers=who).json() for f in n["files"]]
        assert f and all(c.get(x["url"]).content[:2] == b"PK" for x in f)
    assert len(pairs) + 10 < main.DEMO_MATERIALS  # эксперту есть куда добавить свои


def test_reception_is_closed_for_strangers(c, monkeypatch):
    """В очередь попадают только студенты своей группы, вторую такую же очередь открыть нельзя."""
    lesson = lambda subject, teacher: {"subject": subject, "kind": "Лабораторная работа", "teacher": teacher, "sub": 0}  # noqa: E731
    monkeypatch.setattr(split, "semester", lambda grp: ([lesson("Информатика", "Петров П.П."), lesson("Сети", "Петров П.П.")], True))
    monkeypatch.setattr(split, "defended", REAL_DEFENDED)
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    new = lambda u, subject, **extra: c.post("/api/receptions", headers=u, json={"teacher": "Петров П.П.", "subject": subject, "room": "1-1", "minutes": 60, **extra})  # noqa: E731
    teacher, elder, student = who("t1"), who("s102"), who("s101")
    assert new(teacher, "Сети").status_code == 403  # предмет группы, но ведёт его другой
    assert new(teacher, "Информатика", grp="ЮРб-1101-01-00").status_code == 403
    first, second = new(elder, "Сети").json(), new(elder, "Сети").json()
    assert second == {"code": first["code"], "existing": True}
    join = lambda u: c.post(f"/api/receptions/{first['code']}/join", json={}, headers=u).status_code  # noqa: E731
    assert [join(h) for h in (who("s201"), who("t1"), office(room))] == [403, 403, 403] and join(student) == 200
    assert c.get("/api/rating", headers=office(room)).status_code == 403
    # имя и группа в демо взяты из тестовой базы
    for body in ({"name": "Образцова Анна Игоревна"}, {"grp": "ИНБб-1302-02-00"}):
        assert c.patch("/api/me", json=body, headers=student).status_code == 403
    db = connect()
    db.execute("UPDATE receptions SET until_at=? WHERE code=?", (int(time.time()) - 60, first["code"]))
    db.close()
    codes = lambda u: [x["code"] for x in c.get("/api/receptions", headers=u).json()]  # noqa: E731
    assert first["code"] not in codes(who("s103")) and first["code"] in codes(elder) and join(who("s103")) == 409


def test_export_markdown(c):
    mine, other = demo(c), demo(c)
    body = "# Стек: LIFO?\n\nСтек — это структура данных, где последний вошёл и первый вышел. См. [[Очередь]]."
    mid = c.post("/api/materials", json={"subject": "Программирование", "title": "Стек: LIFO?", "body": body}, headers=mine).json()["id"]
    m = c.get(f"/api/materials/{mid}", headers=mine).json()
    assert m["file"]["name"] == "Стек LIFO.md"
    r = c.get(m["file"]["url"])  # MAX качает файл сам, без заголовка входа
    assert r.status_code == 200 and quote("Стек LIFO.md") in r.headers["content-disposition"]
    assert r.headers["content-disposition"].startswith("attachment") and r.headers["content-type"] == "application/octet-stream"
    text = r.content.decode()
    assert text.startswith("# Стек: LIFO?\n\nПредмет: Программирование\n\nСтек — это") and "[[Очередь]]" in text
    _, _, _, num, uid, until, sign = m["file"]["url"].split("/")
    stranger = c.get("/api/me", headers=other).json()["id"]
    for bad in ((num, stranger, until, sign), (int(num) + 1, uid, until, sign), (num, uid, int(until) + 3600, sign), (num, uid, 1, sign)):
        assert c.get("/api/export/{}/{}/{}/{}".format(*bad)).status_code == 403
    assert c.get(f"/api/files/{num}/{uid}/{until}/{sign}").status_code == 403  # подпись конспекта не открывает файлы объявлений
    assert c.get(f"/api/materials/{mid}", headers=other).status_code == 404
    c.delete(f"/api/materials/{mid}", headers=mine)
    assert c.get(m["file"]["url"]).status_code == 404


def test_export_name():
    assert files.note_name("../a\\b:*?\"<>|\n#[x]") == "a b x.md" and files.note_name("???") == "Конспект.md"
    assert files.note_text("Т", "П", "# Тема\n\nтекст") == "# Т\n\nПредмет: П\n\n# Тема\n\nтекст\n"


def test_author_deletes_but_readers_keep(c):
    """Автор убирает конспект у себя, у взявших он остаётся, прежняя ссылка больше не открывается."""
    author = demo(c)
    guest = demo(c, c.get("/api/me", headers=author).json()["room"])
    note = {"subject": "Физика", "title": "Импульс", "body": "Импульс это произведение массы тела на его скорость."}
    mid = c.post("/api/materials", json=note, headers=author).json()["id"]
    url = f"/api/materials/{mid}"
    code = c.get(url, headers=author).json()["link"].split("m_", 1)[1]
    c.post("/api/shared/" + code, json={}, headers=guest)
    c.patch(url, json={**note, "body": note["body"] + " Измеряется в кг·м/с."}, headers=author)
    assert c.delete(url, headers=author).status_code == 200
    assert c.get(url, headers=author).status_code == 404 and c.patch(url, json=note, headers=author).status_code == 404
    assert c.post(f"/api/ai/materials/{mid}/restore", headers=author).status_code == 404
    left = c.get(url, headers=guest).json()
    assert left["mine"] is False and "кг·м/с" in left["body"]
    assert c.get("/api/shared/" + code, headers=guest).status_code == 404
    c.delete(url, headers=guest)  # больше не нужен никому
    db = connect()
    assert not db.execute("SELECT 1 FROM materials WHERE id=?", (mid,)).fetchone()
    db.close()


def test_edited_text_can_be_returned(c):
    u = demo(c)
    texts = [f"Импульс это произведение массы тела на его скорость. Правка номер {i}." for i in range(8)]
    note = {"subject": "Физика", "title": "Импульс"}
    url = f"/api/materials/{c.post('/api/materials', json={**note, 'body': texts[0]}, headers=u).json()['id']}"
    back = url.replace("/api/", "/api/ai/") + "/restore"
    seen = lambda: (lambda m: (m["title"], m["body"], m["versions"]))(c.get(url, headers=u).json())  # noqa: E731
    c.patch(url, json={**note, "title": "Импульс тела", "body": texts[0]}, headers=u)
    assert seen() == ("Импульс тела", texts[0], 0)  # сменилось только название
    c.patch(url, json={**note, "body": texts[1]}, headers=u)
    c.post("/api/materials/upload", data={"subject": "Физика", "material_id": url.rsplit("/", 1)[1]},
           files={"files": ("доп.txt", ("Закон сохранения импульса. " * 3).encode())}, headers=u)
    assert "Закон сохранения" in seen()[1] and seen()[2] == 2
    assert c.post(back, headers=u).status_code == 200 and seen()[1:] == (texts[1], 1)
    c.post(back, headers=u)
    assert seen()[1:] == (texts[0], 0) and c.post(back, headers=u).status_code == 409
    for text in texts[1:]:  # хранится самый первый текст и четыре последних
        c.patch(url, json={**note, "body": text}, headers=u)
    assert seen()[2] == 5
    for _ in range(5):
        c.post(back, headers=u)
    assert seen()[1] == texts[0]


def test_join_button_only_for_those_who_can_join(c):
    """Экран прячет запись по полю refusal, и оно не расходится с ответом сервера."""
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    make = lambda sub: c.post("/api/receptions", headers=who("t1"), json={"teacher": "Петров П.П.", "subject": f"Сети {sub}", "room": "1-1", "minutes": 60, "subgroup": sub}).json()["code"]  # noqa: E731
    whole, second = make(0), make(2)
    for code, can in ((whole, {"s102", "s106", "s107"}), (second, {"s102", "s106"})):
        for pid in ("t1", "t2", "a1", "s201", "s107", "s106", "s102"):  # чужая группа и подгруппа, преподаватели, администратор
            h = office(room) if pid == "a1" else who(pid)
            seen = c.get(f"/api/receptions/{code}", headers=h).json()["refusal"]
            r = c.post(f"/api/receptions/{code}/join", json={}, headers=h)
            assert (r.status_code == 200) == (pid in can) == (seen == ""), (pid, seen)
            assert seen == "" or r.json()["detail"] == seen


def test_one_reception_for_all_groups(c):
    """Преподаватель принимает сразу несколько групп: одна очередь, один жребий, у каждой группы свои непринятые."""
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    a, b, d = "ИНБб-1301-02-00", "ИНБб-1302-02-00", "ИНБс-1301-01-00"
    t, one, two, three = who("t1"), who("s101"), who("s201"), who("s301")
    assert [g["grp"] for g in c.get("/api/receptions/groups", headers=t).json()] == [a, b, d]
    assert c.get("/api/receptions/groups", headers=one).status_code == 403
    new = lambda u, *groups, subject="Сети", sub=0: c.post("/api/receptions", headers=u, json={"teacher": "Любой", "subject": subject, "room": "1-1", "minutes": 60, "subgroup": sub, "groups": groups})  # noqa: E731
    step = lambda u, code, name, **x: c.post(f"/api/receptions/{code}/{name}", json=x, headers=u)  # noqa: E731
    sees = lambda u, code: code in [r["code"] for r in c.get("/api/receptions", headers=u).json()]  # noqa: E731
    assert new(who("s102"), a, b).status_code == 403  # староста только для своей
    code = new(t, b).json()["code"]
    assert sees(t, code) and sees(two, code) and not sees(one, code) and step(one, code, "join").status_code == 403
    assert step(two, code, "join").status_code == 200
    # запись ещё идёт: приём расширяется, записанные остаются
    assert new(t, a, b).json() == {"code": code, "added": "ИНБб-1301"}
    assert sees(one, code) and not sees(three, code) and step(one, code, "join").status_code == 200
    assert new(t, a).json() == {"code": code, "existing": True}
    seen = c.get(f"/api/receptions/{code}", headers=one).json()
    assert seen["groups"] == [a, b] and sorted(e["grp"] for e in seen["entries"]) == [a, b]
    assert "ИНБб-1301, ИНБб-1302" in step(three, code, "join").json()["detail"]
    step(t, code, "close")
    assert new(t, a, b, d).status_code == 409  # список закрыт, менять состав поздно
    assert c.post(f"/api/receptions/{code}/draw", headers=t).status_code == 200
    step(t, code, "finished"), step(t, code, "end")
    left = next(e for e in c.get(f"/api/receptions/{code}", headers=t).json()["entries"] if e["state"] != "done")
    # непринятый идёт первым и в следующем приёме для всех, остальные нет
    code = new(t, a, b, d).json()["code"]
    for u in (one, two, three):
        assert step(u, code, "join").status_code == 200
    step(t, code, "close")
    assert [e["name"] for e in c.get(f"/api/receptions/{code}", headers=t).json()["entries"] if e["prio"]] == [left["name"]]


def test_all_groups_checked_by_schedule(c, monkeypatch):
    monkeypatch.setattr(split, "defended", REAL_DEFENDED)
    a, b, d = "ИНБб-1301-02-00", "ИНБб-1302-02-00", "ИНБс-1301-01-00"
    lab = lambda subject: {"subject": subject, "kind": "Лабораторная работа", "teacher": "Петров П.П.", "sub": 0}  # noqa: E731
    monkeypatch.setattr(split, "semester", lambda grp: ([lab("Информатика"), lab("Физика")] if grp != d else [lab("Физика")], True))
    t = demo(c, role="teacher")
    assert {g["grp"]: g["subjects"] for g in c.get("/api/receptions/groups", headers=t).json()}[b] == ["Информатика"]
    new = lambda subject, *groups: c.post("/api/receptions", headers=t, json={"teacher": "", "subject": subject, "room": "1-1", "minutes": 60, "groups": groups} | {"teacher": "Я я"}).status_code  # noqa: E731
    assert new("Физика", a, b) == 403 and new("Информатика", a, d) == 409 and new("Информатика", a, b) == 200


def test_teacher_writes_to_chosen_group(c, monkeypatch):
    lesson = {"date": "2026-12-26", "start": "08:20", "end": "09:50", "subject": "Математика", "kind": "Лекция", "teacher": "", "room": "", "sub": 0}
    monkeypatch.setattr(schedule, "for_group", lambda g, d=None: {"lessons": [lesson if g != "ИНБс-1301-01-00" else {**lesson, "subject": "Физкультура"}]})
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    t, a, b = who("t1"), "ИНБб-1301-02-00", "ИНБб-1302-02-00"
    say = lambda u, **x: c.post("/api/notices", headers=u, data=x).status_code  # noqa: E731
    reads = lambda pid: "Только второй" in c.get("/api/notices", headers=who(pid)).text  # noqa: E731
    assert {p["id"][:2] for p in c.get(f"/api/notices/people?grp={b}", headers=t).json()} == {"s2"}
    assert say(t, text="Только второй", grp=b) == 200 and reads("s201") and not reads("s101") and not reads("s301")
    assert "Только второй" in c.get(f"/api/notices?grp={b}", headers=t).text and "Только второй" not in c.get(f"/api/notices?grp={a}", headers=t).text
    assert say(t, text="Не моя группа", grp="ИНБс-1301-01-00") == 403 and say(who("s101"), text="Я студент", grp=b) == 403
    assert "Только второй" not in c.get(f"/api/notices?grp={b}", headers=who("s101")).text  # студенту чужая группа не открывается
    assert c.get("/api/me", headers=t).json()["grp"] == a


def test_planned_reception(c):
    from datetime import datetime, timedelta
    from app.topics import MSK
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}).json()["token"])  # noqa: E731
    t, s, later = who("t1"), who("s201"), datetime.now(MSK) + timedelta(days=2)
    new = lambda **x: c.post("/api/receptions", headers=t, json={"teacher": "Любой", "subject": "Сети", "room": "1-1", "minutes": 60, "groups": ["ИНБб-1302-02-00"], **x})  # noqa: E731
    at = lambda d: {"day": d.date().isoformat(), "start": d.strftime("%H:%M")}  # noqa: E731
    for bad in (at(later - timedelta(days=3)), at(later + timedelta(days=200)), {"day": at(later)["day"]}, {"start": "10:00"}, {**at(later), "start": "25:00"}):
        assert new(**bad).status_code == 400, bad
    code = new(**at(later)).json()["code"]
    seen = next(r for r in c.get("/api/receptions", headers=s).json() if r["code"] == code)
    assert seen["start_at"] == int(later.replace(second=0, microsecond=0).timestamp()) and seen["until_at"] == seen["start_at"] + 3600
    assert c.post(f"/api/receptions/{code}/join", json={}, headers=s).status_code == 200  # запись открыта заранее
    assert new().json()["code"] != code  # начать сейчас запланированный не мешает
    assert new(**at(later + timedelta(minutes=30))).json() == {"code": code, "existing": True}  # пересекается по времени
    assert new(**at(later + timedelta(minutes=61))).json()["code"] != code


def test_teacher_sees_own_lessons_in_all_groups(c, monkeypatch):
    day = schedule.today().isoformat()
    base = {"date": day, "start": "08:20", "end": "09:50", "subject": "Математика", "kind": "Лекция", "teacher": "", "room": "1-1", "sub": 0}
    lab = lambda start, room: {**base, "start": start, "end": start[:3] + "59", "subject": "Информатика", "kind": "Лабораторная работа", "room": room, "sub": 1}  # noqa: E731
    a, b, d = "ИНБб-1301-02-00", "ИНБб-1302-02-00", "ИНБс-1301-01-00"
    plans = {a: [base, lab("10:00", "1-2")], b: [base, lab("11:45", "1-3"), {**base, "start": "14:00", "subject": "Физкультура"}]}

    def for_group(g, when=None):
        if g not in plans:
            raise LookupError("нет ответа")
        return {"group": g, "from": day, "to": day, "lessons": plans[g], "updated_at": 5, "source": "", "prev": None, "next": None}
    monkeypatch.setattr(schedule, "for_group", for_group)
    monkeypatch.setattr(split, "apply", lambda db, space, grp, lessons: lessons)
    t = demo(c, role="teacher")
    s = c.get("/api/schedule?everywhere=true", headers=t).json()
    assert [(x["start"], x["groups"]) for x in s["lessons"]] == [("08:20", [a, b]), ("10:00", [a]), ("11:45", [b])] and s["skipped"] == [d]
    assert len(c.get("/api/schedule", headers=t).json()["lessons"]) == 2  # одна группа, как раньше
    student = demo(c)
    assert len(c.get("/api/schedule?everywhere=true", headers=student).json()["lessons"]) == 2
    # тема общей лекции ставится сразу всем её группам, чужая группа не проходит целиком
    put = lambda **x: c.post("/api/topics", headers=t, json={"day": day, "start": "08:20", "subject": "Математика", "title": "Пределы", **x}).status_code  # noqa: E731
    assert put(groups=[a, d]) == 503 and all(not x["topic"] for x in c.get("/api/schedule?everywhere=true", headers=t).json()["lessons"])
    assert put(groups=[a, b]) == 200
    first = c.get("/api/schedule?everywhere=true", headers=t).json()["lessons"][0]
    assert first["topic"]["title"] == "Пределы" and first["groups"] == [a, b]
