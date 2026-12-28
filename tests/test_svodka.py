"""Замечания перед финалом: приёмы, лекции преподавателя, выгрузка графа и новые ответы бота."""
import io
import time
import zipfile
from datetime import timedelta

import pytest

from app import answers, bot, main, places, schedule, split
from app.db import connect
from tests.test_api import c, demo, fresh_limits, head, office  # noqa: F401
from tests.test_bot import CHAT, account, bind, max_api, say  # noqa: F401
from tests.test_topics import lesson, nodes, put

A, B = "ИНБб-1301-02-00", "ИНБб-1302-02-00"


def people(c, *ids):
    room = c.get("/api/me", headers=demo(c)).json()["room"]
    return [office(room) if x == "a1" else head(c.post("/api/login/demo", json={"room": room, "person": x}).json()["token"]) for x in ids]


def test_teacher_sees_only_own_queues(c):
    first, second, student = people(c, "t1", "t2", "s101")
    codes = [r["code"] for r in c.get("/api/receptions", headers=first).json()]
    assert codes and c.get("/api/receptions", headers=second).json() == []
    assert codes == [r["code"] for r in c.get("/api/receptions", headers=student).json()]


def test_reception_ends_by_itself_and_can_be_extended(c):
    host, student = people(c, "t1", "s101")
    code = c.get("/api/receptions", headers=host).json()[0]["code"]
    c.post(f"/api/receptions/{code}/join", json={}, headers=student)
    db = connect()
    move = lambda ago: db.execute("UPDATE receptions SET until_at=?, state='live' WHERE code=?", (int(time.time()) - ago, code))  # noqa: E731
    move(600)
    assert c.post(f"/api/receptions/{code}/extend", headers=student).status_code == 403
    assert c.post(f"/api/receptions/{code}/extend", headers=host).json()["until_at"] > time.time() + 1700
    move(main.OVERTIME + 5)
    assert code not in [r["code"] for r in c.get("/api/receptions", headers=host).json()]
    r = c.get(f"/api/receptions/{code}", headers=student).json()
    assert r["state"] == "done" and not [e for e in r["entries"] if e["state"] == "now"]
    assert c.post(f"/api/receptions/{code}/extend", headers=host).status_code == 409
    db.close()


@pytest.mark.parametrize("room, saved", [("оыртвалорыыв", None), ("77-109", None), ("1-109", "1-109"), (" 1 – 109а ", "1-109а"), ("ОНЛАЙН", "Онлайн")])
def test_room_is_checked(c, room, saved):
    (host,) = people(c, "t1")
    r = c.post("/api/receptions", headers=host, json={"teacher": "Я я", "subject": "Сети", "room": room, "minutes": 60, "groups": [B]})
    assert r.status_code == (200 if saved else 400)
    if saved:
        assert c.get(f"/api/receptions/{r.json()['code']}", headers=host).json()["room"] == saved


def test_people_list_needs_login(c):
    assert c.get("/api/demo/people").status_code == 401


def test_new_room_starts_calm(c):
    who, admin = people(c, "s101", "a1")
    calls = c.get("/api/alerts", headers=who).json()
    assert [(a["state"], a["actual"]) for a in calls] == [("info", True)]
    c.post("/api/alerts", json={"text": "Moodle не работает", "about": "moodle", "state": "down"}, headers=admin)
    assert c.get("/api/alerts", headers=who).json()[0]["actual"]
    db = connect()
    db.execute("UPDATE alerts SET created_at=created_at-7200 WHERE about='moodle'")
    db.close()
    # студент проверку прошлого гостя уже не видит, администратор может её удалить, а начальное сообщение осталось
    assert [a["about"] for a in c.get("/api/alerts", headers=who).json()] == [""]
    assert [a["actual"] for a in c.get("/api/alerts", headers=admin).json()] == [False, True]


