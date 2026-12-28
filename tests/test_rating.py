import json
import time

from app import main, rating
from app.db import connect, tx
from tests.test_api import by_max, account, c, demo, fresh_limits  # noqa: F401

DAY = 86400


def q(n, material=1):
    return {"material_id": material, "q": f"Вопрос {n}?", "options": ["да", "нет"], "right": 0}


def user(db, **more):
    row = {"space": "real", "name": "Тест", "role": "student", "created_at": 1, **more}
    return db.execute(f"INSERT INTO users({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid


def give(db, uid, *args):
    with tx(db):
        return rating.record(db, uid, *args)


def test_later_attempts_give_less(c):
    db, at = connect(), int(time.time())
    uid = user(db)
    assert give(db, uid, q(1), True, at) == 4
    assert give(db, uid, q(1), True, at) == 0  # уже засчитан
    assert [give(db, uid, q(2), ok, at) for ok in (False, True, True)] == [0, 2, 0]
    assert [give(db, uid, q(3), ok, at) for ok in (False, False, True)] == [0, 0, 1]
    assert [give(db, uid, q(4), ok, at) for ok in (False, False, False, True)] == [0, 0, 0, 0]
    assert rating.worth(db, uid, q(4), at)["why"] == "spent" and rating.worth(db, uid, q(1), at)["why"] == "done"
    assert db.execute("SELECT SUM(points) s FROM rating_facts WHERE user_id=?", (uid,)).fetchone()["s"] == 7  # неверные ответы ничего не отняли


def test_same_fact_in_other_words(c):
    db, at = connect(), int(time.time())
    uid = user(db)
    quote = "Матрица — это прямоугольная таблица чисел."
    assert give(db, uid, {**q("Что такое матрица"), "quote": quote}, True, at) == 4
    assert give(db, uid, {**q("О чём речь"), "quote": quote}, True, at) == 0
    assert give(db, uid, {**q("Что такое матрица", material=2), "quote": quote.upper()}, True, at) == 0  # конспект загружен заново


def test_topic_and_day_limits(c):
    db, at = connect(), int(time.time())
    uid = user(db)
    assert sum(give(db, uid, q(n), True, at) for n in range(15)) == rating.PER_TOPIC
    assert rating.worth(db, uid, q("ещё"), at)["why"] == "topic"
    assert sum(give(db, uid, q(f"{m}-{n}", m), True, at) for m in range(2, 8) for n in range(9)) == rating.PER_DAY - rating.PER_TOPIC
    assert rating.worth(db, uid, q("ещё", 9), at)["why"] == "day"
    assert give(db, uid, q("завтра", 9), True, at + DAY) == 4


def test_season():
    at = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d"))  # noqa: E731
    assert [rating.season(at(d))[1] for d in ("2026-12-26", "2027-01-15", "2027-03-01", "2027-09-02")] == \
        ["осень 2026", "осень 2026", "весна 2027", "осень 2027"]
    assert rating.stream("ИВТб-1301-06-00") == rating.stream("ИВТб-1303-06-00") == "ИВТб, 1 курс"
    assert len({rating.stream(g) for g in ("ИВТб-1301-06-00", "ИВТб-2301-06-00", "ИНБб-1301-02-00")}) == 3


def test_demo_quiz_moves_place(c):
    u = demo(c)
    before = c.get("/api/rating", headers=u).json()
    assert before["total"] == 24 and before["me"]["name"] and before["ahead"] > 0
    quiz = c.post("/api/quiz", json={}, headers=u).json()
    assert [w["points"] for w in quiz["worth"]] == [4] * len(quiz["items"])
    db = connect()
    items = json.loads(db.execute("SELECT items FROM quizzes WHERE id=?", (quiz["id"],)).fetchone()["items"])
    got = [c.post(f"/api/quiz/{quiz['id']}/answer", json={"n": n, "choice": x["right"]}, headers=u).json()["points"] for n, x in enumerate(items)]
    assert got == [4] * len(items)
    assert c.post(f"/api/quiz/{quiz['id']}/answer", json={"n": 0, "choice": items[0]["right"]}, headers=u).json()["points"] == 0
    after = c.get("/api/rating", headers=u).json()
    assert after["me"]["points"] == before["me"]["points"] + 4 * len(items) and after["me"]["place"] < before["me"]["place"]
    wide = c.get("/api/rating?scope=stream", headers=u).json()
    assert wide["total"] == 32 and wide["stream"] == "ИНБб, 1 курс" and len(wide["rows"]) <= rating.TOP + 1
    assert c.get("/api/rating", headers=demo(c, role="teacher")).status_code == 403


def test_real_people_are_private(c, monkeypatch):
    stranger = by_max(c, 901)
    assert c.patch("/api/me", json={"subgroup": 1}, headers=stranger).status_code == 200
    db = connect()
    db.execute("UPDATE users SET grp='ИВТб-1301-06-00' WHERE max_id='901'")
    closed = c.get("/api/rating", headers=stranger).json()
    assert closed["locked"] and not closed["rows"]
    known = [{"login": "stud000001", "password": "local-test", "group": "ИВТб-1301-06-00", "name": "Тест Тестов"},
             {"login": "mate", "password": "x", "group": "ИВТб-1301-06-00", "name": "Сосед"}]
    monkeypatch.setattr(rating.auth, "accounts", lambda: known)
    me = {"Authorization": "Bearer " + account(c, 902).json()["token"]}
    mate = user(db, account="mate", name="Сосед", grp="ИВТб-1301-06-00")
    fake = user(db, name="Самозванец", grp="ИВТб-1301-06-00")
    for uid in (mate, fake):
        give(db, uid, q("общий"), True, int(time.time()))
    seen = c.get("/api/rating", headers=me).json()
    assert [r["name"] for r in seen["rows"]] == [""] and seen["me"] is None and seen["ahead"] == 4
    db.execute("INSERT INTO rating_names VALUES(?)", (mate,))
    assert c.get("/api/rating", headers=me).json()["rows"][0]["name"] == "Сосед"


def test_old_answers_are_counted_once(c):
    db = connect()
    uid = user(db)
    mid = main.add_material(db, uid, "П", "Т", "note", "текст")
    quiz = db.execute("INSERT INTO quizzes(user_id,items,created_at) VALUES(?,?,?)", (uid, json.dumps([q("старый", mid)]), 1)).lastrowid
    db.execute("INSERT INTO answers VALUES(?,?,?,?,?,?)", (quiz, 0, uid, mid, 1, int(time.time())))
    db.execute("DROP TABLE rating_facts")  # как в базе, созданной до этих правил
    rating.init()
    rating.init()
    assert db.execute("SELECT SUM(points) s FROM rating_facts WHERE user_id=?", (uid,)).fetchone()["s"] == 4
