import time
from datetime import timedelta

import pytest

from app import auth, config, files, main, moodle, schedule, topics
from app.demo import NOTICES as notices
from app.db import connect
from tests.test_api import c, demo, fresh_limits, head, init_data  # noqa: F401

DAY = schedule.today().isoformat()


def lesson(start="00:00", end="23:59", subject="Математика", sub=0, day=DAY):
    return {"date": day, "start": start, "end": end, "subject": subject, "kind": "Лекция", "teacher": "", "room": "", "sub": sub}


@pytest.fixture
def plan(monkeypatch):
    def use(*lessons):
        monkeypatch.setattr(schedule, "for_group", lambda *a: {"lessons": list(lessons), "updated_at": 0, "source": ""})
    return use


def put(c, who, x, title, **more):
    return c.post("/api/topics", headers=who, json={"day": x["date"], "start": x["start"], "subject": x["subject"],
                                                    "sub": x["sub"], "title": title, **more})


def pair(c):
    student = demo(c)
    room = c.get("/api/me", headers=student).json()["room"]
    return student, demo(c, room, "teacher")


def nodes(c, who):
    return {n["title"]: n for n in c.get("/api/graph", headers=who).json()["nodes"]}


def test_topic_comes_when_lesson_starts(c, plan):
    student, teacher = pair(c)
    later = lesson(day=(schedule.today() + timedelta(days=1)).isoformat())
    current = lesson()
    plan(current, later)
    assert put(c, student, current, "Ряды Фурье").status_code == 403
    assert put(c, teacher, lesson(subject="Нет такой"), "Предел").status_code == 404
    assert put(c, teacher, current, "Матрицы поворота").status_code == 200
    assert put(c, teacher, later, "Ряды Фурье").status_code == 200
    g = nodes(c, student)
    assert g["Матрицы поворота"]["live"] and g["Матрицы поворота"]["empty"] and "Ряды Фурье" not in g
    assert put(c, teacher, later, "Ряды Фурье", at_once=True).status_code == 200
    g = c.get("/api/graph", headers=student).json()
    ids = {n["title"]: n["id"] for n in g["nodes"]}
    kinds = {(e["a"], e["b"]): e["kind"] for e in g["links"]}
    assert kinds[tuple(sorted((ids["Матрицы поворота"], ids["Ряды Фурье"])))] == "course"
    assert "auto" in {e["kind"] for e in g["links"] if ids["Матрицы поворота"] in (e["a"], e["b"])}
    # чужая комната ничего не видит
    assert "Матрицы поворота" not in nodes(c, demo(c))


def test_copy_belongs_to_student(c, plan):
    student, teacher = pair(c)
    x = lesson()
    plan(x)
    put(c, teacher, x, "Предел")
    mid = nodes(c, student)["Предел"]["id"]
    put(c, teacher, x, "Предел функции")
    assert nodes(c, student)["Предел функции"]["id"] == mid
    text = "Предел функции — это число, к которому стремятся значения функции."
    up = c.post("/api/materials/upload", headers=student, data={"subject": "Математика", "material_id": mid},
                files=[("files", ("Лекция.md", text.encode()))])
    assert up.json() == {"added": [mid], "errors": []}
    assert text in c.get(f"/api/materials/{mid}", headers=student).json()["body"]
    assert c.post("/api/materials/upload", headers=teacher, data={"subject": "М", "material_id": mid},
                  files=[("files", ("a.md", text.encode()))]).status_code == 404
    put(c, teacher, x, "")
    assert "Предел функции" in nodes(c, student)  # конспект студента не пропал
    put(c, teacher, x, "Ряды")
    c.delete(f"/api/materials/{nodes(c, student)['Ряды']['id']}", headers=student)
    assert "Ряды" not in nodes(c, student)


def test_topic_meets_own_note(c, plan):
    """Тема, по которой у студента уже есть конспект, не заводит вторую пустую точку."""
    student, teacher = pair(c)
    x = lesson()
    plan(x)
    own = nodes(c, student)["Производная функции"]["id"]
    put(c, teacher, x, "Производная функции")
    same = [n for n in c.get("/api/graph", headers=student).json()["nodes"] if n["title"] == "Производная функции"]
    assert [(n["id"], n["live"], n["empty"]) for n in same] == [(own, True, False)]
    # преподаватель исправил тему: конспект остаётся под своим именем, новая тема приходит отдельно
    put(c, teacher, x, "Предел последовательности")
    g = nodes(c, student)
    assert g["Производная функции"]["id"] == own and not g["Производная функции"]["live"]
    assert g["Предел последовательности"]["live"] and g["Предел последовательности"]["empty"]
    put(c, teacher, x, "")
    assert "Производная функции" in nodes(c, student) and "Предел последовательности" not in nodes(c, student)


