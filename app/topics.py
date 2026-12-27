"""Темы занятий. Тема привязана к паре из расписания и в её начале появляется на графе у всей группы.

Источников два: преподаватель вписывает тему в приложении или она приходит из Moodle (moodle.py).
Каждый студент получает свою копию темы, поэтому дописывает в неё собственный конспект.
"""
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

from . import config, schedule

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
    if title != old["title"]:  # собственный конспект студента не переименовываем: отвязываем, новая тема придёт отдельно
        db.execute("DELETE FROM topic_copies WHERE topic_id=? AND material_id IN (SELECT id FROM materials WHERE kind<>'lecture')", (old["id"],))
    # название, которое студент поменял сам, не трогаем
    db.execute("UPDATE materials SET title=? WHERE title=? AND id IN (SELECT material_id FROM topic_copies WHERE topic_id=?)",
               (title, old["title"], old["id"]))


def attach(db, space: str, grp: str, lesson: dict, text: str) -> None:
    """Лекция преподавателя к теме пары. Кто уже написал свой конспект, у того он и остаётся. Вызывать внутри tx."""
    row = db.execute(f"SELECT id, body FROM topics WHERE {KEY}", key(space, grp, lesson)).fetchone()
    db.execute("UPDATE topics SET body=? WHERE id=?", (text, row["id"]))
    db.execute("UPDATE materials SET body=?, ai_questions='[]' WHERE kind='lecture' AND body IN ('', ?)"
               " AND id IN (SELECT material_id FROM topic_copies WHERE topic_id=?)", (text, row["body"], row["id"]))


def remove(db, space: str, grp: str, lesson: dict) -> None:
    """Убирает тему. Копии, в которые студенты уже что-то записали, остаются у них. Вызывать внутри tx."""
    row = db.execute(f"SELECT id, body FROM topics WHERE {KEY}", key(space, grp, lesson)).fetchone()
    if row:
        db.execute("DELETE FROM materials WHERE body IN ('', ?) AND kind='lecture' AND id IN (SELECT material_id FROM topic_copies WHERE topic_id=?)",
                   (row["body"], row["id"]))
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


def _copy(db, u, subject: str, title: str, at: int, text: str = "") -> int:
    """Заготовка темы на графе, пустая или с лекцией преподавателя. Если у студента уже есть такая тема или свой конспект по ней, берём их, а не заводим вторую."""
    old = db.execute("SELECT m.id FROM shelf s JOIN materials m ON m.id=s.material_id WHERE s.user_id=? AND (m.kind='lecture' OR m.owner_id=s.user_id)"
                     " AND m.subject=? AND m.title=? ORDER BY m.body='', m.id", (u["id"], subject, title)).fetchone()
    if old:
        if text:
            db.execute("UPDATE materials SET body=? WHERE id=? AND kind='lecture' AND body='' AND owner_id=?", (text, old["id"], u["id"]))
        return old["id"]
    mid = db.execute("INSERT INTO materials(owner_id,code,subject,title,kind,body,created_at) VALUES(?,?,?,?,?,?,?)",
                     (u["id"], secrets.token_urlsafe(12), subject, title, "lecture", text, at)).lastrowid
    db.execute("INSERT INTO shelf VALUES(?,?,?)", (u["id"], mid, int(time.time())))
    return mid


def own_count(db, uid: int) -> int:
    """Сколько материалов у студента, не считая тем, которые пришли из истории Moodle."""
    return db.execute("SELECT COUNT(*) c FROM shelf s WHERE user_id=? AND NOT EXISTS"
                      " (SELECT 1 FROM moodle_copies c WHERE c.user_id=s.user_id AND c.material_id=s.material_id)", (uid,)).fetchone()["c"]


def deliver(db, u, limit: int) -> None:
    """Кладёт начавшиеся темы на граф. Удалённая студентом тема не возвращается. Вызывать внутри tx."""
    for t in waiting(db, u)[:max(0, limit - own_count(db, u["id"]))]:
        db.execute("INSERT INTO topic_copies VALUES(?,?,?)", (u["id"], t["id"], _copy(db, u, t["subject"], t["title"], t["start_at"], t["body"])))


