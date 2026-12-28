"""«Пульс пары», чаты кафедры и факультета."""
import pytest

from app import chats, schedule
from tests.test_api import c, demo, fresh_limits, head, office  # noqa: F401
from tests.test_topics import DAY, lesson, plan  # noqa: F401

PAIR = {"day": DAY, "start": "00:00", "subject": "Информатика", "sub": 0}


@pytest.fixture
def who(c):
    first = demo(c)
    room = c.get("/api/me", headers=first).json()["room"]
    return lambda pid: office(room) if pid == "a1" else head(c.post("/api/login/demo", json={"room": room, "person": pid}, headers=first).json()["token"])


def test_question_stays_anonymous(c, who, plan):
    plan(lesson(subject="Информатика"))
    s, other, stream, t, wrong = who("s101"), who("s102"), who("s201"), who("t1"), who("t2")
    ask = lambda h, text: c.post("/api/pulse", json={**PAIR, "text": text}, headers=h).status_code  # noqa: E731
    seen = lambda h: c.get("/api/pulse", params=PAIR, headers=h).json()["items"]  # noqa: E731
    assert ask(t, "Почему так?") == 403 and ask(s, "  а ") == 400
    assert ask(s, "Чем хеш-таблица лучше дерева?") == 200 and ask(s, "Чем хеш-таблица лучше дерева?") == 409
    assert len(seen(s)) == 1 and seen(other) == [] and seen(wrong) == []  # до ответа видят автор и преподаватель пары
    got = c.get("/api/pulse/new", headers=t)
    assert len(got.json()) == 1 and not any(x in got.text for x in ("Примеров", "s101", "user")) and not got.json()[0]["mine"]
    qid = got.json()[0]["id"]
    assert c.post(f"/api/pulse/{qid}", json={"answer": "Быстрее поиск"}, headers=wrong).status_code == 404
    assert c.post(f"/api/pulse/{qid}", json={"answer": "Быстрее поиск"}, headers=s).status_code == 403
    assert c.post(f"/api/pulse/{qid}", json={"answer": "Быстрее поиск"}, headers=t).status_code == 200
    assert seen(other)[0]["answer"] == "Быстрее поиск" and not seen(other)[0]["mine"] and len(seen(stream)) == 1  # поток видит тоже
    assert len(c.get("/api/pulse/new", headers=s).json()) == 1 and c.get("/api/pulse/new", headers=other).json() == []
    c.post(f"/api/pulse/{qid}/seen", headers=s)
    assert c.get("/api/pulse/new", headers=s).json() == []
    assert ask(s, "Второй вопрос") == 200 and ask(s, "Третий вопрос") == 200 and ask(s, "Четвёртый вопрос") == 429
    hidden = c.get("/api/pulse/new", headers=t).json()[0]["id"]
    assert c.post(f"/api/pulse/{hidden}", json={"hide": True}, headers=t).status_code == 200
    assert hidden not in [x["id"] for x in seen(t)]


def test_common_chats(c, who, monkeypatch):
    fac = "Факультет автоматики и вычислительной техники"
    names = {"ИНБб-1301-02-00": fac, "ЮРб-1301-01-00": "Юридический институт"}
    monkeypatch.setattr(schedule, "faculties", lambda: names)
    monkeypatch.setattr(schedule, "index", lambda: names)
    s, a = who("s101"), who("a1")
    mine = lambda: [x["title"] for x in c.get("/api/chat", headers=s).json()["items"] if x["common"]]  # noqa: E731
    assert mine() == ["Чат направления «Информационная безопасность»", "Чат факультета ФАВТ"]
    x = {"wide": "dept", "who": "ЮРб", "title": "Чат кафедры права", "link": ""}
    assert c.post("/api/chats/common", json=x, headers=s).status_code == 403
    assert c.post("/api/chats/common", json=x, headers=a).status_code == 200 and "Чат кафедры права" not in mine()
    assert c.post("/api/chats/common", json={**x, "who": "Нет такой"}, headers=a).status_code == 400
    assert c.post("/api/chats/common", json={**x, "wide": "faculty", "who": "Нет такого"}, headers=a).status_code == 400
    assert c.post("/api/chats/common", json={**x, "link": "https://evil.ru/join/1"}, headers=a).status_code == 400
    cid = next(v["id"] for v in c.get("/api/chats", headers=a).json() if v["who"] == "ЮРб")
    assert c.post(f"/api/chats/common?cid={cid}", json={**x, "who": "ИНБб, ЮРб"}, headers=a).status_code == 200 and "Чат кафедры права" in mine()


def test_faculties_from_page():
    html = """<div class="fak_name" data-fak_id="1">Институт биологии (факультет)(ОРУ)
      <div class="grpPeriod" data-grp_period_id="1"> БИб-1301-01-00 </div><div class="listPeriod" id="listPeriod_1"></div>"""
    assert schedule.parse_faculties(html) == {"БИб-1301-01-00": "Институт биологии"}
    assert chats.ciphers("ИВТб, ПИб;") == ["ивтб", "пиб"]