def test_topic_only_for_its_subgroup(c, plan):
    student, teacher = pair(c)  # демо-студент в первой подгруппе
    x = lesson(sub=2)
    plan(x)
    put(c, teacher, x, "Вторая подгруппа")
    assert "Вторая подгруппа" not in nodes(c, student)


def section(n, name, summary="", **more):
    return {"section": n, "name": name, "summary": summary, **more}


def test_topic_from_sections():
    day = "2026-12-26"
    pick = lambda s, marker=0, used=(): moodle.pick_topic(s, marker, day, set(used))  # noqa: E731
    assert pick([section(1, "Лекция 5. Предел функции (26.12.2026)"), section(2, "Ряды")], 2) == "Предел функции"
    assert pick([section(1, "Тема 3", "<p>26 декабря</p><p>Матрицы &amp; векторы</p>")]) == "Матрицы & векторы"
    assert pick([section(1, "Ряды 26.12.2025"), section(2, "Ряды 126.12"), section(3, "26 декабря 2025 Ряды")]) == ""
    assert pick([section(1, "Тема 1"), section(2, "Тема 2. Интеграл")], 2) == "Интеграл"
    assert pick([section(2, "Интеграл")], 2, ["интеграл"]) == ""  # выделение забыли передвинуть
    assert pick([section(1, "Ряды 26.12", uservisible=False), section(0, "Общее 26.12")]) == ""
    assert pick([section(1, "Тематика рядов 26.12")]) == "Тематика рядов"


def test_course_by_subject():
    courses = [{"id": 1, "fullname": "Математика для экономистов"}, {"id": 2, "fullname": "Математика (ИВТб)"},
               {"id": 3, "fullname": "Физика"}]
    assert moodle.pick_course(courses, "Математика")["id"] == 2
    assert moodle.pick_course(courses, "История") is None


def test_sync(c, plan, monkeypatch):
    x = lesson()
    plan(x, {**x, "kind": "Практическое занятие", "start": "00:01"})
    monkeypatch.setattr(config, "MOODLE_GROUP", "ТЕСТ-1")
    monkeypatch.setattr(moodle, "_state", {"token": "t", "user": 7})
    monkeypatch.setattr(moodle, "_checked", {})
    name = ["Лекция 1. Ряды"]

    def answer(function, **params):
        if function == "core_enrol_get_users_courses":
            assert params["userid"] == 7
            return [{"id": 5, "fullname": "Математика", "marker": 1}]
        return [section(1, name[0])]
    monkeypatch.setattr(moodle, "call", answer)
    db = connect()
    rows = lambda: [(t["title"], t["source"]) for t in db.execute("SELECT * FROM topics WHERE grp='ТЕСТ-1'")]  # noqa: E731
    now = time.time()
    if now < topics.moment(DAY, "00:01"):
        pytest.skip("полночь")
    moodle.sync()
    assert rows() == [("Ряды", "moodle")]
    name[0] = "Ряды Фурье"
    moodle.sync()
    assert rows() == [("Ряды", "moodle")]  # сверяем не чаще раза в пять минут
    moodle._checked.clear()
    moodle.sync()
    assert rows() == [("Ряды Фурье", "moodle")]
    with main.tx(db):
        topics.put(db, "real", "ТЕСТ-1", x, "Как сказал преподаватель", "teacher")
    moodle._checked.clear()
    moodle.sync()
    assert rows() == [("Как сказал преподаватель", "teacher")]
    db.close()


def test_choices(c, plan, monkeypatch):
    student, teacher = pair(c)
    x = lesson()
    plan(x)
    url = "/api/topics/choices?subject=Математика"
    assert c.get(url, headers=student).status_code == 403
    put(c, teacher, x, "Предел функции")
    got = c.get(url, headers=teacher).json()
    assert got["source"] == "demo" and {"title": "Предел функции", "used": True} in got["items"]
    assert c.get("/api/topics/choices?subject=Нет", headers=teacher).json()["items"] == []
    monkeypatch.setattr(moodle, "_choices", {})
    monkeypatch.setattr(moodle, "course_sections", lambda s: ({"id": 1}, [
        section(0, "Общее"), section(1, "Тема 1. Ряды"), section(2, "Тема 2"), section(3, "Ряды"),
        section(4, "Скрытая", uservisible=False), section(5, "Лекция 3. Интеграл (12.01)")]))
    assert moodle.choices("Математика") == ["Ряды", "Интеграл"]


