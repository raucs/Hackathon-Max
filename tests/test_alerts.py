"""Сообщение администратора всем группам: кто отправляет, кто видит, что не выходит за свою комнату."""
from fastapi.testclient import TestClient

from app import alerts
from app.db import connect
from tests.test_api import c, demo, fresh_limits, head  # noqa: F401


def enter(c, person, room):
    return head(c.post("/api/login/demo", json={"room": room, "person": person}).json()["token"])


def people(c):
    first = demo(c)
    room = c.get("/api/me", headers=first).json()["room"]
    db = connect()
    db.execute("DELETE FROM alerts WHERE space=?", (room,))  # приветствие новой комнаты проверяем отдельно
    db.close()
    return first, enter(c, "s201", room), enter(c, "t1", room), enter(c, "a1", room)


def seen(c, who):
    return [a for a in c.get("/api/alerts", headers=who).json() if a["actual"] and not a["read"]]


def test_only_admin_sends_and_everyone_in_the_room_sees(c):
    first, other_group, teacher, admin = people(c)
    down = {"text": "Moodle не работает", "about": "moodle", "state": "down"}
    assert c.post("/api/alerts", json=down).status_code == 401
    for who in (first, teacher):
        assert c.post("/api/alerts", json=down, headers=who).status_code == 403
    assert c.post("/api/alerts", json=down, headers=admin).status_code == 200
    for who in (first, other_group, teacher):
        assert [a["text"] for a in seen(c, who)] == ["Moodle не работает"]
    stranger, _, _, his_admin = people(c)  # соседняя демо-комната
    assert seen(c, stranger) == []
    aid = seen(c, first)[0]["id"]
    assert c.post(f"/api/alerts/{aid}/read", json={}, headers=stranger).status_code == 404
    c.delete(f"/api/alerts/{aid}", headers=his_admin)
    assert c.delete(f"/api/alerts/{aid}", headers=first).status_code == 403
    assert len(seen(c, first)) == 1


def test_new_state_replaces_the_old_one(c):
    first, _, teacher, admin = people(c)
    say = lambda text, about="", state="info": c.post("/api/alerts", json={"text": text, "about": about, "state": state}, headers=admin).status_code  # noqa: E731
    assert say("Moodle не работает", "moodle", "down") == 200 and say("Завтра субботник") == 200
    assert say("Завтра субботник") == 409  # двойное нажатие
    assert say("   ") == 400 and say("x" * 301) == 422 and say("Так нельзя", state="other") == 422
    assert say("Moodle снова работает", "moodle", "up") == 200
    assert [a["text"] for a in seen(c, first)] == ["Moodle снова работает", "Завтра субботник"]
    for who in (first, teacher):
        assert c.post(f"/api/alerts/{seen(c, who)[0]['id']}/read", json={}, headers=who).status_code == 200
        assert [a["text"] for a in seen(c, who)] == ["Завтра субботник"]
    sent = c.get("/api/alerts", headers=admin).json()
    assert sent[0]["seen"] == 2 and c.get("/api/alerts", headers=first).json()[0]["seen"] == 0
    c.delete(f"/api/alerts/{sent[1]['id']}", headers=admin)
    assert seen(c, first) == []


def test_daily_limit(c, monkeypatch):
    *_, admin = people(c)
    monkeypatch.setattr(alerts, "PER_DAY", 2)
    assert [c.post("/api/alerts", json={"text": f"Новость {i}"}, headers=admin).status_code for i in range(3)] == [200, 200, 429]


def test_admin_has_all_three_groups(c):
    first, *_, admin = people(c)
    three = ["ИНБб-1301-02-00", "ИНБб-1302-02-00", "ИНБс-1301-01-00"]
    assert [x["grp"] for x in c.get("/api/chats", headers=admin).json() if not x["wide"]] == three
    assert c.get("/api/alerts/groups", headers=admin).json() == three
    assert c.get("/api/alerts/groups", headers=first).status_code == 403


def test_old_room_gets_missing_chats_on_start(c):
    *_, admin = people(c)
    chats = [x for x in c.get("/api/chats", headers=admin).json() if not x["wide"]]
    for x in chats[1:]:
        c.delete(f"/api/chats/{x['id']}", headers=admin)
    from app.main import app
    with TestClient(app) as again:
        after = [x for x in again.get("/api/chats", headers=admin).json() if not x["wide"]]
    assert len(after) == 3 and after[0]["id"] == chats[0]["id"]
