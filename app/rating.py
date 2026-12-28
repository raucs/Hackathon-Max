"""Рейтинг по тестам: место студента в своей группе и на потоке.

Вопросы у всех разные, потому что строятся по личным конспектам, поэтому сравниваем не тесты, а баллы.
Верный ответ с первой попытки даёт максимум, со второй и третьей меньше, дальше ноль: после попытки правильный
ответ уже показан. Засчитанный вопрос второй раз баллов не даёт, набранное не отнимается. Потолок на тему и на день
не позволяет набрать место одним конспектом или за один вечер.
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
PAY = (4, 2, 1)  # за верный ответ с первой, второй и третьей попытки
PER_TOPIC, PER_DAY, TOP = 40, 120, 10
# material_id без внешнего ключа: иначе конспект можно удалить, загрузить снова и ответить на те же вопросы ещё раз
SCHEMA = """
CREATE TABLE IF NOT EXISTS rating_facts(
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, fact TEXT NOT NULL, material_id INTEGER NOT NULL,
  tries INTEGER NOT NULL, points INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(user_id, fact));
CREATE INDEX IF NOT EXISTS rating_facts_at ON rating_facts(user_id, at);
-- кто разрешил показывать своё имя однокурсникам
CREATE TABLE IF NOT EXISTS rating_names(user_id INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE);
"""
# Баллы вымышленных студентов демо. У остальных людей эмулятора число выводится из номера.
DEMO = {"s101": 96, "s102": 132, "s103": 84, "s104": 164, "s105": 68, "s106": 116, "s107": 104, "s108": 36}


def init() -> None:
    db = connect()
    fresh = not db.execute("SELECT 1 FROM sqlite_master WHERE name='rating_facts'").fetchone()
    db.executescript(SCHEMA)
    with tx(db):  # ответы, которые дали до этих правил, считаем один раз, при создании таблицы
        for r in [] if not fresh else db.execute("SELECT a.*, q.items FROM answers a JOIN quizzes q ON q.id=a.quiz_id JOIN users u ON u.id=a.user_id"
                            " WHERE u.role='student' AND q.items<>'[]' ORDER BY a.at, a.quiz_id, a.n").fetchall():
            items = json.loads(r["items"])
            if r["n"] < len(items):
                record(db, r["user_id"], items[r["n"]], bool(r["ok"]), r["at"])
    db.close()


def stream(grp: str) -> str:
    """Поток: группы одного направления и курса. ИВТб-1301-06-00 и ИВТб-1303-06-00 дают «ИВТб, 1 курс»."""
    m = re.match(r"([А-ЯЁа-яё]+)-(\d)", grp)
    return f"{m[1]}, {m[2]} курс" if m else grp


def season(at: float) -> tuple[int, str]:
    """Начало семестра и его название. Январская сессия относится к осени."""
    d = datetime.fromtimestamp(at, MSK)
    if 2 <= d.month <= 8:
        return int(datetime(d.year, 2, 1, tzinfo=MSK).timestamp()), f"весна {d.year}"
    year = d.year - (d.month == 1)
    return int(datetime(year, 9, 1, tzinfo=MSK).timestamp()), f"осень {year}"


def _fact(q: dict) -> str:
    """Что проверяет вопрос: предложение конспекта, на которое он опирается. Другая формулировка, повторная
    загрузка конспекта и новые вопросы нейросети по той же фразе дают тот же факт."""
    text = (q.get("quote") or f"{q['q']}|{q['options'][q['right']]}").lower().replace("ё", "е")
    return hashlib.sha256(" ".join(re.findall(r"\w+", text)).encode()).hexdigest()[:20]


def worth(db, uid: int, q: dict, at: int) -> dict:
    """Сколько даст верный ответ прямо сейчас, какая это попытка и почему не максимум."""
    midnight = int(datetime.fromtimestamp(at, MSK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    seen = db.execute("SELECT tries, points FROM rating_facts WHERE user_id=? AND fact=?", (uid, _fact(q))).fetchone()
    tries = seen["tries"] if seen else 0
    if seen and seen["points"]:
        return {"points": 0, "attempt": tries + 1, "why": "done"}
    if tries >= len(PAY):
        return {"points": 0, "attempt": tries + 1, "why": "spent"}
    topic = db.execute("SELECT COALESCE(SUM(points),0) s FROM rating_facts WHERE user_id=? AND material_id=? AND at>=?",
                       (uid, q["material_id"], season(at)[0])).fetchone()["s"]
    day = db.execute("SELECT COALESCE(SUM(points),0) s FROM rating_facts WHERE user_id=? AND at>=? AND at<?",
                     (uid, midnight, midnight + 86400)).fetchone()["s"]
    room = {"topic": PER_TOPIC - topic, "day": PER_DAY - day}
    points = max(0, min(PAY[tries], *room.values()))
    return {"points": points, "attempt": tries + 1, "why": "" if points else min(room, key=room.get)}


def record(db, uid: int, q: dict, ok: bool, at: int) -> int:
    """Записывает попытку и возвращает полученные баллы. Вызывать внутри tx."""
    points = worth(db, uid, q, at)["points"] if ok else 0
    db.execute("INSERT INTO rating_facts VALUES(?,?,?,1,?,?) ON CONFLICT(user_id, fact) DO UPDATE SET tries=tries+1,"
               " points=points+excluded.points, at=CASE WHEN excluded.points>0 THEN excluded.at ELSE at END,"
               " material_id=CASE WHEN excluded.points>0 THEN excluded.material_id ELSE material_id END",
               (uid, _fact(q), q["material_id"], points, at))
    return points


def people(db, u, scope: str) -> list[dict]:
    """Студенты группы или потока и их баллы за семестр."""
    real = u["space"] == "real"
    home = stream(u["grp"])
    inside = (lambda g: g == u["grp"]) if scope == "group" else (lambda g: stream(g) == home)
    rows = [dict(r) for r in db.execute(
        "SELECT u.id, u.name, u.grp, u.person, u.account, EXISTS(SELECT 1 FROM rating_names n WHERE n.user_id=u.id) named,"
        " (SELECT COALESCE(SUM(points),0) FROM rating_facts r WHERE r.user_id=u.id AND r.at>=?) points"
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
                r["points"] += DEMO.get(s["id"], 4 * (8 + int(hashlib.sha256(s["id"].encode()).hexdigest(), 16) % 36))
        for r in rows:
            r["named"] = True  # люди вымышлены
    return [r for r in rows if inside(r["grp"])]


@router.get("/rating")
def rating(scope: str = Query("group", pattern="^(group|stream)$"), u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] != "student" or chats.only_admin(u):
        raise HTTPException(403, "Рейтинг видят только студенты")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    out = {"scope": scope, "grp": u["grp"], "stream": stream(u["grp"]), "season": season(time.time())[1], "demo": u["space"] != "real",
           "pay": PAY, "per_topic": PER_TOPIC, "per_day": PER_DAY, "locked": not chats.confirmed(u), "rows": [], "total": 0, "me": None,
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