def real(c, code_name=None):
    h = head(c.post("/api/login/account", json={"login": "stud000001", "password": "local-test", "init_data": init_data(41)}).json()["token"])
    if code_name is not None:
        r = c.post("/api/me/teacher", json={"code": auth.teacher_code(code_name), "name": code_name}, headers=h)
        return h, r.status_code
    return h


def test_teacher_owns_only_own_lessons(c, plan):
    mine, other = lesson(), {**lesson(subject="Физика"), "teacher": "Левин М.Н."}
    plan({**mine, "teacher": "Иванова А.И."}, other)
    assert real(c, "Иванова")[1] == 400
    h, code = real(c, "Иванова Анна  Ильинична")
    assert code == 200 and c.get("/api/me", headers=h).json()["person"] == "Иванова А.И."
    assert c.patch("/api/me", json={"name": "Левин М.Н."}, headers=h).status_code == 403
    assert put(c, h, mine, "Ряды").status_code == 200
    refused = put(c, h, other, "Ряды")
    assert refused.status_code == 403 and "Левин М.Н." in refused.json()["detail"]
    got = {x["subject"]: x for x in c.get("/api/schedule", headers=h).json()["lessons"]}
    assert got["Математика"]["own"] and not got["Физика"]["mine"]
    put(c, h, mine, "")
    plan(other)
    assert c.post("/api/notices", data={"text": "Всем привет"}, headers=h).status_code == 403
    c.delete("/api/me", headers=h)


def test_demo_teacher_from_emulator(c, plan):
    student = demo(c)
    room = c.get("/api/me", headers=student).json()["room"]
    enter = lambda pid: {"Authorization": "Bearer " + c.post(  # noqa: E731
        "/api/login/demo", json={"room": room, "person": pid}).json()["token"]}
    x = lesson()
    plan({**x, "teacher": "Настоящий П.П."})
    assert put(c, enter("t2"), x, "Предел").status_code == 403
    assert put(c, enter("t1"), x, "Предел").status_code == 200
    seen = c.get("/api/schedule", headers=student).json()["lessons"][0]
    assert seen["teacher"] == "Образцова А.И." and seen["topic"]["title"] == "Предел"
    assert c.post("/api/login/demo", json={"room": room, "person": "s999"}).status_code == 404


def test_each_guest_is_a_new_student(c):
    """Пока есть свободные, студенты не повторяются. Потом ссылка всё равно открывается: место отдаёт вошедший раньше всех."""
    first = c.get("/api/me", headers=demo(c)).json()
    ids = [c.get("/api/me", headers=demo(c, first["room"])).json() for _ in range(25)]
    assert len({x["person"] for x in [first, *ids[:22]]}) == 23
    assert [x["person"] for x in ids[22:]] == [first["person"], ids[0]["person"], ids[1]["person"]]
    assert not any(x["elder"] for x in ids)  # старостой по ссылке случайно не становятся


def test_notices(c, plan):
    first, teacher = pair(c)
    room = c.get("/api/me", headers=first).json()["room"]
    second = {"Authorization": "Bearer " + c.post("/api/login/demo", json={"room": room, "person": "s102"}).json()["token"]}
    plan(lesson())
    texts = lambda who: [n["text"] for n in c.get("/api/notices", headers=who).json() if not n["read"]]  # noqa: E731
    assert len(texts(first)) == len([n for n in notices if n[1] == "ИНБб-1301-02-00"]) + 1  # объявления из заготовки и темы курсовых
    say = lambda who, **x: c.post("/api/notices", headers=who, data=x).status_code  # noqa: E731
    assert say(first, text="Всем привет") == 403
    assert say(teacher, text="Второй подгруппе", subgroup=2) == 200
    assert say(teacher, text="Лично", to="s101") == 200
    assert say(teacher, text="Чужой группе", to="s201") == 404
    assert "Второй подгруппе" in texts(second) and "Второй подгруппе" not in texts(first)
    assert "Лично" in texts(first) and "Лично" not in texts(second)
    private = next(n["id"] for n in c.get("/api/notices", headers=first).json() if n["text"] == "Лично")
    assert c.post(f"/api/notices/{private}/read", json={}, headers=second).status_code == 404
    assert c.post(f"/api/notices/{private}/read", json={}, headers=first).status_code == 200
    assert "Лично" not in texts(first)
    assert next(n for n in c.get("/api/notices", headers=teacher).json() if n["id"] == private)["seen"] == 1
    c.delete(f"/api/notices/{private}", headers=first)
    assert private in [n["id"] for n in c.get("/api/notices", headers=teacher).json()]
    assert texts(demo(c)) == texts(demo(c)) and "Лично" not in texts(demo(c))


