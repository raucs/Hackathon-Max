"""Рейтинг по тестам: место студента в своей группе и на факультете.

Вопросы у всех разные, потому что строятся по личным конспектам, поэтому сравниваем не тесты, а баллы.
Балл даёт верный ответ на вопрос, который человек видит впервые. Повторы баллов не дают, а потолок на тему
и на день не позволяет набрать их одним конспектом или за один вечер.
"""
import hashlib
import json
import re
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from . import auth, chats, univer
from .db import connect, get_db, tx
from .topics import MSK

router = APIRouter(prefix="/api")
PER_TOPIC, PER_DAY, TOP = 10, 30, 10
# material_id без внешнего ключа: иначе конспект можно удалить, загрузить снова и ответить на те же вопросы ещё раз
SCHEMA = """
CREATE TABLE IF NOT EXISTS rating(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, question TEXT NOT NULL,
  material_id INTEGER NOT NULL, points INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(user_id, question));
CREATE INDEX IF NOT EXISTS rating_at ON rating(user_id, at);
-- кто разрешил показывать своё имя однокурсникам
CREATE TABLE IF NOT EXISTS rating_names(user_id INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE);
"""
# Буквы шифра и факультет, по странице расписания ВятГУ на 26.12.2026.
# ЛВб нет намеренно: такой шифр есть сразу у двух факультетов.
FACULTIES = {
    "Факультет автоматики и вычислительной техники": "ИВТб ИКТб ИНБб УТб ИНБс",
    "Факультет компьютерных и физико-математических наук": "МКб ПМИб ФИб",
    "Институт биологии и биотехнологии": "Бб БТб",
    "Институт химии и экологии": "ГГб ЛДб ХМб ХТб",
    "Факультет истории, политических наук и культурологии": "ИСб ОРМб СЦб",
    "Факультет русского языка, литературы и медиакоммуникаций": "ЖКб РСОб ФЛб",
    "Факультет менеджмента и сервиса": "ГМб ИНб МНб ТРб УПб",
    "Факультет экономики и финансов": "БИб ЭКНб ЭБс",
    "Факультет педагогики и психологии": "ПЛб СДОб",
    "Факультет строительства и архитектуры": "СТб ТБб ГСб",
    "Факультет технологий, инжиниринга и дизайна": "МЛб МСб МТб ТХОб Дб ПТКс",
    "Факультет физической культуры и спорта": "ФКб АФКб",
    "Электротехнический факультет": "МРб ТиТб ЭиЭб",
    "Юридический институт": "ЮРб ПНБс ТАДс",
}
_BY_CODE = {code: name for name, codes in FACULTIES.items() for code in codes.split()}
# Баллы вымышленных студентов демо. У остальных людей эмулятора число выводится из номера.
DEMO = {"s101": 24, "s102": 33, "s103": 21, "s104": 41, "s105": 17, "s106": 29, "s107": 26, "s108": 9}


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    with tx(db):  # ответы, которые дали до появления рейтинга
        for r in db.execute("SELECT a.*, q.items FROM answers a JOIN quizzes q ON q.id=a.quiz_id JOIN users u ON u.id=a.user_id"
                            " WHERE u.role='student' AND q.items<>'[]' ORDER BY a.at, a.quiz_id, a.n").fetchall():
            items = json.loads(r["items"])
            if r["n"] < len(items):
                record(db, r["user_id"], items[r["n"]], bool(r["ok"]), r["at"])
    db.close()


def faculty(grp: str) -> str:
    return _BY_CODE.get(grp.split("-")[0], "")


def season(at: float) -> tuple[int, str]:
    """Начало семестра и его название. Январская сессия относится к осени."""
    d = datetime.fromtimestamp(at, MSK)
    if 2 <= d.month <= 8:
        return int(datetime(d.year, 2, 1, tzinfo=MSK).timestamp()), f"весна {d.year}"
    year = d.year - (d.month == 1)
    return int(datetime(year, 9, 1, tzinfo=MSK).timestamp()), f"осень {year}"


def _question(q: dict) -> str:
    """Один и тот же вопрос узнаём по тексту: он не меняется, если конспект загрузить второй раз."""
    text = f"{q['q']}|{q['options'][q['right']]}".lower()
    return hashlib.sha256(" ".join(re.findall(r"\w+", text)).encode()).hexdigest()[:20]


