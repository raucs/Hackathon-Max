"""Честное деление лабораторных и права старосты."""
from collections import Counter

import pytest

from app import schedule, split
from tests.test_api import c, head  # noqa: F401

GRP = "ИВТб-1301-06-00"


def enter(c, person):  # noqa: F811
    return head(c.post("/api/login/demo", json={"person": person, "code": "demo-1"}).json()["token"])


def lab(day, start, subject, sub, kind="Лабораторная работа", room="1-101"):
    return {"date": day, "start": start, "end": start[:3] + "59", "subject": subject, "kind": kind, "teacher": "Иванова А.И.", "room": room, "sub": sub}


def both(day, subject, starts=("08:20", "10:00"), **more):
    return [lab(day, s, subject, n, **more) for s in starts for n in (1, 2)]


def turns(lessons, known=None, load=None):
    return split.distribute(split.find_units(lessons), known or {}, Counter(load or {}))


DAYS = ["2026-09-04", "2026-09-17", "2026-10-01"]


def test_alternates_and_compensates():
    out = turns([x for d in DAYS for x in both(d, "Физика")] + [x for d in DAYS for x in both(d, "Химия", ("14:00", "15:45"))])
    assert [out["Физика", d, "08:20"] for d in DAYS] == [1, 2, 1]
    assert [out["Химия", d, "14:00"] for d in DAYS] == [2, 1, 2]  # лишнее занятие по второму предмету у другой подгруппы
    assert turns(both(DAYS[0], "Физика"), load={1: 4}) == {("Физика", DAYS[0], "08:20"): 2}


def test_official_split_is_kept():
    apart = [lab(DAYS[0], "08:20", "Физика", 1), lab(DAYS[1], "08:20", "Физика", 2)]
    other_rooms = [lab(DAYS[0], "08:20", "Химия", 1), lab(DAYS[0], "08:20", "Химия", 2, room="1-102")]
    assert split.find_units(apart + other_rooms) == []


def test_saved_turns_do_not_jump():
    first = turns([x for d in DAYS for x in both(d, "Физика")])
    more = turns([x for d in ["2026-08-31", *DAYS] for x in both(d, "Физика")], known=first)
    assert {k: more[k] for k in first} == first and more["Физика", "2026-08-31", "08:20"] == 2


@pytest.fixture
def plan(monkeypatch):
    days = [f"2099-01-{n:02}" for n in (5, 19)]
    lessons = [x for d in days for x in both(d, "Физика")] + both(days[0], "Методы", ("12:00",), kind="Практическое занятие")
    period = {"id": "p", "from": days[0], "to": days[1]}
    monkeypatch.setattr(schedule, "index", lambda: {g: [period] for g in (GRP, "ИВТб-1302-06-00")})
    monkeypatch.setattr(schedule, "for_group", lambda g, d=None: {"group": g, "from": days[0], "to": days[1], "lessons": [dict(x) for x in lessons],
                                                                  "updated_at": 0, "source": "", "prev": None, "next": None})
    return days


def physics(c, who):  # noqa: F811
    return [(x["date"], x["sub"]) for x in c.get("/api/schedule", headers=who).json()["lessons"] if x["subject"] == "Физика"]


def test_elder(c, plan):  # noqa: F811
    a, b = plan
    room = enter(c, "s102")
    assert physics(c, room) == [(a, 1), (a, 1), (b, 2), (b, 2)]
    d = c.get("/api/split", headers=room).json()
    assert d["can"] and d["load"] == {"1": 2, "2": 2} and [s["mode"] for s in d["subjects"]] == ["alternate", "together"]
    fix = {"subject": "Физика", "day": a, "start": "08:20", "sub": 2}
    assert c.post("/api/split/unit", headers=room, json=fix).status_code == 200
    assert physics(c, room) == [(a, 2), (a, 2), (b, 2), (b, 2)]
    unit = c.get("/api/split", headers=room).json()["subjects"][0]["units"][0]
    assert unit["fixed"] and unit["by"] == "Тестова Мария" and unit["at"]
    assert c.post("/api/split/subject", headers=room, json={"subject": "Физика", "mode": "swap"}).status_code == 200
    assert physics(c, room) == [(a, 2), (a, 2), (b, 1), (b, 1)]
    c.post("/api/split/subject", headers=room, json={"subject": "Физика", "mode": "auto"})
    assert physics(c, room) == [(a, 1), (a, 1), (b, 2), (b, 2)]
    assert c.post("/api/split/unit", headers=room, json={**fix, "sub": 3}).status_code == 400
    assert c.post("/api/split/unit", headers=room, json={**fix, "day": "2099-03-01"}).status_code == 404


def test_only_own_elder(c, plan):  # noqa: F811
    fix = {"subject": "Физика", "day": plan[0], "start": "08:20", "sub": 2}
    for pid in ("s101", "t1"):
        who = enter(c, pid)
        assert not c.get("/api/split", headers=who).json()["can"]
        assert c.post("/api/split/unit", headers=who, json=fix).status_code == 403
        assert c.post("/api/split/subject", headers=who, json={"subject": "Физика", "mode": "swap"}).status_code == 403
    assert c.post("/api/elders", headers=enter(c, "s102"), json={"login": "stud000001"}).status_code == 403