def test_files_only_for_recipients(c, plan):
    first, teacher = pair(c)
    room = c.get("/api/me", headers=first).json()["room"]
    second = {"Authorization": "Bearer " + c.post("/api/login/demo", json={"room": room, "person": "s102"}).json()["token"]}
    plan(lesson())
    send = lambda who, name, data, **x: c.post("/api/notices", headers=who, data={"text": "Методичка", **x},  # noqa: E731
                                               files=[("attached", (name, data))])
    page = b"<script>alert(1)</script>"
    assert send(first, "a.pdf", b"x").status_code == 403
    for name, data in (("a.html", page), ("a.svg", page), ("a.exe", b"x"), ("безрасширения", b"x"), ("a.pdf", b""),
                       ("a.pdf", b"x" * (files.MAX_SIZE["demo"] + 1))):
        assert send(teacher, name, data).status_code == 400, name
    assert send(teacher, "../../Методичка №1.pdf", page, subgroup=2).status_code == 200
    f = c.get("/api/notices", headers=second).json()[0]["files"][0]
    assert f["name"] == "Методичка №1.pdf" and f["size"] == len(page)
    assert all(f["name"] != "Методичка №1.pdf" for n in c.get("/api/notices", headers=first).json() for f in n["files"])
    r = c.get(f["url"])  # MAX качает файл сам, без заголовка входа
    assert r.content == page and r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment") and r.headers["x-content-type-options"] == "nosniff"
    fid, uid, until, sign = f["url"].split("/")[3:]
    me = c.get("/api/me", headers=first).json()["id"]
    for bad in ((fid, me, until, sign), (fid, uid, int(until) + 3600, sign), (int(fid) + 1, uid, until, sign), (fid, uid, 1, sign)):
        assert c.get("/api/files/{}/{}/{}/{}".format(*bad)).status_code == 403
    nid = c.get("/api/notices", headers=second).json()[0]["id"]
    c.post(f"/api/notices/{nid}/read", json={}, headers=second)
    kept = next(n for n in c.get("/api/notices", headers=second).json() if n["id"] == nid)
    assert kept["read"] and c.get(kept["files"][0]["url"]).status_code == 200  # прочитанное не пропадает
    c.patch("/api/me", json={"subgroup": 1}, headers=second)
    assert c.get(f["url"]).status_code == 404  # адрес есть, а доступа уже нет
    c.patch("/api/me", json={"subgroup": 2}, headers=second)
    before = len(list(files.DIR.iterdir()))
    c.delete(f"/api/notices/{nid}", headers=teacher)
    assert c.get(f["url"]).status_code == 404 and len(list(files.DIR.iterdir())) == before - 1


def test_file_quota(c, plan, monkeypatch):
    _, teacher = pair(c)
    plan(lesson())
    monkeypatch.setitem(files.QUOTA, "demo", 0)
    assert c.post("/api/notices", headers=teacher, data={"text": "Методичка"},
                  files=[("attached", ("a.pdf", b"x"))]).status_code == 400


def test_history_topics():
    mod = lambda i, name, kind="resource": {"id": i, "name": name, "modname": kind}  # noqa: E731
    got = moodle.course_topics([
        section(0, "Общее") | {"id": 1, "modules": [mod(1, "Новости", "forum"), mod(2, "Лекция 1. Множества.pdf")]},
        section(1, "Тема 1. Графы") | {"id": 2, "modules": [mod(3, "Лекция. Деревья")]},
        section(2, "Лекции") | {"id": 3, "modules": [mod(4, "Автоматы.pptx"), mod(5, "Тест по автоматам", "quiz"), mod(6, "Список литературы")]},
        section(3, "Практические занятия") | {"id": 4, "modules": [mod(7, "Задача 1")]},
        section(4, "Информационная безопасность") | {"id": 5}, section(5, "Контроль версий") | {"id": 6}, section(6, "Итоговый контроль") | {"id": 7}])
    assert [t for _, t in got] == ["Множества", "Графы", "Автоматы", "Информационная безопасность", "Контроль версий"]
    assert moodle.course_name("Дискретная математика (ИВТб-1301) 09.03.01 2023/2024 уч. год") == "Дискретная математика"
    assert moodle.course_name("Математика ФАВТ 2022 г.") == "Математика ФАВТ" and moodle.course_name("Графы 2022 группа") == "Графы группа"
    titles = {"Видеолекция 1. Условная вероятность": "Условная вероятность", "Система случайных величин (часть 1)": "Система случайных величин (часть 1)",
              "Лекция 3. Интеграл (12.01)": "Интеграл"}
    assert {n: moodle.section_title({"name": n}) for n in titles} == titles
    assert moodle._NO_LECTURES.search("Проверка остаточных знаний по дисциплинам")
    assert moodle.term(topics.moment("2023-09-01", "10:00")) == "осень 2023"


