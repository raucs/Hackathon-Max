"""Темы занятий. Тема привязана к паре из расписания и в её начале появляется на графе у всей группы.

Источников два: преподаватель вписывает тему в приложении или она приходит из Moodle (moodle.py).
Каждый студент получает свою копию темы, поэтому дописывает в неё собственный конспект.
"""
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from . import schedule

MSK = timezone(timedelta(hours=3))
KEY = "space=? AND grp=? AND day=? AND start=? AND subject=? AND sub=?"


def moment(day: str, clock: str) -> int:
    return int(datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=MSK).timestamp())


def key(space: str, grp: str, x: dict) -> tuple:
    return space, grp, x["date"], x["start"], x["subject"], x["sub"]


def put(db, space: str, grp: str, lesson: dict, title: str, source: str, at_once: bool = False) -> None:
    """Ставит или меняет тему. at_once открывает её сразу, не дожидаясь начала пары. Вызывать внутри tx."""
    k = key(space, grp, lesson)
    begin, end = moment(lesson["date"], lesson["start"]), moment(lesson["date"], lesson["end"])
    old = db.execute(f"SELECT * FROM topics WHERE {KEY}", k).fetchone()
    start_at = min(begin, int(time.time()) if at_once else begin, old["start_at"] if old else begin)
    end_at = start_at + end - begin
    if not old:
        db.execute("INSERT INTO topics(space,grp,day,start,subject,sub,title,source,start_at,end_at)"
                   " VALUES(?,?,?,?,?,?,?,?,?,?)", (*k, title, source, start_at, end_at))
        return
    db.execute("UPDATE topics SET title=?, source=?, start_at=?, end_at=? WHERE id=?",
               (title, source, start_at, end_at, old["id"]))
    # название, которое студент поменял сам, не трогаем
    db.execute("UPDATE materials SET title=? WHERE title=? AND id IN (SELECT material_id FROM topic_copies WHERE topic_id=?)",
               (title, old["title"], old["id"]))


def remove(db, space: str, grp: str, lesson: dict) -> None:
    """Убирает тему. Копии, в которые студенты уже что-то записали, остаются у них. Вызывать внутри tx."""
    row = db.execute(f"SELECT id FROM topics WHERE {KEY}", key(space, grp, lesson)).fetchone()
    if row:
        db.execute("DELETE FROM materials WHERE body='' AND id IN (SELECT material_id FROM topic_copies WHERE topic_id=?)",
                   (row["id"],))
        db.execute("DELETE FROM topics WHERE id=?", (row["id"],))


def waiting(db, u) -> list:
    """Темы, которые уже начались, но ещё не попали на граф этого человека."""
    if not u["grp"]:
        return []
    subs = json.loads(u["subs"])
    rows = db.execute("SELECT * FROM topics t WHERE space=? AND grp=? AND start_at<=? AND NOT EXISTS"
                      " (SELECT 1 FROM topic_copies c WHERE c.topic_id=t.id AND c.user_id=?) ORDER BY start_at",
                      (u["space"], u["grp"], int(time.time()), u["id"])).fetchall()
    return [t for t in rows if schedule.is_mine(t, u["subgroup"], subs)]


def deliver(db, u, limit: int) -> None:
    """Кладёт начавшиеся темы на граф. Удалённая студентом тема не возвращается. Вызывать внутри tx."""
    have = db.execute("SELECT COUNT(*) c FROM shelf WHERE user_id=?", (u["id"],)).fetchone()["c"]
    for t in waiting(db, u)[:max(0, limit - have)]:
        mid = db.execute("INSERT INTO materials(owner_id,code,subject,title,kind,body,created_at) VALUES(?,?,?,?,?,?,?)",
                         (u["id"], secrets.token_urlsafe(12), t["subject"], t["title"], "lecture", "", t["start_at"])).lastrowid
        db.execute("INSERT INTO shelf VALUES(?,?,?)", (u["id"], mid, int(time.time())))
        db.execute("INSERT INTO topic_copies VALUES(?,?,?)", (u["id"], t["id"], mid))


def titles(db, space: str, grp: str) -> dict[tuple, dict]:
    return {(t["day"], t["start"], t["subject"], t["sub"]): {"title": t["title"], "source": t["source"], "start_at": t["start_at"]}
            for t in db.execute("SELECT * FROM topics WHERE space=? AND grp=?", (space, grp))}
