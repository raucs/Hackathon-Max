"""Сроки сдачи: преподаватель ставит срок группам, студент видит ближайшие и сам отмечает, что сдал.

Отметка «Сдал» личная: преподавателю она не заменяет ведомость, он видит только, сколько человек отметились.
"""
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, chats, coursework, topics
from .db import connect, get_db, tx

router = APIRouter(prefix="/api/deadlines")
KEEP = 14 * 86400  # столько просроченный срок ещё виден
SCHEMA = """
CREATE TABLE IF NOT EXISTS deadlines(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, host_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, teacher TEXT NOT NULL,
  grps TEXT NOT NULL, subject TEXT NOT NULL, title TEXT NOT NULL, until_at INTEGER NOT NULL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS deadlines_space ON deadlines(space, until_at);
CREATE TABLE IF NOT EXISTS deadline_done(
  deadline_id INTEGER NOT NULL REFERENCES deadlines ON DELETE CASCADE, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY(deadline_id, user_id));
"""


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.close()


class New(BaseModel):
    subject: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=3, max_length=200)
    groups: list[str] = Field(min_length=1, max_length=20)
    day: date
    start: str = Field("23:59", pattern=r"^\d\d:\d\d$")


class Done(BaseModel):
    done: bool


@router.get("")
def listing(u=Depends(auth.current_user), db=Depends(get_db)):
    """Студенту сроки его группы, преподавателю те, что поставил он."""
    if u["role"] != "teacher" and not u["grp"]:
        return []
    rows = db.execute("SELECT d.*, (SELECT COUNT(*) FROM deadline_done x WHERE x.deadline_id=d.id) n,"
                      " EXISTS(SELECT 1 FROM deadline_done x WHERE x.deadline_id=d.id AND x.user_id=?) done FROM deadlines d"
                      " WHERE space=? AND until_at>? AND (host_id=? OR (?<>'teacher' AND instr(grps, ?)>0)) ORDER BY until_at LIMIT 100",
                      (u["id"], u["space"], int(time.time()) - KEEP, u["id"], u["role"], f",{u['grp']},")).fetchall()
    return [{**{k: r[k] for k in ("id", "teacher", "subject", "title", "until_at")}, "groups": coursework.groups_in(r), "done": bool(r["done"]),
             "late": r["until_at"] < time.time(), "host": r["host_id"] == u["id"], "count": r["n"] if r["host_id"] == u["id"] else 0} for r in rows]


@router.post("")
def add(x: New, u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] != "teacher":
        raise HTTPException(403, "Срок сдачи ставит преподаватель")
    if not set(x.groups) <= set(coursework.allowed(u)) or not chats.confirmed(u):
        raise HTTPException(403, "Срок можно поставить только своим группам")
    try:
        until = topics.moment(x.day.isoformat(), x.start)
    except ValueError as e:
        raise HTTPException(400, "Укажите дату и время") from e
    if not time.time() < until < time.time() + 365 * 86400:
        raise HTTPException(400, "Срок должен быть в будущем, не дальше года")
    title, subject, grps = " ".join(x.title.split()), " ".join(x.subject.split()), f",{','.join(dict.fromkeys(x.groups))},"
    if len(title) < 3:
        raise HTTPException(400, "Напишите, что сдать")
    with tx(db):
        if db.execute("SELECT 1 FROM deadlines WHERE host_id=? AND subject=? AND title=? AND grps=? AND until_at=?", (u["id"], subject, title, grps, until)).fetchone():
            raise HTTPException(409, "Такой срок уже поставлен")
        if db.execute("SELECT COUNT(*) FROM deadlines WHERE host_id=? AND until_at>?", (u["id"], int(time.time()))).fetchone()[0] >= 100:
            raise HTTPException(409, "У вас уже сто сроков, удалите лишние")
        db.execute("INSERT INTO deadlines(space,host_id,teacher,grps,subject,title,until_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (u["space"], u["id"], u["name"], grps, subject, title, until, int(time.time())))
    return {}


@router.post("/{did}")
def mark(did: int, x: Done, u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] == "teacher" or did not in [r["id"] for r in listing(u, db)]:
        raise HTTPException(404, "Срок не найден")
    if x.done:
        db.execute("INSERT OR IGNORE INTO deadline_done VALUES(?,?)", (did, u["id"]))
    else:
        db.execute("DELETE FROM deadline_done WHERE deadline_id=? AND user_id=?", (did, u["id"]))
    return {}


@router.delete("/{did}")
def remove(did: int, u=Depends(auth.current_user), db=Depends(get_db)):
    if not db.execute("DELETE FROM deadlines WHERE id=? AND host_id=? AND space=?", (did, u["id"], u["space"])).rowcount:
        raise HTTPException(404, "Срок не найден")
    return {}


def seed(db, space: str, host: str, rows: list[tuple]) -> None:
    u = db.execute("SELECT id, name FROM users WHERE space=? AND person=?", (space, host)).fetchone()
    for grps, subject, title, days in rows:
        until = topics.moment(date.fromtimestamp(time.time() + days * 86400).isoformat(), "23:59")
        db.execute("INSERT INTO deadlines(space,host_id,teacher,grps,subject,title,until_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (space, u["id"], u["name"], f",{','.join(grps)},", subject, title, until, int(time.time())))