def test_teacher_attaches_lecture(c, monkeypatch):
    x = lesson()
    monkeypatch.setattr(schedule, "for_group", lambda *a: {"lessons": [x], "updated_at": 0, "source": ""})
    host, early, late = people(c, "t1", "s101", "s102")
    text = "Предел функции — это число, к которому стремятся её значения. " * 3
    form = {"day": x["date"], "start": x["start"], "subject": x["subject"], "groups": [A]}
    send = lambda who, name, data=text, **more: c.post("/api/topics/file", headers=who, data=form | more, files={"file": (name, data)}).status_code  # noqa: E731
    assert send(early, "a.md") == 403 and send(host, "a.exe") == 400 and send(host, "a.md", "мало") == 400
    assert put(c, host, x, "Предел").status_code == 200 and nodes(c, early)["Предел"]["empty"]
    assert send(host, "a.md") == 200
    for who in (early, late):  # и тому, у кого тема уже была, и тому, кто откроет граф позже
        n = nodes(c, who)["Предел"]
        assert not n["empty"] and "стремятся" in c.get(f"/api/materials/{n['id']}", headers=who).json()["body"]
    mine = nodes(c, early)["Предел"]["id"]
    c.patch(f"/api/materials/{mine}", headers=early, json={"subject": x["subject"], "title": "Предел", "body": "Мой собственный конспект о пределах функции"})
    assert send(host, "b.md", text + "Дополнено.") == 200
    assert c.get(f"/api/materials/{mine}", headers=early).json()["body"].startswith("Мой собственный")
    assert "Дополнено" in c.get(f"/api/materials/{nodes(c, late)['Предел']['id']}", headers=late).json()["body"]
    put(c, host, x, "")  # тему убрали: чужой текст уходит, свой остаётся
    assert "Предел" in nodes(c, early) and "Предел" not in nodes(c, late)


def test_topics_in_course_order(c, monkeypatch):
    days = [(schedule.today() + timedelta(days=n)).isoformat() for n in (1, 2, 3)]
    plan = [lesson(day=d) for d in days] + [{**lesson(day=days[0], start="10:00"), "kind": "Лабораторная работа"}]
    monkeypatch.setattr(schedule, "for_group", lambda *a: {"lessons": plan, "updated_at": 0, "source": ""})
    monkeypatch.setattr(split, "semester", lambda grp: (plan, True))
    host, student = people(c, "t1", "s101")
    put(c, host, plan[0], "Системы линейных уравнений")
    fill = lambda who, **x: c.post("/api/topics/fill", json={"subject": "Математика", **x}, headers=who)  # noqa: E731
    assert fill(student).status_code == 403
    want = [(days[1], "Предел функции"), (days[2], "Производная функции")]
    assert [(x["day"], x["title"]) for x in fill(host).json()] == want
    assert [(x["day"], x["title"]) for x in fill(host, save=True).json()] == want and fill(host).json() == []


def test_graph_archive(c):
    who, other = people(c, "s101", "s102")
    r = c.get("/api/export-link", headers=who).json()
    got = c.get(r["url"])  # без входа, по подписи: файл качает сам MAX
    names = zipfile.ZipFile(io.BytesIO(got.content)).namelist()
    assert len(names) == r["count"] == len(set(names)) == len(nodes(c, who))
    assert c.get(r["url"][:-1] + ("0" if r["url"][-1] != "0" else "1")).status_code == 403
    mid = nodes(c, who)["Сложность алгоритмов"]["id"]
    one, two = (c.get(f"/api/export-link?material={mid}&depth={d}", headers=who).json() for d in (1, 2))
    assert 1 < one["count"] <= two["count"] <= r["count"]
    z = zipfile.ZipFile(io.BytesIO(c.get(one["url"]).content))
    assert "[[" in z.read("Информатика/Сложность алгоритмов.md").decode()
    assert c.get(f"/api/export-link?material={mid}", headers=other).status_code == 404


