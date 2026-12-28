"""Темы курсовых: выбор до срока, своя тема, жребий, который можно пересчитать."""
import hashlib

import pytest

from app import coursework, demo as data, queue
from app.db import connect
from tests.test_api import c, demo, fresh_limits, head  # noqa: F401

A, B, C = data.COURSEWORK[1]


@pytest.fixture
def room(c):
    first = demo(c)
    space = c.get("/api/me", headers=first).json()["room"]
    who = lambda pid: head(c.post("/api/login/demo", json={"room": space, "person": pid}, headers=first).json()["token"])  # noqa: E731
    return who


def work(c, h):
    code = c.get("/api/coursework", headers=h).json()[0]["code"]
    return code, c.get("/api/coursework/" + code, headers=h).json()


def test_whole_way(c, room):
    t, s, other = room("t1"), room("s101"), room("s201")
    code, w = work(c, s)
    url = "/api/coursework/" + code
    ids = [x["id"] for x in w["topics"]]
    assert w["state"] == "open" and w["entries"] == [] and w["secret"] == "" and "Расписание тренировок" not in str(w)
    assert c.post(url + "/wishes", json={"topics": [ids[1], ids[4]]}, headers=s).status_code == 200
    assert c.post(url + "/wishes", json={"topics": ids[:4]}, headers=s).status_code == 422
    assert c.post(url + "/wishes", json={"topics": [ids[1]]}, headers=other).status_code == 200  # другая группа того же списка
    assert c.post(url + "/wishes", json={"topics": [ids[1]]}, headers=t).status_code == 403
    assert c.post(url + "/draw", json={"number": "7"}, headers=t).status_code == 409  # срок не вышел
    assert c.post(url + "/close", headers=s).status_code == 403
    assert c.post(url + "/close", headers=t).status_code == 200
    assert c.post(url + "/wishes", json={"topics": []}, headers=s).status_code == 409
    assert "Сначала ответьте" in c.post(url + "/draw", json={"number": "7"}, headers=t).text
    own = next(x for x in work(c, t)[1]["topics"] if x["state"] == "wait")
    assert c.post(f"{url}/topics/{own['id']}", json={"ok": True}, headers=s).status_code == 403
    assert c.post(f"{url}/topics/{own['id']}", json={"ok": True}, headers=t).status_code == 200
    assert c.post(url + "/draw", json={"number": "2612"}, headers=t).status_code == 200
    assert c.post(url + "/draw", json={"number": "1"}, headers=t).status_code == 409

    w = work(c, s)[1]
    assert hashlib.sha256(w["secret"].encode()).hexdigest() == w["commitment"]
    drawn = [e for e in w["entries"] if e["drawn_pos"]]
    assert [e["ticket"] for e in drawn] == [e["ticket"] for e in queue.draw(drawn, w["secret"], "2612")] and len(drawn) == 5
    assert drawn[0]["topic"] == ids[1]  # первому досталась его первая тема
    got = [e["topic"] for e in w["entries"] if e["topic"]]
    assert len(got) == len(set(got)) and own["id"] in got
    assert work(c, room("s104"))[1]["mine"] == own["id"]
    assert "распределены" in c.get("/api/notices", headers=other).text

    late = room("s108")  # не выбирал до срока, берёт свободную
    free = next(x["id"] for x in w["topics"] if not x["taken"])
    assert c.post(url + "/take", json={"topic": got[0]}, headers=late).status_code == 409
    assert c.post(url + "/take", json={"topic": free}, headers=late).status_code == 200
    assert c.post(url + "/take", json={"topic": free}, headers=late).status_code == 409


def test_publish(c, room):
    t, s = room("t2"), room("s301")
    x = {"subject": "Информатика", "groups": [C], "topics": ["  Шифр  Цезаря ", "шифр цезаря", "Кодирование звука", ""], "day": "2099-01-01"}
    assert c.post("/api/coursework", json=x, headers=t).status_code == 400  # срок дальше полугода
    x["day"] = str(coursework.date.fromtimestamp(coursework.now() + 5 * 86400))
    assert c.post("/api/coursework", json=x, headers=s).status_code == 403
    assert c.post("/api/coursework", json={**x, "groups": ["Чужая-1"]}, headers=t).status_code == 403
    code = c.post("/api/coursework", json=x, headers=t).json()["code"]
    assert c.post("/api/coursework", json=x, headers=t).status_code == 409
    url = "/api/coursework/" + code
    w = c.get(url, headers=s).json()
    assert [v["title"] for v in w["topics"]] == ["Шифр Цезаря", "Кодирование звука"]
    assert "Информатика. Отметьте" in c.get("/api/notices", headers=s).text
    assert c.get(url, headers=room("s101")).status_code == 404 and c.get(url, headers=room("t1")).status_code == 404
    assert c.post(url + "/topics", json={"topics": ["Шифр Цезаря"]}, headers=t).status_code == 400
    assert c.post(url + "/topics", json={"topics": ["Сжатие картинок"]}, headers=t).json() == {"added": 1}
    # своя тема: отказ, потом новая попытка
    assert c.post(url + "/propose", json={"title": "Моя тема"}, headers=s).status_code == 200
    assert c.post(url + "/propose", json={"title": "Ещё одна"}, headers=s).status_code == 409
    tid = next(v["id"] for v in c.get(url, headers=t).json()["topics"] if v["state"] == "wait")
    assert c.post(f"{url}/topics/{tid}", json={"ok": False}, headers=t).status_code == 200
    assert c.post(url + "/propose", json={"title": "Ещё одна"}, headers=s).status_code == 200
    # убранная тема уходит из чужого выбора
    c.post(url + "/wishes", json={"topics": [w["topics"][0]["id"], w["topics"][1]["id"]]}, headers=s)
    assert c.delete(f"{url}/topics/{w['topics'][0]['id']}", headers=t).status_code == 200
    assert c.get(url, headers=s).json()["wishes"] == [w["topics"][1]["id"]]
    assert c.delete(url, headers=s).status_code == 403 and c.delete(url, headers=t).status_code == 200


def test_real_student_needs_account(c):
    db = connect()
    u = {"role": "student", "space": "real", "grp": A, "account": "", "id": 1, "person": ""}
    db.close()
    with pytest.raises(coursework.HTTPException):
        coursework.student(u)


def test_allocate_gives_first_free():
    people = [{"user_id": 1, "wishes": [5, 6]}, {"user_id": 2, "wishes": [5, 6]}, {"user_id": 3, "wishes": [5, 6]}, {"user_id": 4, "wishes": [9]}]
    assert coursework.allocate(people, {9}) == {1: 5, 2: 6}