def test_only_lectures():
    names = ["Л1.1 Модели данных", "П1.1 Модели данных", "С1.1 Подготовка к аудиторным занятиям", "Л1.2. Ключи", "П Тест по разделу", "Занятия"]
    got = moodle.course_topics([section(i, n) | {"id": i} for i, n in enumerate(names, 1)])
    assert [t for _, t in got] == ["Модели данных", "Ключи"]
    names = ["Глава 8. Стили речи", "20. Проблемы", "П3.2 Этика", "КВР1 Консультации", "Э1 Экзамен", "Общие материалы по дисциплине", "Вводный раздел",
             "О модуле", "Анкеты обратной связи", "3D-графика", "Системы и сети"]
    got = moodle.course_topics([section(i, n) | {"id": i} for i, n in enumerate(names, 1)])
    assert [t for _, t in got] == ["Стили речи", "Проблемы", "3D-графика", "Системы и сети"]
    courses = [{"id": 1, "fullname": "Экономика организации"}, {"id": 2, "fullname": "Экономика"}, {"id": 3, "fullname": "Защита информации"}]
    assert moodle.pick_course(courses, "Экономика организаций (предприятий)")["id"] == 1
    assert moodle.pick_course(courses, "Программно-аппаратные средства защиты информации") is None
    names = ["Криптографические методы защиты информации", "Организационное и правовое обеспечение информационной безопасности", "Основы информационной безопасности",
             "Программно-аппаратные средства обеспечения информационной безопасности", "Комплексная защита объектов информатизации"]
    real = [{"id": i, "fullname": n} for i, n in enumerate(names)]
    assert moodle.pick_course(real, "Программно-аппаратные средства защиты информации")["id"] == 3


def test_slow_moodle_gets_second_try(monkeypatch):
    seen = []

    def call(function, wait=60, **params):
        seen.append(wait)
        if len(seen) == 1:
            raise moodle.MoodleError("ReadTimeout")
        return "ok"
    monkeypatch.setattr(moodle, "call", call)
    assert moodle.patient("x", a=1) == "ok" and seen == [180, 180]


def test_service_courses_and_parts():
    def got(*names):
        return [t for _, t in moodle.course_topics([section(i, n) | {"id": i} for i, n in enumerate(names, 1)])]
    assert got("Модуль 1. Математический анализ", "Модуль 2. Линейная алгебра") == ["Математический анализ", "Линейная алгебра"]
    assert got("Модуль 1. Сети", "ВОЛС", "SDH", "Ряды", "Модули программы") == ["ВОЛС", "SDH", "Ряды"]
    assert got("Подготовка и прохождение промежуточной аттестации", "ДОКУМЕНТЫ ПО ПРАКТИКЕ", "Подготовка данных", "Модуль памяти") == ["Подготовка данных", "Модуль памяти"]
    for name in ("Физическая культура и спорт", "Элективные дисциплины по физической культуре", "Производственная практика", "Учебная ознакомительная практика",
                 "Государственная итоговая аттестация", "Информация для студентов по обучению"):
        assert moodle._NO_LECTURES.search(name), name
    for name in ("Физика", "Теория и практика перевода", "Физические основы электроники", "Информационные системы"):
        assert not moodle._NO_LECTURES.search(name), name


