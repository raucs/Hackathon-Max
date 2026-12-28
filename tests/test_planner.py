"""Темы сами встают на пары, а файл лекции приходит студентам в начале пары."""
import json
import time
from datetime import timedelta

import pytest

from app import config, main, planner, schedule, split, topics
from app.db import connect
from app.moodle import course_work
from tests.test_api import c, demo, fresh_limits, head  # noqa: F401
from tests.test_topics import lesson, nodes, pair, put

GRP = "ИНБб-1301-02-00"
day = lambda n: (schedule.today() + timedelta(days=n)).isoformat()  # noqa: E731


@pytest.fixture
def term(monkeypatch):
    def use(*lessons):
        monkeypatch.setattr(schedule, "for_group", lambda *a: {"lessons": [dict(x) for x in lessons], "updated_at": 0, "source": "", "from": day(-30), "to": day(30)})
        monkeypatch.setattr(split, "semester", lambda g: ([dict(x) for x in lessons], True))
        monkeypatch.setattr(planner, "ready", lambda *a: True)
        planner._done.clear()
    return use


def at(n, kind="Лекция", start="00:00", end="23:59", **more):
    return {**lesson(start, end, day=day(n), **more), "kind": kind}


@pytest.mark.parametrize("items, fixed, want", [
    ("абв", ["", "", ""], "абв"), ("абвг", ["", ""], "аб"), ("аб", ["", "", "", ""], "аабб"),
    ("абвг", ["", "в", ""], "а г"), ("абв", ["", "своя", "", ""], "а бв"), ("", ["", ""], "  "), ("абв", ["в", "", ""], "   ")])
def test_spread(items, fixed, want):
    assert [x or " " for x in planner.spread(list(items), fixed)] == list(want)


def shown(c, who):
    return {(x["date"], x["kind"][:3], x["sub"]): (x["topic"] or {}).get("title") for x in c.get("/api/schedule", headers=who).json()["lessons"]}


def test_past_lesson_gets_topic_by_itself(c, term):
    lab = {"kind": "Лабораторная работа", "subject": "Информатика"}
    term(at(-7), at(0), at(7), at(0, "Практическое занятие", start="08:20"), at(0, sub=1, start="10:00", end="11:30", **lab), at(0, sub=1, start="11:45", end="13:15", **lab), at(7, sub=1, start="10:00", end="11:30", **lab))
    student, teacher = pair(c)
    got = shown(c, student)
    assert (got[day(-7), "Лек", 0], got[day(0), "Лек", 0], got[day(7), "Лек", 0]) == ("Матрицы и операции над ними", "Системы линейных уравнений", "Предел функции")
    assert got[day(0), "Пра", 0] == "Действия с матрицами"
    assert got[day(0), "Лаб", 1] == "Лабораторная 1. Системы счисления" and got[day(7), "Лаб", 1] == "Лабораторная 2. Массивы и функции"
    g = nodes(c, student)
    assert g["Системы линейных уравнений"]["live"] and "Действия с матрицами" not in g and "Лабораторная 1. Системы счисления" not in g
    # преподаватель поставил свою тему: прошлое не меняется, дальше идём от неё
    assert put(c, teacher, at(0), "Производная функции").status_code == 200
    got = shown(c, student)
    assert got[day(0), "Лек", 0] == "Производная функции" and got[day(7), "Лек", 0] == "Исследование функции с помощью производной"
    assert got[day(-7), "Лек", 0] == "Матрицы и операции над ними"
    # убранная тема сама не возвращается
    assert put(c, teacher, at(7), "").status_code == 200
    assert shown(c, student)[day(7), "Лек", 0] is None


