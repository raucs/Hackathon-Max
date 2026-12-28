"""Темы Moodle только за нужный семестр: отбор курсов и уход лишних тем с графа."""
import time

import pytest

from app import config, main, moodle, split, topics
from app.db import connect

G = "Тест-1301-06-00"
OLD = topics.moment("2023-09-04", "10:00")


@pytest.fixture
def owner(monkeypatch):
    main.univer.init()
    from app import db as base
    base.init()
    db = connect()
    db.execute("DELETE FROM moodle_topics WHERE grp=?", (G,))
    db.execute("DELETE FROM users WHERE account='semestr'")
    db.execute("DELETE FROM cache WHERE key=?", ("course:" + G,))
    uid = db.execute("INSERT INTO users(name,grp,account,created_at) VALUES('Я',?,'semestr',0)", (G,)).lastrowid
    for k, v in {"MOODLE_GROUP": G, "MOODLE_TERM": "все", "MOODLE_COURSES": set(), "VYATSU_LOGIN": "semestr"}.items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(moodle, "_state", {"token": "t", "user": 7})
    monkeypatch.setattr(split, "semester", lambda g: ([{"subject": "Физика"}], True))
    yield db, db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    db.close()


COURSES = [{"id": 1, "fullname": "Физика", "startdate": OLD}, {"id": 2, "fullname": "История", "startdate": OLD}, {"id": 3, "fullname": "Химия", "startdate": OLD}]


def load(monkeypatch, broken=()):
    seen = []

    def call(f, wait=60, **p):
        if "courses" in f:
            return COURSES
        seen.append(p["courseid"])
        if p["courseid"] in broken:
            raise moodle.MoodleError("http500")
        return [{"id": i, "section": i, "name": f"Л1.{i} {'Первая глава' if i == 1 else 'Вторая глава'}"} for i in (1, 2)]
    monkeypatch.setattr(moodle, "call", call)
    monkeypatch.setattr(moodle, "_history", {"next": 0.0, "state": "loading", "text": ""})
    moodle.load_history()
    return seen


def shown(db, u):
    topics.deliver_history(db, u)
    return sorted((r["subject"], r["title"], bool(r["body"])) for r in db.execute("SELECT m.* FROM shelf s JOIN materials m ON m.id=s.material_id WHERE s.user_id=?", (u["id"],)))


def test_first_autumn_years(monkeypatch):
    monkeypatch.setattr(config, "MOODLE_GROUP", "ИНБб-4301-02-00")
    for day in ("2026-12-28", "2027-01-15", "2027-03-01"):
        assert moodle.first_autumns(topics.moment(day, "10:00")) == [("осень", 2023), ("осень", 2022)]
    for text, want in (("осень 2022", ("осень", 2022)), ("весна 2024", ("весна", 2024)), ("все", None), ("", None), ("2023", None)):
        monkeypatch.setattr(config, "MOODLE_TERM", text)
        assert moodle.target() == want


def test_past_courses():
    at = lambda d: topics.moment(d, "10:00")  # noqa: E731
    courses = [{"id": i, "fullname": n, "startdate": at(d)} for i, (n, d) in enumerate((
        ("Математика", "2023-09-02"), ("Математика", "2024-09-02"), ("Физика", "2021-01-20"), ("Физика полупроводников", "2025-09-01"),
        ("Информатика", "2020-02-02"), ("Информатика", "2021-02-02"), ("Криптография", "2023-09-02"), ("История России 2024/2025", "2023-09-02"),
        ("Физическая культура и спорт", "2023-09-02")))]
    sure, doubt = moodle.past(courses, "осень", 2023, ["Математика", "Физика", "Информатика", "История России", "Физическая культура и спорт"])
    assert set(sure) == {0, 2} and set(doubt) == {4, 5, 6}
    assert set(moodle.past(courses, "осень", 2023, [])[0]) == {0, 6}  # не первый курс: остаётся только дата


def test_extra_topics_leave_and_notes_stay(owner, monkeypatch):
    db, u = owner
    load(monkeypatch)
    assert len(shown(db, u)) == 6
    db.execute("UPDATE materials SET body='мой конспект' WHERE owner_id=? AND subject='История' AND title LIKE 'Первая%'", (u["id"],))
    monkeypatch.setattr(config, "MOODLE_TERM", moodle.term(int(time.time())))
    assert load(monkeypatch, broken=[1]) == [1] and len(shown(db, u)) == 6  # Moodle сломался: ничего не убираем
    assert load(monkeypatch) == [1]  # лишние курсы не читаем совсем
    assert shown(db, u) == [("История", "Первая глава", True), ("Физика", "Вторая глава", False), ("Физика", "Первая глава", False)]


def test_unknown_schedule_or_term_keeps_topics(owner, monkeypatch):
    db, u = owner
    load(monkeypatch)
    monkeypatch.setattr(config, "MOODLE_TERM", moodle.term(int(time.time())))
    monkeypatch.setattr(split, "semester", lambda g: ([{"subject": "Физика"}], False))
    load(monkeypatch)
    assert len(shown(db, u)) == 6

    def down(g):
        raise LookupError
    monkeypatch.setattr(split, "semester", down)
    load(monkeypatch)
    assert len(shown(db, u)) == 6 and "семестра" in moodle.history_state()["text"]


def test_trial_changes_nothing_and_tells_the_list(owner, monkeypatch, caplog):
    db, u = owner
    monkeypatch.setattr(config, "MOODLE_TERM", "")
    monkeypatch.setattr(moodle, "freshman", lambda: ["Химия"])
    monkeypatch.setattr(moodle, "first_autumns", lambda: [("осень", 2023), ("осень", 2022)])
    load(monkeypatch)
    said = [r.getMessage() for r in caplog.records if "проба" in r.getMessage()]
    assert len(shown(db, u)) == 6 and len(said) == 2 and "осень 2023: предметов 1: Химия (курс 3" in said[0]


def test_past_term_and_listed_course(owner, monkeypatch):
    db, u = owner
    monkeypatch.setattr(config, "MOODLE_TERM", "осень 2023")
    monkeypatch.setattr(moodle, "first_autumns", lambda: [("осень", 2023), ("осень", 2022)])
    monkeypatch.setattr(moodle, "freshman", lambda: ["Физика", "История"])
    load(monkeypatch)
    assert {x[0] for x in shown(db, u)} == {"Физика", "История"}
    row = db.execute("SELECT value FROM cache WHERE key=?", ("course:" + G,)).fetchone()
    assert not row or "Физика" not in row["value"]  # на нынешние пары физика первого курса не встаёт
    other = db.execute("INSERT INTO users(name,grp,account,created_at) VALUES('Другой',?,NULL,0)", (G,)).lastrowid
    assert len(topics.history_waiting(db, db.execute("SELECT * FROM users WHERE id=?", (other,)).fetchone())) == 4  # видит вся группа
    monkeypatch.setattr(config, "MOODLE_TERM", "осень 2022")
    monkeypatch.setattr(config, "MOODLE_COURSES", {3})
    load(monkeypatch)
    assert {x[0] for x in shown(db, u)} == {"Физика", "История", "Химия"}
