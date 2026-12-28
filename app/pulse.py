"""«Пульс пары»: анонимные вопросы преподавателю по конкретной паре.

Преподаватель не видит, кто спросил, и имя не отдаёт ни один адрес. Автор хранится только ради ограничения числа вопросов
и чтобы показать ему ответ. Группа видит вопрос после ответа преподавателя, это и есть модерация.
"""
import time
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import auth, chats, schedule, univer
from .db import connect, get_db, tx

router = APIRouter(prefix="/api/pulse")
PER_LESSON, PER_DAY, OPEN_DAYS, KEEP = 3, 10, 7, 60 * 86400
SCHEMA = """
-- Преподаватель в одно время ведёт одну пару, поэтому день, время, предмет и он сам определяют её вместе со всем потоком.
-- state: new ждёт ответа, answered с ответом, hidden скрыт преподавателем. seen: автор прочитал ответ
CREATE TABLE IF NOT EXISTS pulse(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL, subject TEXT NOT NULL, teacher TEXT NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, text TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'new', seen INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS pulse_lesson ON pulse(space, day, start);
CREATE INDEX IF NOT EXISTS pulse_teacher ON pulse(space, teacher, state);
"""


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.execute("DELETE FROM pulse WHERE created_at<?", (int(time.time()) - KEEP,))
    db.close()


class Question(BaseModel):
    day: date
    start: str = Field(max_length=5)
    subject: str = Field(max_length=200)
    sub: int = Field(0, ge=0, le=9)
    text: str = Field(max_length=300)


class Answer(BaseModel):
    answer: str = Field("", max_length=1000)
    hide: bool = False


def whose(u) -> str:
    """Имя преподавателя так, как оно записано в расписании."""
    return univer.initials(u["person"] if u["space"] == "real" else u["name"])


def lesson(u, day: date, start: str, subject: str, sub: int) -> dict:
    """Пара из расписания группы этого студента."""
    try:
        found = univer.assign(u, schedule.for_group(u["grp"], day)["lessons"])
    except LookupError as e:
        raise HTTPException(503, "Расписание сейчас недоступно, попробуйте позже") from e
    x = next((v for v in found if (v["date"], v["start"], v["subject"], v["sub"]) == (day.isoformat(), start, subject, sub)), None)
    if not x or not x["teacher"]:
        raise HTTPException(404, "У этой пары в расписании нет преподавателя")
    return x


def student(u) -> None:
    if u["role"] == "teacher" or chats.only_admin(u):
        raise HTTPException(403, "Вопросы задают студенты")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")


def row(r, u) -> dict:
    return {k: r[k] for k in ("id", "day", "start", "subject", "text", "answer", "state")} | {"mine": r["user_id"] == u["id"] and u["role"] != "teacher"}


@router.get("")
def of_lesson(day: date, start: str = Query(max_length=5), subject: str = Query(max_length=200), sub: int = 0, u=Depends(auth.current_user), db=Depends(get_db)):
    """Студенту: его вопросы и чужие с ответом. Преподавателю: все, что он не скрыл."""
    if u["role"] == "teacher":
        found = db.execute("SELECT * FROM pulse WHERE space=? AND day=? AND start=? AND teacher=? AND state<>'hidden' ORDER BY id",
                           (u["space"], day.isoformat(), start, whose(u))).fetchall()
        return {"items": [row(r, u) for r in found], "refusal": ""}
    student(u)
    x = lesson(u, day, start, subject, sub)
    found = db.execute("SELECT * FROM pulse WHERE space=? AND day=? AND start=? AND subject=? AND teacher=? AND (state='answered' OR user_id=?) ORDER BY id",
                       (u["space"], day.isoformat(), start, subject, univer.initials(x["teacher"]), u["id"])).fetchall()
    return {"items": [row(r, u) for r in found], "refusal": refusal(db, u, day, start)}


def refusal(db, u, day: date, start: str) -> str:
    """Почему сейчас нельзя спросить. Пусто: можно."""
    if not chats.confirmed(u):
        return "Вопросы задают студенты, вошедшие учёткой ВятГУ"
    if day < schedule.today() - timedelta(days=OPEN_DAYS):
        return "Вопрос можно задать в течение недели после пары"
    mine = db.execute("SELECT COUNT(*) FILTER (WHERE day=? AND start=?), COUNT(*) FILTER (WHERE created_at>?) FROM pulse WHERE user_id=?",
                      (day.isoformat(), start, int(time.time()) - 86400, u["id"])).fetchone()
    return "По одной паре можно задать три вопроса" if mine[0] >= PER_LESSON else "За сутки можно задать десять вопросов" if mine[1] >= PER_DAY else ""


@router.post("")
def ask(x: Question, u=Depends(auth.current_user), db=Depends(get_db)):
    student(u)
    text = " ".join(x.text.split())
    if len(text) < 5:
        raise HTTPException(400, "Напишите вопрос")
    found = lesson(u, x.day, x.start, x.subject, x.sub)
    with tx(db):
        if no := refusal(db, u, x.day, x.start):
            raise HTTPException(429, no)
        if db.execute("SELECT 1 FROM pulse WHERE user_id=? AND day=? AND start=? AND text=?", (u["id"], x.day.isoformat(), x.start, text)).fetchone():
            raise HTTPException(409, "Этот вопрос вы уже задали")
        db.execute("INSERT INTO pulse(space,day,start,subject,teacher,user_id,text,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (u["space"], x.day.isoformat(), x.start, x.subject, univer.initials(found["teacher"]), u["id"], text, int(time.time())))
    return {}


@router.get("/new")
def fresh(u=Depends(auth.current_user), db=Depends(get_db)):
    """На «Сегодня»: преподавателю вопросы без ответа, студенту новые ответы на его вопросы."""
    if u["role"] == "teacher":
        found = db.execute("SELECT * FROM pulse WHERE space=? AND teacher=? AND state='new' ORDER BY id LIMIT 100", (u["space"], whose(u))).fetchall()
    else:
        found = db.execute("SELECT * FROM pulse WHERE user_id=? AND state='answered' AND seen=0 ORDER BY id LIMIT 20", (u["id"],)).fetchall()
    return [row(r, u) for r in found]


@router.post("/{qid}")
def answer(qid: int, x: Answer, u=Depends(auth.current_user), db=Depends(get_db)):
    text = x.answer.strip()
    if u["role"] != "teacher":
        raise HTTPException(403, "Отвечает преподаватель, который ведёт пару")
    if not x.hide and len(text) < 2:
        raise HTTPException(400, "Напишите ответ")
    if not db.execute("UPDATE pulse SET state=?, answer=?, seen=0 WHERE id=? AND space=? AND teacher=?",
                      ("hidden" if x.hide else "answered", "" if x.hide else text, qid, u["space"], whose(u))).rowcount:
        raise HTTPException(404, "Вопрос не найден")
    return {}


@router.post("/{qid}/seen")
def seen(qid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    db.execute("UPDATE pulse SET seen=1 WHERE id=? AND user_id=?", (qid, u["id"]))
    return {}