def test_real_group_takes_topics_from_moodle_cache(c, term, monkeypatch):
    monkeypatch.setattr(config, "MOODLE_GROUP", GRP)
    term(at(0), at(1))
    db = connect()
    try:
        planner.ensure(db, "real", GRP, force=True)
        assert not topics.titles(db, "real", GRP)
        db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,0)", ("course:" + GRP, json.dumps({"Математика": {"lecture": ["Ряды", "Интегралы"]}})))
        planner.ensure(db, "real", GRP, force=True)
        assert [t["title"] for t in topics.titles(db, "real", GRP).values()] == ["Ряды", "Интегралы"]
        term(at(0))  # завтрашнюю пару отменили
        planner.ensure(db, "real", GRP, force=True)
        assert [t["title"] for t in topics.titles(db, "real", GRP).values()] == ["Ряды"]
    finally:
        db.execute("DELETE FROM topics WHERE space='real'")
        db.execute("DELETE FROM cache WHERE key LIKE 'course:%'")
        db.close()


def test_lecture_file_comes_when_lesson_starts(c, term):
    x = at(1)
    term(x)
    student, teacher = pair(c)
    send = lambda name, text: c.post("/api/topics/file", headers=teacher, data={"day": x["date"], "start": x["start"], "subject": x["subject"]},  # noqa: E731
                                     files={"file": (name, text.encode())})
    assert send("старая.md", "Старый текст лекции про матрицы и их свойства, достаточно длинный.").json() == {"file": True}
    assert send("Лекция 1.md", "Матрица — это прямоугольная таблица чисел. Её умножают по правилу.").status_code == 200
    mine = lambda: [n for n in c.get("/api/notices", headers=student).json() if "Лекция к паре" in n["text"]]  # noqa: E731
    assert not mine()
    own = [n for n in c.get("/api/notices", headers=teacher).json() if "Лекция к паре" in n["text"]]
    assert len(own) == 1 and own[0]["created_at"] > time.time()
    assert c.get(own[0]["files"][0]["url"]).status_code == 200  # сам преподаватель файл откроет
    db = connect()
    db.execute("UPDATE notices SET created_at=? WHERE text LIKE 'Лекция к паре%'", (int(time.time()) - 1,))  # пара началась
    db.close()
    got = mine()
    assert len(got) == 1 and got[0]["files"][0]["name"] == "Лекция 1.md" and not got[0]["read"]
    assert "Матрица" in c.get(got[0]["files"][0]["url"]).text
    assert put(c, teacher, x, "Матрицы поворота", at_once=True).status_code == 200
    assert "Матрицы поворота" in mine()[0]["text"]
    assert put(c, teacher, x, "").status_code == 200 and not mine()


def test_course_work():
    sec = lambda name, *work: {"name": name, "section": 1, "modules": [{"modname": "assign", "name": w} for w in work]}  # noqa: E731
    got = course_work([sec("Л1.1 Матрицы"), sec("П1.2 Решение систем"), sec("ЛР3 Сортировка"), sec("Лабораторные работы", "Лабораторная 1. Системы счисления", "Отчёт"), sec("Общее", "Практическая работа 2")])
    assert got == {"practice": ["Решение систем", "Практическая работа 2"], "lab": ["Сортировка", "Лабораторная 1. Системы счисления", "Отчёт"]}


def test_new_room_shows_topics_at_once(c, term, monkeypatch):
    """Телефон просит расписание и граф одновременно, а жюри сбрасывает комнату: пары без тем показывать нельзя."""
    from concurrent.futures import ThreadPoolExecutor
    term(at(0), at(7))
    slow = split.semester
    monkeypatch.setattr(split, "semester", lambda g: (time.sleep(.3), slow(g))[1])
    student = demo(c)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(c.get, "/api/graph", headers=student)
        time.sleep(.1)
        assert shown(c, student)[day(0), "Лек", 0]
        first.result()
    db = connect()
    space = db.execute("SELECT space FROM users ORDER BY id DESC LIMIT 1").fetchone()["space"]
    main.clear_room(db, space)
    db.close()
    assert not any(k[0] == space for k in planner._done)
