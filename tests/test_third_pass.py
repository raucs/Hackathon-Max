"""Третий проход по дырам: дни и недели в вопросах боту, сообщения администратора, вопросы мимо справочника."""
import time
from datetime import date, timedelta

import pytest

from app import answers, bot, places, schedule
from app.db import connect
from tests.test_api import c, fresh_limits  # noqa: F401
from tests.test_bot import CHAT, account, bind, max_api, say  # noqa: F401
from tests.test_topics import lesson

pytestmark = pytest.mark.usefixtures("c")
SUNDAY = date(2026, 12, 27)


@pytest.fixture
def sunday(monkeypatch):
    monkeypatch.setattr(schedule, "today", lambda: SUNDAY)


@pytest.fixture
def two_weeks(monkeypatch, sunday):
    """Два файла расписания по две недели: неделя на их границе берётся из обоих."""
    def for_group(grp, day=None):
        start = date(2026, 12, 14) if (day or SUNDAY) < date(2026, 12, 28) else date(2026, 12, 28)
        days = [d for d in ("2026-12-27", "2026-12-28", "2026-12-30", "2027-01-05") if start.isoformat() <= d <= (start + timedelta(days=13)).isoformat()]
        return {"from": start.isoformat(), "to": (start + timedelta(days=13)).isoformat(), "updated_at": 0, "source": "", "next": None,
                "lessons": [{**lesson(day=d, start="08:20"), "subject": "Математика", "teacher": "Примеров П.П.", "sub": 0} for d in days]}
    monkeypatch.setattr(schedule, "for_group", for_group)


@pytest.mark.parametrize("text, what", [
    ("пары 28 декабря", date(2026, 12, 28)), ("какие пары 28.12", date(2026, 12, 28)), ("расписание на 11 января", date(2027, 1, 11)),
    ("пары 31 февраля", "nodate"), ("какие пары были вчера", date(2026, 12, 26)), ("пары на следующей неделе", "nextweek"),
    ("расписание на неделю", "week"), ("пары на этой неделе", "thisweek"), ("пары в среду на следующей неделе", date(2026, 12, 30)),
    ("пары в субботу", 5), ("пары завтра", "tomorrow"), ("расписание звонков", "bells"), ("во сколько начинается 2 пара", "bells"),
    ("во сколько завтра первая пара", "tomorrow"), ("какие аудитории свободны", "rooms"), ("мудл не работает", "outage"), ("не работает личный кабинет", "outage"),
    ("беспилотная опасность?", "danger"), ("помоги", "help"), ("что нового", "notices"), ("как записаться на защиту", "howjoin"), ("как подать заявление", None)])
def test_intent(sunday, text, what):
    assert answers.intent(text) == what


def test_week_and_date_answers(c, max_api, two_weeks):
    account(c, 60)
    got = say(c, max_api, "расписание на неделю", 60)["text"]
    assert all(d in got for d in ("27 декабря", "28 декабря", "30 декабря")) and "5 января" not in got
    assert "27 декабря" not in say(c, max_api, "пары на следующей неделе", 60)["text"]
    assert "28 декабря" in say(c, max_api, "пары 28.12", 60)["text"]
    for text in ("/пары 30 декабря", "/сегодня 30.12"):
        assert "Среда, 30 декабря" in say(c, max_api, text, 60)["text"], text
    bind(60)
    assert "Среда, 30 декабря" in say(c, max_api, "/пары 30 декабря", 60, chat=CHAT)["text"]
    assert "Воскресенье, 27 декабря" in say(c, max_api, "/сегодня", 60)["text"].replace("Сегодня, в", "В")
    assert "Такого числа" in say(c, max_api, "пары 31 февраля", 60)["text"]
    far = say(c, max_api, "пары 1 марта", 60)["text"]
    assert "пока нет" in far


def test_who_teaches(c, max_api, two_weeks):
    account(c, 60)
    assert "Математика: Примеров П.П." in say(c, max_api, "Кто ведёт математику?", 60)["text"]
    assert "не нашёл" in say(c, max_api, "кто ведет химию", 60)["text"]


def test_teacher_by_surname_and_date(monkeypatch, sunday):
    asked = []
    monkeypatch.setattr(places, "loaded", lambda d: ([({}, ["Наумович Н.Н."])], 1))
    monkeypatch.setattr(places, "day_of", lambda n, d: asked.append(d) or {"slots": []})
    assert bot.busy_teacher("где сейчас Наумович").startswith("Наумович Н.Н.")
    assert bot.busy_teacher("занятость Наумович 28 декабря").startswith("Наумович Н.Н.")
    assert asked == ["2026-12-27", "2026-12-28"]
    assert bot.busy_teacher("где столовая") is None and bot.busy_teacher("где корпус 1") is None

    def fail(d):
        raise LookupError("нет связи")
    monkeypatch.setattr(places, "loaded", fail)
    assert bot.busy_teacher("где столовая") is None


def test_admin_message_reaches_bot(c, max_api):
    account(c, 60)
    db = connect()
    uid = db.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]

    def write(about, state, text, ago=60, space="real"):
        db.execute("INSERT INTO alerts(space,author_id,about,state,text,created_at) VALUES(?,?,?,?,?,?)", (space, uid, about, state, text, int(time.time()) - ago))
    db.execute("DELETE FROM alerts")
    try:
        none = say(c, max_api, "беспилотная опасность", 60)["text"]
        assert "не сообщал" in none and "не значит" in none
        assert "не сообщал" in say(c, max_api, "moodle не работает", 60)["text"]
        write("moodle", "down", "Moodle не работает", 3 * 86400)
        write("drone", "down", "Беспилотная опасность")
        write("", "info", "Старая новость", 3 * 86400)
        write("site", "down", "Чужая комната", space="demo_x")
        assert "Беспилотная опасность" in say(c, max_api, "есть беспилотная опасность?", 60)["text"]
        got = say(c, max_api, "мудл не работает", 60)["text"]
        assert "Moodle не работает" in got and "Беспилотная" not in got
        got = say(c, max_api, "объявления", 60)["text"]
        assert "Moodle не работает" in got and "Беспилотная" in got and "Старая" not in got and "Чужая" not in got
        write("moodle", "up", "Moodle снова работает")
        got = say(c, max_api, "объявления", 60)["text"]
        assert "снова работает" in got and "Moodle не работает" not in got
    finally:
        db.execute("DELETE FROM alerts")
        db.close()


@pytest.mark.parametrize("question, part", [("кто декан", "какого факультета"), ("как позвонить в деканат", "какого факультета"), ("кто такой Пугач", "Ректор"),
                                            ("вай фай пароль", "не нашёл"), ("оплата обучения", "не нашёл"), ("забыл пароль", "auth/restore")])
def test_directory_does_not_mislead(question, part):
    assert part in answers.answer(question)[0]