def put_history(db, grp: str, course: int, item: str, subject: str, title: str, term: str, order: int, wide: bool) -> None:
    """Тема из курса Moodle. Переименованную в Moodle меняем и у студентов. Вызывать внутри tx."""
    old = db.execute("SELECT * FROM moodle_topics WHERE grp=? AND course_id=? AND item=?", (grp, course, item)).fetchone()
    if not old:
        db.execute("INSERT INTO moodle_topics(grp,course_id,item,subject,title,term,ord,wide) VALUES(?,?,?,?,?,?,?,?)",
                   (grp, course, item, subject, title, term, order, wide))
        return
    db.execute("UPDATE moodle_topics SET subject=?, title=?, term=?, ord=?, wide=MAX(wide,?) WHERE id=?", (subject, title, term, order, wide, old["id"]))
    if old["subject"] != subject:
        db.execute("UPDATE materials SET subject=? WHERE subject=? AND id IN (SELECT material_id FROM moodle_copies WHERE topic_id=?)",
                   (subject, old["subject"], old["id"]))
    if old["title"] != title:
        db.execute("UPDATE materials SET title=? WHERE title=? AND id IN (SELECT material_id FROM moodle_copies WHERE topic_id=?)",
                   (title, old["title"], old["id"]))


def forget_history(db, grp: str, course: int, keep: list[str]) -> None:
    """Убирает темы, которых в курсе больше нет или которые оказались не лекциями. Вызывать внутри tx.

    Остаётся всё, к чему студент уже прикасался: конспект, ответы, отмеченные связи, тема пары, копия у другого.
    """
    gone = [r["id"] for r in db.execute("SELECT id, item FROM moodle_topics WHERE grp=? AND course_id=?", (grp, course))
            if r["item"] not in keep]
    for i in gone:
        db.execute("""DELETE FROM materials WHERE body='' AND kind='lecture'
            AND id IN (SELECT material_id FROM moodle_copies WHERE topic_id=?)
            AND NOT EXISTS (SELECT 1 FROM moodle_copies k WHERE k.material_id=materials.id AND k.topic_id<>?)
            AND NOT EXISTS (SELECT 1 FROM topic_copies k WHERE k.material_id=materials.id)
            AND NOT EXISTS (SELECT 1 FROM answers k WHERE k.material_id=materials.id)
            AND NOT EXISTS (SELECT 1 FROM link_marks k WHERE materials.id IN (k.a, k.b))
            AND NOT EXISTS (SELECT 1 FROM shelf k WHERE k.material_id=materials.id AND k.user_id<>materials.owner_id)""", (i, i))
        db.execute("DELETE FROM moodle_topics WHERE id=?", (i,))


def history_waiting(db, u) -> list:
    if u["space"] != "real" or not u["grp"] or u["role"] != "student":
        return []
    owner = bool(u["account"]) and u["account"] == config.VYATSU_LOGIN.lower()
    return db.execute("SELECT * FROM moodle_topics t WHERE grp=? AND (wide OR ?) AND NOT EXISTS"
                      " (SELECT 1 FROM moodle_copies c WHERE c.topic_id=t.id AND c.user_id=?) ORDER BY ord",
                      (u["grp"], owner, u["id"])).fetchall()


def deliver_history(db, u) -> None:
    """Вызывать внутри tx."""
    for t in history_waiting(db, u):
        db.execute("INSERT INTO moodle_copies VALUES(?,?,?)", (u["id"], t["id"], _copy(db, u, t["subject"], t["title"], t["ord"])))


def titles(db, space: str, grp: str) -> dict[tuple, dict]:
    return {(t["day"], t["start"], t["subject"], t["sub"]): {"title": t["title"], "source": t["source"], "start_at": t["start_at"], "file": bool(t["body"])}
            for t in db.execute("SELECT * FROM topics WHERE space=? AND grp=?", (space, grp))}