def test_bot_small_talk_and_group(c, max_api):
    account(c, 60)
    bind(60)
    ask = lambda text, **x: say(c, max_api, text, 60, **x)["text"]  # noqa: E731
    assert "помощник студентов" in ask("расскажи про себя") and "помощник студентов" in ask("@se1_bot расскажи про себя", chat=CHAT)
    assert ask("Скажи привет").startswith("Привет!") and "ИВТб-1301-06-00" in ask("в какой я группе учусь")
    assert "ещё не выбрали" in say(c, max_api, "в какой я группе учусь", 61)["text"]
    assert "Справка, что я учусь" in ask("справка что я учусь")


def test_bot_finds_teacher(c, max_api, monkeypatch):
    names = ["Наумович Т.В.", "Иванов П.С.", "Иванова П.С.", "Петровский А.А."]
    ready = [({"title": "Кафедра"}, names)]
    monkeypatch.setattr(places, "loaded", lambda day: (ready, 1))
    monkeypatch.setattr(places, "day_of", lambda name, day: {"slots": [{"start": "08:20", "end": "09:50", "lessons": [{"room": "1-109", "text": f"Физика {name}"}]}]})
    ask = lambda text, **x: say(c, max_api, text, 60, **x)["text"]  # noqa: E731
    for text in ("напиши занятость преподавателя наумович татьяна викторовна на понедельник", "где преподаватель Татьяна Наумович в понедельник"):
        r = ask(text)
        assert r.startswith("Наумович Т.В.\nПонедельник") and "1-109 Физика" in r
    assert ask("@se1_bot занятость преподавателя Наумович", chat=CHAT).startswith("Наумович Т.В.")
    assert "нет в расписании" in ask("пары преподавателя Сидоров завтра")
    assert places.named(ready, ["иванова"]) == ["Иванова П.С."] and places.named(ready, ["петровского"]) == ["Петровский А.А."]
    assert places.named(ready, ["иванов"]) == ["Иванов П.С."] and places.named(ready, ["наумович", "анна"]) == []
    monkeypatch.setattr(places, "loaded", lambda day: ([], 3))
    monkeypatch.setattr(places, "warm_later", lambda: None)
    assert "ещё загружаются" in ask("пары преподавателя Сидоров")


def test_thinking_message_becomes_the_answer(c, max_api, monkeypatch):
    monkeypatch.setattr(bot.llm, "enabled", lambda: True)
    monkeypatch.setattr(bot.llm, "find", lambda *a: {"help": [13], "forms": [], "faculties": []})
    account(c, 60)
    db = connect()
    db.execute("UPDATE users SET ai=? WHERE max_id='60'", (bot.llm.label(),))
    db.close()
    fake, broken = bot.call, []

    def call(method, path, **kw):
        fake(method, path, **kw)
        if method == "PUT" and broken:
            raise bot.ApiError("правка не прошла")
        return {"message": {"body": {"mid": "m7"}}}
    monkeypatch.setattr(bot, "call", call)
    steps = lambda: [(m, kw["json"]["text"] == "Думаю…" if "json" in kw else None) for m, p, kw in max_api.sent if p == "/messages"]  # noqa: E731
    say(c, max_api, "негде жить, куда обратиться", 60)
    assert steps() == [("POST", True), ("PUT", False)]
    say(c, max_api, "как взять академ", 60)
    assert steps() == [("POST", False)]  # нейросеть не нужна, ответ сразу
    broken.append(1)
    say(c, max_api, "негде жить, куда обратиться сейчас", 60)
    assert steps() == [("POST", True), ("PUT", False), ("DELETE", None), ("POST", False)]


@pytest.mark.parametrize("text", ["расписание преподавателей", "занятость аудиторий", "где найти преподавателя по физике", "какие пары завтра"])
def test_other_questions_are_not_about_teacher(text):
    assert answers.about_teacher(text) is None
