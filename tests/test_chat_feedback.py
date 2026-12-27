"""Замечания команды после технической защиты: объявления в чате группы, темы двух групп, названия лекций из Moodle."""
import time

import pytest

from app import answers, bot, schedule, topics
from app.db import connect, tx
from app.moodle import course_topics, section_title
from tests.test_api import c, demo, fresh_limits, head  # noqa: F401
from tests.test_bot import CHAT, account, bind, max_api, say  # noqa: F401
from tests.test_topics import lesson

A, B = "ИВТб-1301-06-00", "ИВТб-1302-06-00"


def write(db, grp, text, to="", ago=60, sub=0):
    uid = db.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
    return db.execute("INSERT INTO notices(space,author_id,author,grp,subgroup,to_person,to_name,text,created_at) VALUES('real',?,?,?,?,?,?,?,?)",
                      (uid, "Примеров П.П.", grp, sub, to, "", text, int(time.time()) - ago)).lastrowid


def test_group_chat_shows_notices_on_request(c, max_api):
    account(c, 60)
    bind(60)
    db = connect()
    nid = write(db, A, "Контрольная в пятницу")
    db.execute("INSERT INTO notice_files(notice_id,code,name,size) VALUES(?,'x','Задачи.docx',5)", (nid,))
    write(db, A, "Вам лично", to="user:1")
    write(db, B, "Чужой группе")
    write(db, A, "Давно прошло", ago=20 * 86400)
    db.close()
    for text, chat in (("/объявления", CHAT), ("@se1_bot какие объявления", CHAT), ("объявления", None)):
        got = say(c, max_api, text, 60, **({"chat": chat} if chat else {}))["text"]
        assert "Контрольная в пятницу" in got and "файлов в приложении: 1" in got, text
        assert not any(x in got for x in ("лично", "Чужой", "Давно", "docx")), text
    say(c, max_api, A, 61)  # группу выбрал сам, учётки нет
    assert "учёткой" in say(c, max_api, "объявления", 61)["text"]


def test_two_groups_get_own_topics(c, monkeypatch):
    """Одной группе тема пришла из Moodle, у другой свой преподаватель и своя тема: чаты их не путают."""
    x = lesson(day=schedule.today().isoformat(), start="00:00")
    mine = {A: {**x, "teacher": "Примеров П.П."}, B: {**x, "teacher": "Образцов О.О."}}
    monkeypatch.setattr(schedule, "for_group", lambda grp, *a: {"lessons": [dict(mine[grp])], "updated_at": 0, "source": "", "from": x["date"], "to": x["date"]})
    db = connect()
    with tx(db):
        topics.put(db, "real", A, mine[A], "Предел функции", "moodle", True)
        topics.put(db, "real", B, mine[B], "Ряды Фурье", "teacher", True)
        topics.attach(db, "real", B, mine[B], "Ряд Фурье это представление функции суммой гармоник.")
    first, second = (bot.lessons(db, "today", g, None)[0] for g in (A, B))
    with tx(db):
        db.execute("DELETE FROM topics WHERE space='real'")
    db.close()
    assert "Тема: Предел функции" in first and "Фурье" not in first
    assert "Тема: Ряды Фурье" in second and "Предел" not in second


@pytest.mark.parametrize("name, title", [
    ("Лекция 1-6. Матрицы и определители", "Матрицы и определители"), ("Лекции 5–7 Пределы", "Пределы"), ("Лекции №1, 2: Ряды", "Ряды"),
    ("Лекция 8-11", ""), ("Лекции", "Лекции"), ("Лекция 3. 3D-графика", "3D-графика"), ("Тема 2. Базы данных", "Базы данных")])
def test_lecture_range_is_not_a_topic(name, title):
    assert section_title({"name": name}) == title


def test_course_with_ranges():
    mod = lambda i, name: {"id": i, "name": name, "modname": "resource"}  # noqa: E731
    got = course_topics([{"id": 1, "section": 1, "name": "Лекции", "modules": [mod(1, "Лекции 1-6 Матрицы.pdf"), mod(2, "Лекция 5-7.pdf"), mod(3, "Лекции 8-11. Интегралы.pptx")]}])
    assert [t for _, t in got] == ["Матрицы", "Интегралы"]


@pytest.mark.parametrize("text, what", [("объявления", "notices"), ("Какие объявления?", "notices"), ("что писали преподаватели", "notices"), ("как подать объявление о потере", None)])
def test_notice_question(text, what):
    assert answers.intent(text) == what


def test_app_link_leads_to_the_same_room(c):
    me = c.get("/api/me", headers=demo(c)).json()
    assert me["app_link"].endswith(me["room"]) and "startapp" in me["app_link"]