def test_history(c, plan, monkeypatch):
    me = c.post("/api/login/account", json={"login": "stud000001", "password": "local-test", "init_data": init_data(41)}).json()["token"]
    grp = c.get("/api/me", headers=head(me)).json()["grp"]
    plan(lesson(subject="Математика"))
    for k, v in {"MOODLE_GROUP": grp, "MOODLE_URL": "https://moodle.test", "MOODLE_TOKEN": "t", "VYATSU_LOGIN": "stud000001"}.items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(moodle, "_state", {"token": "t", "user": 7})
    monkeypatch.setattr(moodle, "_history", {"next": 0.0, "state": "loading", "text": ""})
    old = topics.moment("2023-09-01", "10:00")

    def answer(function, **params):
        if function == "core_enrol_get_users_courses":
            return [{"id": 5, "fullname": "Математика 2026", "startdate": old + 9}, {"id": 6, "fullname": "Философия", "startdate": old}, {"id": 7, "fullname": "Закрытый"}]
        if params["courseid"] == 7:
            raise moodle.MoodleError("requireloginerror")
        return [section(1, "Тема 1. Ряды" if params["courseid"] == 5 else "Стоики") | {"id": 1}, section(2, "Пределы и ряды") | {"id": 2}]
    monkeypatch.setattr(moodle, "call", answer)
    moodle.load_history()
    g = c.get("/api/graph", headers=head(me)).json()
    assert g["moodle"]["state"] == "ok"
    now = moodle.term(int(time.time()))  # семестр ставим только предметам из расписания
    assert {(n["subject"], n["title"], n["term"]) for n in g["nodes"] if n["subject"] in ("Математика", "Философия")} == {
        ("Математика", "Ряды", now), ("Математика", "Пределы и ряды", now),
        ("Философия", "Стоики", ""), ("Философия", "Пределы и ряды", "")}
    # второй проход и второй запрос ничего не удваивают, удалённая тема не возвращается
    gone = next(n["id"] for n in g["nodes"] if n["title"] == "Стоики")
    c.delete(f"/api/materials/{gone}", headers=head(me))
    moodle._history["next"] = 0
    moodle.load_history()
    assert len(c.get("/api/graph", headers=head(me)).json()["nodes"]) == len(g["nodes"]) - 1
    # лекции пометили кодами: лишнее уходит, а тема с конспектом остаётся
    kept = next(n["id"] for n in g["nodes"] if n["title"] == "Ряды")
    db = connect()
    db.execute("UPDATE materials SET body='мой конспект' WHERE id=?", (kept,))
    db.close()
    first = moodle.call
    monkeypatch.setattr(moodle, "course_name", lambda s: "Философия и логика")  # курс переименовали
    monkeypatch.setattr(moodle, "call", lambda f, **p: first(f, **p) if f != "core_course_get_contents" or p["courseid"] == 7 else
                        [section(1, "П1.1 Ряды") | {"id": 1}, section(2, "Л1.1 Пределы и ряды") | {"id": 2}])
    moodle._history["next"] = 0
    moodle.load_history()
    left = [(n["subject"], n["title"]) for n in c.get("/api/graph", headers=head(me)).json()["nodes"]]
    assert sorted(t for t in left if t[0] in ("Математика", "Философия", "Философия и логика")) == [
        ("Математика", "Пределы и ряды"), ("Математика", "Ряды"), ("Философия и логика", "Пределы и ряды")]
    # одногруппник получает только предметы из расписания
    db = connect()
    db.execute("INSERT INTO users(name,grp,account,created_at) VALUES('Другой',?, 'stud000099', 0)", (grp,))
    u = db.execute("SELECT * FROM users WHERE account='stud000099'").fetchone()
    assert {t["subject"] for t in topics.history_waiting(db, u)} == {"Математика"}
    db.close()

    def refuse(*a, **k):
        raise moodle.MoodleError("invalidlogin")
    monkeypatch.setattr(moodle, "call", refuse)
    moodle._history["next"] = 0
    moodle.load_history()
    assert "логин" in c.get("/api/graph", headers=head(me)).json()["moodle"]["text"]


def test_demo_matrices_connect_two_subjects(c):
    """На этом примере держится рассказ о графе: матрицы нужны и в математике, и в информатике. Случайных связей по слову «друг» нет."""
    g = c.get("/api/graph", headers=demo(c)).json()
    at = {n["title"]: n["id"] for n in g["nodes"]}
    ties = {frozenset((x["a"], x["b"])): x["why"] for x in g["links"]}
    assert "матрица" in ties[frozenset((at["Матрицы и операции над ними"], at["Массивы и вложенные циклы"]))]
    assert frozenset((at["Законы Ньютона"], at["Разделение властей"])) not in ties
    assert {n["level"] for n in g["nodes"] if n["subject"] == "История России"} == {"strong", "ok", "gap"}  # показывают на истории
