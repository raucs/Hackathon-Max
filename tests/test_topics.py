import time
from datetime import timedelta

import pytest

from app import config, main, moodle, schedule, topics
from app.db import connect
from tests.test_api import c, demo, fresh_limits  # noqa: F401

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
    assert put(c, student, current, "Предел функции").status_code == 403
    assert put(c, teacher, lesson(subject="Нет такой"), "Предел").status_code == 404
    assert put(c, teacher, current, "Матрицы поворота").status_code == 200
    assert put(c, teacher, later, "Предел функции").status_code == 200
    g = nodes(c, student)
    assert g["Матрицы поворота"]["live"] and g["Матрицы поворота"]["empty"] and "Предел функции" not in g
    assert put(c, teacher, later, "Предел функции", at_once=True).status_code == 200
    g = c.get("/api/graph", headers=student).json()
    ids = {n["title"]: n["id"] for n in g["nodes"]}
    kinds = {(e["a"], e["b"]): e["kind"] for e in g["links"]}
    assert kinds[tuple(sorted((ids["Матрицы поворота"], ids["Предел функции"])))] == "course"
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
