import hashlib
import hmac
import json
import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app import config, main, queue, schedule


@pytest.fixture(scope="module")
def c():
    with TestClient(main.app) as client:
        yield client


@pytest.fixture(autouse=True)
def fresh_limits():
    for x in (main.login_fails, main.account_fails, main.demo_logins):
        x.hits.clear()


SECOND = "Вариантов Глеб"  # в прошлый раз его не успели принять


def head(token):
    return {"Authorization": "Bearer " + token}


def demo(c, room="", role="student"):
    r = c.post("/api/login/demo", json={"room": room, "role": role})
    assert r.status_code == 200, r.text
    return head(r.json()["token"])


def init_data(uid=5, token="test-token", age=0):
    data = {"auth_date": str(int(time.time()) - age), "query_id": "q", "user": json.dumps({"id": uid, "first_name": "Макс"})}
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    sign = hmac.new(secret, "\n".join(f"{k}={data[k]}" for k in sorted(data)).encode(), hashlib.sha256).hexdigest()
    return "&".join(f"{k}={quote(v)}" for k, v in data.items()) + "&hash=" + sign


def test_closed_without_login(c):
    for path in ("me", "graph", "receptions", "schedule"):
        assert c.get("/api/" + path).status_code == 401


def test_account_login_and_limit(c):
    ok = c.post("/api/login/account", json={"login": "STUD000001@vyatsu.ru", "password": "local-test"})
    me = c.get("/api/me", headers=head(ok.json()["token"])).json()
    assert me["grp"] == "ИВТб-1301-06-00" and me["subgroup"] == 1 and not me["demo"]
    codes = [c.post("/api/login/account", json={"login": "stud000001", "password": "x"}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_max_login_binds_account(c):
    assert c.post("/api/login/max", json={"init_data": init_data(token="other")}).status_code == 401
    assert c.post("/api/login/max", json={"init_data": init_data(age=7200)}).status_code == 401
    c.post("/api/login/max", json={"init_data": init_data()})
    c.post("/api/login/account", json={"login": "stud000001", "password": "local-test", "init_data": init_data()})
    again = c.post("/api/login/max", json={"init_data": init_data()}).json()["token"]
    assert c.get("/api/me", headers=head(again)).json()["account"]


def test_demo_rooms_are_isolated(c):
    a, b = demo(c), demo(c)
    room = c.get("/api/me", headers=a).json()["room"]
    assert len(room) == 17 and c.get("/api/me", headers=demo(c, room)).json()["room"] == room
    mid = c.get("/api/graph", headers=a).json()["nodes"][0]["id"]
    m = c.get(f"/api/materials/{mid}", headers=a).json()
    code = m["link"].split("m_", 1)[1]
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
    commit = r["commitment"]
    assert r["secret"] is None and len(r["entries"]) == 4
    assert c.post(url + "/close", json={}, headers=student).status_code == 403
    assert c.post(url + "/draw/number", json={"number": "7"}, headers=teacher).status_code == 409
    c.post(url + "/close", json={}, headers=teacher)
    assert c.get(url, headers=teacher).json()["secret"] is None
    assert c.post(url + "/join", json={}, headers=demo(c, room)).status_code == 409
    r = c.post(url + "/draw/number", json={"number": "7"}, headers=teacher).json()
    assert c.post(url + "/draw/number", json={"number": "8"}, headers=teacher).status_code == 409
    assert queue.commitment(r["secret"]) == commit
    assert r["entries"][0]["name"] == SECOND and r["entries"][0]["state"] == "now"  # не приняли в прошлый раз
    again = queue.draw(r["entries"], r["secret"], r["number"])
    assert [e["drawn_pos"] for e in again] == [1, 2, 3, 4]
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
    for key, value in (("index", {"ИВТб-1301-06-00": [period]}), ("pdf:" + period["id"], {"v": [lesson]})):
        db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,1)", (key, json.dumps(value)))
    db.close()
    monkeypatch.setattr(config, "SCHEDULE_HOST", "http://127.0.0.1:9")
    schedule._failed.clear()
    r = c.get("/api/schedule?day=2026-12-26", headers=demo(c)).json()
    assert r["lessons"][0]["mine"] is False and r["subgroups"] == {"Физика": [2]}
    assert c.get("/api/groups?q=ивтб13").json() == ["ИВТб-1301-06-00"]


def test_page_and_policy(c):
    r = c.get("/")
    assert "ВятГУру" in r.text and "https://st.max.ru" in r.headers["content-security-policy"]
    d = c.get("/api/directory").json()
    assert len(d["faculties"]) > 15 and all(h["source"].startswith("https://") for h in d["help"])
    assert c.post("/api/me/teacher", json={"code": "bad", "name": "Иванова А.И."}, headers=demo(c)).status_code == 403


def test_delete_me(c):
    u = demo(c)
    c.delete("/api/me", headers=u)
    assert c.get("/api/me", headers=u).status_code == 401
