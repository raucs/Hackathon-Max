"""Гости, которые видят сервис впервые: вопросы теста читаются по-русски, повтор ответа не меняет результат."""
import json
import random
import re

import pytest

from app import auth, config, demo, knowledge
from app.db import connect
from tests.test_api import c, demo as enter, fresh_limits  # noqa: F401


def every_question():
    items = [{"id": i, "subject": s, "title": t, "body": b} for i, (s, t, b) in enumerate(demo.NOTES)]
    for seed in range(5):
        for m in items:
            yield from knowledge.questions(m, [x for x in items if x is not m], random.Random(seed))


def test_name_with_dash_is_one_term():
    text = "Формула Ньютона — Лейбница — это равенство определённого интеграла разности значений первообразной."
    assert knowledge.definitions(text)[0][:2] == ("Формула Ньютона — Лейбница", "Равенство определённого интеграла разности значений первообразной")
    assert knowledge.definitions("Матрица — это прямоугольная таблица чисел.")[0][0] == "Матрица"


def test_missing_word_is_plain_russian():
    """Среди вариантов не бывает обломков вроде «don» из «don't» и названий со строчной буквы вроде «россия»."""
    gaps = [q for q in every_question() if q["q"].startswith("Какое слово")]
    assert len(gaps) > 100
    for q in gaps:
        assert all(re.fullmatch(r"[А-ЯЁа-яё-]+", x) for x in q["options"]), q
        assert "россия" != q["options"][q["right"]]


def test_every_demo_note_has_a_quiz(c):
    seen = {q["material_id"] for q in every_question()}
    assert seen == set(range(len(demo.NOTES)))


def test_repeated_answer_shows_what_was_counted(c):
    u = enter(c)
    quiz = c.post("/api/quiz", json={}, headers=u).json()
    db = connect()
    right = json.loads(db.execute("SELECT items FROM quizzes WHERE id=?", (quiz["id"],)).fetchone()["items"])[0]["right"]
    db.close()
    say = lambda choice: c.post(f"/api/quiz/{quiz['id']}/answer", json={"n": 0, "choice": choice}, headers=u).json()  # noqa: E731
    first, again = say((right + 1) % 4), say(right)
    assert (first["ok"], again["ok"], again["points"]) == (False, False, 0)
    assert again["right"] == right


@pytest.fixture()
def test_logins():
    auth.TEST_CSV.write_text("login,password,test\nstudent,p,s101\nadmin,p,a1\n", encoding="utf-8")
    yield
    auth.TEST_CSV.unlink(missing_ok=True)


def as_guest(c, role, device="", **more):
    r = c.post("/api/login/guest", json={"role": role, "device": device, **more})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_guest_enters_shared_room_without_password(c, test_logins):
    assert c.get("/api/config").json()["guest"]
    by_login = c.post("/api/login/account", json={"login": "student", "password": "p", "device": "a"}).json()["token"]
    room = c.get("/api/me", headers={"Authorization": "Bearer " + by_login}).json()["room"]
    people = {role: c.get("/api/me", headers=as_guest(c, role, role)).json() for role in ("student", "elder", "teacher")}
    assert all(p["demo"] and p["shared"] and p["room"] == room for p in people.values())
    assert people["elder"]["elder"] and people["teacher"]["role"] == "teacher"
    assert people["student"]["role"] == "student" and not people["student"]["elder"]
    assert people["student"]["person"] != demo.STUDENT  # его уже занял вошедший по логину


def test_guest_never_gets_admin_rights(c, test_logins):
    for role in ("student", "elder", "teacher"):
        h = as_guest(c, role, "g" + role)
        me = c.get("/api/me", headers=h).json()
        assert not me["reset"] and not me["admin"]
        assert c.post("/api/demo/reset", headers=h).status_code == 403
        assert c.post("/api/login/demo", json={"room": me["room"], "person": "a1", "device": "g" + role}, headers=h).status_code == 403
        assert c.post("/api/login/test", headers=h).status_code == 403
    assert c.post("/api/login/guest", json={"role": "admin"}).status_code == 422


def test_guest_login_can_be_off(c, test_logins, monkeypatch):
    monkeypatch.setattr(config, "GUEST_LOGIN", False)
    assert not c.get("/api/config").json()["guest"]
    assert c.post("/api/login/guest", json={}).status_code == 403


def test_no_guests_without_test_logins(c):
    auth.TEST_CSV.unlink(missing_ok=True)
    assert not c.get("/api/config").json()["guest"]
    assert c.post("/api/login/guest", json={}).status_code == 403


def test_forged_max_signature_is_refused(c, test_logins):
    assert c.post("/api/login/guest", json={"init_data": "user=%7B%22id%22%3A1%7D&hash=00"}).status_code == 401


def test_twenty_guests_are_different_students(c, test_logins):
    """Общий студент на двоих портит обоим показ: тест одного перекрашивает граф другого."""
    seen = [c.get("/api/me", headers=as_guest(c, "student", f"phone{i}")).json()["person"] for i in range(20)]
    assert len(set(seen)) == 20
