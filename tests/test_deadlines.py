"""Сроки сдачи."""
from app import schedule
from app.demo import COURSEWORK, DEADLINES
from tests.test_api import c, demo, fresh_limits, head  # noqa: F401

A, B, C = COURSEWORK[1]


def test_deadlines(c):
    first = demo(c)
    room = c.get("/api/me", headers=first).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": room, "person": pid}, headers=first).json()["token"])  # noqa: E731
    s, other, t, t2 = who("s101"), who("s301"), who("t1"), who("t2")
    get = lambda h: c.get("/api/deadlines", headers=h).json()  # noqa: E731
    assert len(get(s)) == len(DEADLINES) and get(t2) == [] and get(s)[0]["until_at"] < get(s)[1]["until_at"]
    x = {"subject": "Информатика", "title": "Реферат", "groups": [C], "day": str(schedule.today().replace(year=schedule.today().year + 2))}
    assert c.post("/api/deadlines", json=x, headers=t2).status_code == 400
    x["day"] = str(schedule.today())
    assert c.post("/api/deadlines", json=x, headers=s).status_code == 403
    assert c.post("/api/deadlines", json={**x, "groups": ["Чужая"]}, headers=t2).status_code == 403
    assert c.post("/api/deadlines", json=x, headers=t2).status_code == 200 and c.post("/api/deadlines", json=x, headers=t2).status_code == 409
    mine = next(d for d in get(other) if d["title"] == "Реферат")
    assert "Реферат" not in str(get(s)) and c.post(f"/api/deadlines/{mine['id']}", json={"done": True}, headers=s).status_code == 404
    assert c.post(f"/api/deadlines/{mine['id']}", json={"done": True}, headers=other).status_code == 200
    assert next(d for d in get(other) if d["title"] == "Реферат")["done"] and get(t2)[0]["count"] == 1
    assert c.delete(f"/api/deadlines/{mine['id']}", headers=t).status_code == 404
    assert c.delete(f"/api/deadlines/{mine['id']}", headers=t2).status_code == 200 and get(t2) == []
