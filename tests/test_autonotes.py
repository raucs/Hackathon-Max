"""Конспекты по всем темам семестра: Moodle и нейросеть имитируются."""
import secrets

import pytest

from app import autonotes, config, llm, main, moodle
from app.db import connect
from tests.test_ai import api, c, student  # noqa: F401
from tests.test_api import demo, head

TEXT = "Стек это структура данных. Стек работает по принципу LIFO. Стек хранит адреса возврата функций."
NOTE = "## Стек\nСтек — это структура данных, работает по принципу LIFO.\n\nСтек придумал Тьюринг в 1946 году."


@pytest.fixture
def world(c, api, monkeypatch):  # noqa: F811
    """Владелец с тремя темами осени: с лекцией, без файла и уже написанной, и одной темой другого семестра."""
    monkeypatch.setattr(moodle, "enabled", lambda: True)
    monkeypatch.setattr(config, "MOODLE_TERM", "осень 2022")
    monkeypatch.setattr(config, "MOODLE_GROUP", "Г-" + secrets.token_hex(3))
    monkeypatch.setattr(config, "VYATSU_LOGIN", "Own" + secrets.token_hex(3))
    monkeypatch.setitem(moodle._history, "state", "ok")
    monkeypatch.setattr(autonotes, "_fails", 0)
    monkeypatch.setattr(autonotes.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "crowded", lambda: False)

    def lecture(course, item, title=""):
        if item == "s1":
            return TEXT
        raise moodle.NoLecture("нет файлов")
    monkeypatch.setattr(moodle, "lecture", lecture)
    db = connect()
    db.execute("DELETE FROM cache WHERE key='autonotes'")
    db.execute("DELETE FROM ai_use")
    uid = db.execute("INSERT INTO users(account,name,grp,created_at) VALUES(?,'Имя Фамильев',?,1)", (config.VYATSU_LOGIN.lower(), config.MOODLE_GROUP)).lastrowid
    for i, (title, term) in enumerate([("Стек", "осень 2022"), ("Куча", "осень 2022"), ("Свой", "осень 2022"), ("Чужая", "осень 2026")], 1):
        db.execute("INSERT INTO moodle_topics(grp,course_id,item,subject,title,term,ord,wide) VALUES(?,1,?,'Программирование',?,?,?,1)", (config.MOODLE_GROUP, f"s{i}", title, term, i))
    main.topics.deliver_history(db, db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    db.execute("UPDATE materials SET body='Это я написал сам, не трогать' WHERE owner_id=? AND title='Свой'", (uid,))
    api.answer = NOTE
    yield db, uid
    db.close()


def body(db, uid, title):
    return db.execute("SELECT * FROM materials WHERE owner_id=? AND title=?", (uid, title)).fetchone()


def test_draft_is_marked_everywhere(world):
    db, uid = world
    m = body(db, uid, "Куча")
    db.execute("UPDATE materials SET body=? WHERE id=?", ("Куча это дерево", m["id"]))
    autonotes.remember(db, m["id"], "title", "Куча это дерево")
    from urllib.parse import urlsplit
    from fastapi.testclient import TestClient
    r = TestClient(main.app).get(urlsplit(main.files.note_url(db, m["id"], uid)).path)
    assert r.status_code == 200 and "Черновик нейросети" in r.text


def test_nothing_happens_until_command(world, api):  # noqa: F811
    autonotes.step()
    assert api.sent == []


def test_term_is_done_people_are_kept(world, api):  # noqa: F811
    db, uid = world
    autonotes.save(db, on=True)
    assert autonotes.report(db)["left"] == 2
    autonotes.step()
    assert autonotes.report(db)["left"] == 1  # каждая тема сохраняется сразу, дальше продолжаем со следующей
    autonotes.step(), autonotes.step()
    m = body(db, uid, "Стек")
    assert "LIFO" in m["body"] and "1946" not in m["body"] and TEXT in m["versions"] and autonotes.mark(db, m) == "lecture"
    assert autonotes.mark(db, body(db, uid, "Куча")) == "title"
    assert body(db, uid, "Свой")["body"] == "Это я написал сам, не трогать" and body(db, uid, "Чужая")["body"] == ""
    r = autonotes.report(db)
    assert (r["on"], r["total"], r["lecture"], r["title"], r["people"], r["left"], r["used"]) == (False, 3, 1, 1, 1, 0, 2)
    assert len(api.sent) == 2
    db.execute("UPDATE materials SET body=body||' Дописал' WHERE owner_id=?", (uid,))
    assert autonotes.mark(db, body(db, uid, "Куча")) == "edited" and autonotes.mark(db, body(db, uid, "Стек")) == ""


def test_only_lectures_and_unknown_titles(world, api):  # noqa: F811
    db, uid = world
    autonotes.save(db, on=True, titles=False)
    for _ in range(3):
        autonotes.step()
    assert body(db, uid, "Куча")["body"] == "" and len(autonotes.report(db)["failed"]) == 1
    db.execute("DELETE FROM auto_notes WHERE kind=''")
    api.answer = "НЕПОНЯТНО."
    autonotes.save(db, on=True, titles=True)
    autonotes.step()
    assert body(db, uid, "Куча")["body"] == "" and "непонятно" in autonotes.report(db)["failed"][0]


def test_failures_do_not_loop_forever(world, api, monkeypatch):  # noqa: F811
    db, uid = world

    def down(*a):
        raise moodle.NoLecture("Moodle не отвечает", True)
    monkeypatch.setattr(moodle, "lecture", down)
    autonotes.save(db, on=True)
    waits = [autonotes.step() for _ in range(6)]
    assert waits[0] == 30 and waits[-1] == autonotes.PAUSE and api.sent == []  # сбой Moodle не повод выдумывать по названию
    autonotes.step()
    assert not autonotes.state(db)["on"] and len(autonotes.report(db)["failed"]) == 2


def test_text_written_meanwhile_stays(world, monkeypatch):
    db, uid = world

    def slow(*a):
        db.execute("UPDATE materials SET body='Успел написать сам' WHERE owner_id=? AND title='Стек'", (uid,))
        return TEXT
    monkeypatch.setattr(moodle, "lecture", slow)
    autonotes.save(db, on=True)
    autonotes.step()
    assert body(db, uid, "Стек")["body"] == "Успел написать сам" and autonotes.mark(db, body(db, uid, "Стек")) == ""


def test_needs_term_and_has_own_limit(world, api, monkeypatch):  # noqa: F811
    db, uid = world
    autonotes.save(db, on=True)
    monkeypatch.setattr(config, "LLM_NOTES_DAILY", 0)
    autonotes.step()
    assert "запас" in autonotes.state(db)["text"]
    monkeypatch.setattr(config, "MOODLE_TERM", "")
    autonotes.step()
    assert "MOODLE_TERM" in autonotes.state(db)["text"] and api.sent == []


LONG = "Стек — это структура данных, работает по принципу LIFO. " * 40 + "\nЛекцию читал Орлов П.П.\nПочта: orlov@example.org"


def test_lectures_reach_demo(world, c):  # noqa: F811
    db, uid = world
    guest = demo(c)
    titles = lambda who: {n["title"]: n for n in c.get("/api/graph", headers=who).json()["nodes"]}  # noqa: E731
    before = titles(guest)
    assert not any(n["empty"] for n in before.values())
    for title, kind in (("Стек", "lecture"), ("Куча", "title")):
        db.execute("UPDATE materials SET body=?, versions='[\"полный текст\"]' WHERE owner_id=? AND title=?", (LONG, uid, title))
        autonotes.remember(db, body(db, uid, title)["id"], kind, LONG)
    autonotes.save(db, demo=False)
    assert autonotes.share_all(db) == 0 and titles(guest).keys() == before.keys()  # отвязали
    autonotes.save(db, demo=True)
    try:
        assert autonotes.share_all(db) > 0 and autonotes.share_all(db) == 0
        after = titles(guest)
        assert after.keys() - before.keys() == {"Стек"}  # черновик и написанное человеком остались дома
        m = c.get(f"/api/materials/{after['Стек']['id']}", headers=guest).json()
        assert m["auto"] == "demo" and "LIFO" in m["body"] and "Орлов" not in m["body"] and "@" not in m["body"]
        assert "полный текст" not in str(m)
        # вошедший позже получает их сразу, а место под свои материалы они не занимают
        room = c.get("/api/me", headers=guest).json()["room"]
        late = head(c.post("/api/login/demo", json={"room": room, "person": "s103"}).json()["token"])
        assert "Стек" in titles(late)
        who = db.execute("SELECT id FROM users WHERE space=? AND person='s103'", (room,)).fetchone()["id"]
        assert main.topics.own_count(db, who) == len(before)
    finally:
        assert autonotes.unshare(db) > 0
    assert titles(guest).keys() == before.keys() and body(db, uid, "Стек")["body"] == LONG


def test_ready_lecture_appears_in_demo_by_itself(world, api, monkeypatch, c):  # noqa: F811
    db, _ = world
    guest = demo(c)
    monkeypatch.setattr(moodle, "lecture", lambda *a: LONG)
    api.answer = LONG
    autonotes.save(db, on=True, titles=False)
    autonotes.step()
    asked = len(api.sent)
    nodes = {n["title"]: n for n in c.get("/api/graph", headers=guest).json()["nodes"]}
    assert "Стек" in nodes and len(api.sent) == asked  # гость Moodle и нейросеть не трогает
    assert c.post(f"/api/lectures/{nodes['Стек']['id']}", headers=guest).status_code in (403, 409)
    assert not c.get(f"/api/materials/{nodes['Стек']['id']}", headers=guest).json().get("versions")


def test_moodle_lectures_replace_samples(world, c):  # noqa: F811
    """У предмета с лекциями Moodle заготовок нет, пары идут по лекциям. Предмет показа остаётся на месте."""
    from app import demo as sample
    db, uid = world
    for i, (subject, title) in enumerate([(s, f"Лекция {n} о XII в") for s in ("История России", "Информатика", "Математика") for n in range(1, 4)] + [("Физика", "Одна лекция")], 10):
        db.execute("INSERT INTO moodle_topics(grp,course_id,item,subject,title,term,ord,wide) VALUES(?,1,?,?,?,'осень 2022',?,1)", (config.MOODLE_GROUP, f"s{i}", subject, title, i))
    main.topics.deliver_history(db, db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    for m in db.execute("SELECT id FROM materials WHERE owner_id=? AND (title LIKE '%лекция%' OR title LIKE '%Лекция%')", (uid,)).fetchall():
        db.execute("UPDATE materials SET body=? WHERE id=?", (LONG, m["id"]))
        autonotes.remember(db, m["id"], "lecture", LONG)
    order = [t["subject"] for t in autonotes.pending(db, db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())]
    assert order == ["Программирование"] * 2
    guest = demo(c)
    g = c.get("/api/graph", headers=guest).json()
    has = lambda s: {n["title"] for n in g["nodes"] if n["subject"] == s}  # noqa: E731
    titles = [f"Лекция {n} о XII в." for n in range(1, 4)]
    assert has("История России") == set(titles)
    assert "Сложность алгоритмов" in has("Информатика") and set(titles) < has("Информатика")
    assert has("Математика") == {*titles, "Матрицы и операции над ними"}  # тема, на которой видна связь предметов, остаётся
    assert {"Одна лекция", "Законы Ньютона"} < has("Физика")
    assert g["lectures"] == [{"subject": "Информатика", "n": 3}, {"subject": "История России", "n": 3}, {"subject": "Математика", "n": 3}, {"subject": "Физика", "n": 1}]
    room = c.get("/api/me", headers=guest).json()["room"]
    assert sample.program(db, room)["История России"] == titles and sample.program(db, room)["Информатика"] == sample.COURSES["Информатика"]


def test_weak_lectures_stay_out_of_demo(world):  # noqa: F811
    db, uid = world
    good = LONG + "\nТрадиции раскрываются по указанным страницам пособий.\n\n## Вопросы для самоконтроля\n\n- Что такое стек?\n\n## Литература\n- Учебник"
    for title, text in (("Стек", good), ("Куча", "## План\n- Проводились реформы.\n" * 20)):
        db.execute("UPDATE materials SET body=? WHERE owner_id=? AND title=?", (text, uid, title))
        autonotes.remember(db, body(db, uid, title)["id"], "lecture", text)
    ready = {t: b for _, t, b in autonotes.lectures(db)}
    assert set(ready) == {"Стек"} and not any(x in ready["Стек"] for x in ("пособий", "самоконтроля", "Учебник"))


def test_history_map_shows_gaps(world, c):  # noqa: F811
    """Лекции по истории приходят из Moodle, но на графе гостя уже видно, что пройдено, а где пробел."""
    db, uid = world
    want = {"История как наука": "strong", "Борьба Руси за независимость в XIII в": "gap", "Эпоха «дворцовых переворотов». 1725–1762 гг": "ok",
            "Россия в 1990-е гг": ""}
    for i, title in enumerate(want, 10):
        db.execute("INSERT INTO moodle_topics(grp,course_id,item,subject,title,term,ord,wide) VALUES(?,1,?,'История России',?,'осень 2022',?,1)", (config.MOODLE_GROUP, f"s{i}", title, i))
    main.topics.deliver_history(db, db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    for m in db.execute("SELECT id FROM materials WHERE owner_id=? AND subject='История России'", (uid,)).fetchall():
        db.execute("UPDATE materials SET body=? WHERE id=?", (LONG, m["id"]))
        autonotes.remember(db, m["id"], "lecture", LONG)
    nodes = [n for n in c.get("/api/graph", headers=demo(c)).json()["nodes"] if n["subject"] == "История России"]
    assert {n["title"].rstrip("."): n["level"] for n in nodes} == want