def record(db, uid: int, q: dict, ok: bool, at: int) -> int:
    """Записывает первую встречу с вопросом и возвращает полученные баллы. Вызывать внутри tx."""
    midnight = int(datetime.fromtimestamp(at, MSK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    topic = db.execute("SELECT COALESCE(SUM(points),0) s FROM rating WHERE user_id=? AND material_id=? AND at>=?",
                       (uid, q["material_id"], season(at)[0])).fetchone()["s"]
    day = db.execute("SELECT COALESCE(SUM(points),0) s FROM rating WHERE user_id=? AND at>=? AND at<?",
                     (uid, midnight, midnight + 86400)).fetchone()["s"]
    points = int(ok and topic < PER_TOPIC and day < PER_DAY)
    new = db.execute("INSERT OR IGNORE INTO rating VALUES(?,?,?,?,?)", (uid, _question(q), q["material_id"], points, at)).rowcount
    return points if new else 0


def people(db, u, scope: str) -> list[dict]:
    """Студенты группы или факультета и их баллы за семестр."""
    real = u["space"] == "real"
    home = faculty(u["grp"])
    inside = (lambda g: g == u["grp"]) if scope == "group" else (lambda g: bool(home) and faculty(g) == home)
    rows = [dict(r) for r in db.execute(
        "SELECT u.id, u.name, u.grp, u.person, u.account, EXISTS(SELECT 1 FROM rating_names n WHERE n.user_id=u.id) named,"
        " (SELECT COALESCE(SUM(points),0) FROM rating r WHERE r.user_id=u.id AND r.at>=?) points"
        " FROM users u WHERE space=? AND role='student'", (season(time.time())[0], u["space"]))]
    if real:  # группу без учётки можно выбрать любую, поэтому таких в рейтинге нет
        groups = {a["login"].lower(): a.get("group") for a in auth.accounts()}
        rows = [r for r in rows if r["account"] and groups.get(r["account"]) == r["grp"]]
    else:
        here = {r["person"]: r for r in rows}
        for g in univer.groups():
            for s in univer.students(g):
                r = here.get(s["id"])
                if not r:
                    r = {"id": 0, "name": s["name"], "grp": g, "points": 0}
                    rows.append(r)
                r["points"] += DEMO.get(s["id"], 8 + int(hashlib.sha256(s["id"].encode()).hexdigest(), 16) % 36)
        for r in rows:
            r["named"] = True  # люди вымышлены
    return [r for r in rows if inside(r["grp"])]


@router.get("/rating")
def rating(scope: str = Query("group", pattern="^(group|faculty)$"), u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] != "student" or chats.only_admin(u):
        raise HTTPException(403, "Рейтинг видят только студенты")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    out = {"scope": scope, "grp": u["grp"], "faculty": faculty(u["grp"]), "season": season(time.time())[1], "demo": u["space"] != "real",
           "per_topic": PER_TOPIC, "per_day": PER_DAY, "locked": not chats.confirmed(u), "rows": [], "total": 0, "me": None,
           "shown": bool(db.execute("SELECT 1 FROM rating_names WHERE user_id=?", (u["id"],)).fetchone())}
    if out["locked"]:
        return out
    found = sorted((r for r in people(db, u, scope) if r["points"]), key=lambda r: (-r["points"], r["name"]))
    scores = [r["points"] for r in found]
    rows = [{"place": scores.index(r["points"]) + 1, "points": r["points"], "grp": r["grp"], "me": r["id"] == u["id"],
             "name": r["name"] if r["named"] or r["id"] == u["id"] else ""} for r in found]
    out["total"] = len(rows)
    out["me"] = next((r for r in rows if r["me"]), None)
    # ниже десятого места показываем только самого студента: список отстающих никому не нужен
    out["rows"] = [r for i, r in enumerate(rows) if i < TOP or r["me"]]
    mine = out["me"]["points"] if out["me"] else 0
    out["ahead"] = min((s for s in scores if s > mine), default=mine) - mine
    return out


class Name(BaseModel):
    show: bool


@router.post("/rating/name")
def show_name(x: Name, u=Depends(auth.current_user), db=Depends(get_db)):
    if x.show:
        db.execute("INSERT OR IGNORE INTO rating_names VALUES(?)", (u["id"],))
    else:
        db.execute("DELETE FROM rating_names WHERE user_id=?", (u["id"],))
    return {}
