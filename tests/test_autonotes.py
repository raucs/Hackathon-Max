"""Конспекты по всем темам семестра: Moodle и нейросеть имитируются."""
import secrets

import pytest

from app import autonotes, config, llm, main, moodle
from app.db import connect
from tests.test_ai import api, c, student  # noqa: F401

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

    def lecture(course, item):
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
    assert waits[0] == 30 and waits[-1] == 600 and api.sent == []  # сбой Moodle не повод выдумывать по названию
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
