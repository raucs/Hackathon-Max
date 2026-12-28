"""Темы курсовых: преподаватель публикует список и срок, студенты отмечают до трёх тем по желанию.

Время выбора ни на что не влияет. Когда срок вышел, студентов расставляет тот же проверяемый жребий, что и очередь на защиту
(`queue.py`), и каждый по порядку получает первую свободную тему из своего списка. Кому не досталось, берёт свободную сам.
Свою тему студент предлагает преподавателю: одобренная закрепляется сразу и в жребии не участвует.
"""
import json
import secrets
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, chats, moodle, queue, topics, univer
from .db import connect, get_db, tx

router = APIRouter(prefix="/api/coursework")
WISHES = 3
SCHEMA = """
-- state: open выбирают, done темы распределены. number: число, названное вслух после срока
CREATE TABLE IF NOT EXISTS courseworks(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, space TEXT NOT NULL, host_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  teacher TEXT NOT NULL, subject TEXT NOT NULL, grps TEXT NOT NULL, until_at INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'open',
  secret TEXT NOT NULL, commitment TEXT NOT NULL, number TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
-- by_user: кто предложил. state: ok тема в списке, wait ждёт ответа преподавателя, no отклонена
CREATE TABLE IF NOT EXISTS coursework_topics(
  id INTEGER PRIMARY KEY, work_id INTEGER NOT NULL REFERENCES courseworks ON DELETE CASCADE, title TEXT NOT NULL,
  by_user INTEGER REFERENCES users ON DELETE CASCADE, state TEXT NOT NULL DEFAULT 'ok');
CREATE INDEX IF NOT EXISTS coursework_topics_work ON coursework_topics(work_id);
-- wishes: номера тем по желанию. topic_id: какая досталась. pos: место по жребию
CREATE TABLE IF NOT EXISTS coursework_people(
  work_id INTEGER NOT NULL REFERENCES courseworks ON DELETE CASCADE, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  ticket TEXT NOT NULL, wishes TEXT NOT NULL DEFAULT '[]', pos INTEGER NOT NULL DEFAULT 0,
  topic_id INTEGER REFERENCES coursework_topics ON DELETE SET NULL, PRIMARY KEY(work_id, user_id), UNIQUE(work_id, topic_id));
"""


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.close()


def now() -> int:
    return int(time.time())


class New(BaseModel):
    subject: str = Field(min_length=2, max_length=120)
    groups: list[str] = Field([], max_length=20)
    topics: list[str] = Field(min_length=1, max_length=100)
    day: date
    start: str = Field("18:00", pattern=r"^\d\d:\d\d$")


class Titles(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=100)


class Wishes(BaseModel):
    topics: list[int] = Field(max_length=WISHES)


class Title(BaseModel):
    title: str = Field(max_length=200)


class Answer(BaseModel):
    ok: bool


class Number(BaseModel):
    number: str = Field(pattern=r"^[0-9]{1,18}$")


class Pick(BaseModel):
    topic: int


def allocate(people: list[dict], taken: set[int]) -> dict[int, int]:
    """people уже по порядку жребия: user_id и wishes. Каждому первая свободная тема из его списка."""
    got, busy = {}, set(taken)
    for p in people:
        free = next((t for t in p["wishes"] if t not in busy), None)
        if free is not None:
            got[p["user_id"]] = free
            busy.add(free)
    return got


# ---------- доступ ----------
def groups_in(w) -> list[str]:
    return [g for g in w["grps"].split(",") if g]


def find(db, u, code: str, host=False):
    w = db.execute("SELECT * FROM courseworks WHERE code=? AND space=?", (code, u["space"])).fetchone()
    if not w or not (w["host_id"] == u["id"] or (u["role"] != "teacher" and u["grp"] in groups_in(w))):
        raise HTTPException(404, "Такого списка тем нет")
    if host and w["host_id"] != u["id"]:
        raise HTTPException(403, "Это делает преподаватель, который опубликовал темы")
    return w


def student(u) -> None:
    if u["role"] == "teacher" or chats.only_admin(u):
        raise HTTPException(403, "Темы курсовых выбирают студенты")
    if not chats.confirmed(u):
        raise HTTPException(403, "Выбирать тему можно после входа учёткой ВятГУ: иначе её займёт человек из чужой группы")


def opened(w) -> None:
    if w["state"] != "open" or w["until_at"] <= now():
        raise HTTPException(409, "Срок выбора уже вышел")


def clean(titles: list[str], had: set[str] = frozenset()) -> list[str]:
    out = {}
    for t in titles:
        t = " ".join(t.split())
        if len(t) > 200:
            raise HTTPException(400, f"Название длиннее 200 знаков: «{t[:40]}…»")
        if len(t) >= 3 and t.lower() not in had:
            out.setdefault(t.lower(), t)
    if not out:
        raise HTTPException(400, "Такие темы уже есть в списке" if had else "Напишите хотя бы одну тему, каждую с новой строки")
    return list(out.values())


def titles(db, wid: int) -> set[str]:
    return {r["title"].lower() for r in db.execute("SELECT title FROM coursework_topics WHERE work_id=? AND state<>'no'", (wid,))}


def person(db, wid: int, uid: int):
    db.execute("INSERT OR IGNORE INTO coursework_people(work_id,user_id,ticket) VALUES(?,?,?)", (wid, uid, secrets.token_hex(4)))
    return db.execute("SELECT * FROM coursework_people WHERE work_id=? AND user_id=?", (wid, uid)).fetchone()


def tell(db, w, text: str) -> None:
    """Студенты видят это на экране «Сегодня» как объявление преподавателя."""
    for grp in groups_in(w):
        db.execute("INSERT INTO notices(space,author_id,author,grp,text,created_at) VALUES(?,?,?,?,?,?)",
                   (w["space"], w["host_id"], w["teacher"], grp, text, now()))


def deadline(ts: int) -> str:
    at = time.gmtime(ts + 3 * 3600)
    return f"{at.tm_mday} {moodle.MONTHS[at.tm_mon - 1]}, {at.tm_hour:02}:{at.tm_min:02}"


# ---------- показ ----------
def brief(db, u, w) -> dict:
    mine = db.execute("SELECT p.*, t.title FROM coursework_people p LEFT JOIN coursework_topics t ON t.id=p.topic_id"
                      " WHERE p.work_id=? AND p.user_id=?", (w["id"], u["id"])).fetchone()
    count = lambda sql: db.execute(sql, (w["id"],)).fetchone()[0]  # noqa: E731
    return {**{k: w[k] for k in ("code", "teacher", "subject", "until_at", "commitment", "number")}, "groups": groups_in(w), "host": w["host_id"] == u["id"],
            "state": "closed" if w["state"] == "open" and w["until_at"] <= now() else w["state"],
            "topics_count": count("SELECT COUNT(*) FROM coursework_topics WHERE work_id=? AND state='ok'"),
            "people_count": count("SELECT COUNT(*) FROM coursework_people WHERE work_id=? AND (wishes<>'[]' OR topic_id IS NOT NULL)"),
            "waiting": count("SELECT COUNT(*) FROM coursework_topics WHERE work_id=? AND state='wait'") if w["host_id"] == u["id"] else 0,
            "wishes": json.loads(mine["wishes"]) if mine else [], "mine": mine and mine["topic_id"], "mine_title": mine and mine["title"]}


@router.get("")
def listing(u=Depends(auth.current_user), db=Depends(get_db)):
    if not u["grp"] and u["role"] != "teacher":
        return []
    rows = db.execute("SELECT * FROM courseworks WHERE space=? AND (host_id=? OR (?<>'teacher' AND instr(grps, ?)>0)) ORDER BY state DESC, id DESC LIMIT 50",
                      (u["space"], u["id"], u["role"], f",{u['grp']},")).fetchall()
    return [brief(db, u, w) for w in rows]


@router.get("/groups")
def allowed(u=Depends(auth.current_user)):
    return univer.groups_of(u) or [g for g in [u["grp"]] if g] if u["role"] == "teacher" else []


@router.get("/{code}")
def show(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    w = find(db, u, code)
    out, host, done = brief(db, u, w), w["host_id"] == u["id"], w["state"] == "done"
    people = db.execute("SELECT p.*, x.name, x.grp FROM coursework_people p JOIN users x ON x.id=p.user_id WHERE work_id=? ORDER BY p.pos, x.name", (w["id"],)).fetchall()
    owner = {p["topic_id"]: p for p in people if p["topic_id"]}
    first = [json.loads(p["wishes"])[0] for p in people if p["wishes"] != "[]"]
    out["topics"] = []
    for t in db.execute("SELECT t.*, x.name FROM coursework_topics t LEFT JOIN users x ON x.id=t.by_user WHERE work_id=? ORDER BY t.id", (w["id"],)):
        own = t["by_user"] == u["id"]
        if t["state"] != "ok" and not own and not (host and t["state"] == "wait"):
            continue
        who = owner.get(t["id"])
        out["topics"].append({"id": t["id"], "title": t["title"], "state": t["state"], "own": own, "by": t["name"] if host or own else "",
                              "taken": bool(who), "who": who["name"] if who and (done or host) else "", "me": bool(who and who["user_id"] == u["id"]),
                              "first": first.count(t["id"]) if host else 0})
    # до жребия чужой выбор студентам не показываем: угадывать, где меньше желающих, незачем
    out["entries"] = [{"name": p["name"], "grp": p["grp"], "me": p["user_id"] == u["id"], "ticket": p["ticket"], "drawn_pos": p["pos"], "prio": 0,
                       "wishes": json.loads(p["wishes"]), "topic": p["topic_id"]} for p in people if p["pos"] or p["topic_id"]] if done else []
    out["secret"] = w["secret"] if done else ""
    return out


# ---------- преподаватель ----------
@router.post("")
def publish(x: New, u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] != "teacher":
        raise HTTPException(403, "Темы курсовых публикует преподаватель")
    mine = allowed(u)
    grps = list(dict.fromkeys(x.groups)) or mine[:1]
    if not grps or not set(grps) <= set(mine):
        raise HTTPException(403, "Темы можно опубликовать только для своих групп")
    if not chats.confirmed(u):
        raise HTTPException(403, "По расписанию вы не ведёте пары в этой группе")
    try:
        until = topics.moment(x.day.isoformat(), x.start)
    except ValueError as e:
        raise HTTPException(400, "Укажите срок: дату и время") from e
    if not now() < until < now() + 180 * 86400:
        raise HTTPException(400, "Срок должен быть в будущем, не дальше полугода")
    names, subject = clean(x.topics), " ".join(x.subject.split())
    with tx(db):
        for w in db.execute("SELECT * FROM courseworks WHERE host_id=? AND subject=? AND state='open'", (u["id"], subject)):
            if set(groups_in(w)) & set(grps):
                raise HTTPException(409, "По этому предмету темы уже опубликованы. Добавьте новые в тот же список")
        code = create(db, u, subject, grps, names, until)
    return {"code": code}


def create(db, u, subject: str, grps: list[str], names: list[str], until: int) -> str:
    secret, commit = queue.new_secret()
    code = secrets.token_urlsafe(6)
    wid = db.execute("INSERT INTO courseworks(code,space,host_id,teacher,subject,grps,until_at,secret,commitment,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (code, u["space"], u["id"], u["name"], subject, f",{','.join(grps)},", until, secret, commit, now())).lastrowid
    db.executemany("INSERT INTO coursework_topics(work_id,title) VALUES(?,?)", [(wid, t) for t in names])
    tell(db, db.execute("SELECT * FROM courseworks WHERE id=?", (wid,)).fetchone(),
         f"Темы курсовых, {subject}. Отметьте до трёх тем до {deadline(until)}: «Справка», «Темы курсовых». Кто раньше выбрал, не важно.")
    return code


@router.post("/{code}/topics")
def add(code: str, x: Titles, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        w = find(db, u, code, host=True)
        had = titles(db, w["id"])
        names = clean(x.topics, had)
        if len(had) + len(names) > 200:
            raise HTTPException(409, "В списке может быть до 200 тем")
        db.executemany("INSERT INTO coursework_topics(work_id,title) VALUES(?,?)", [(w["id"], t) for t in names])
    return {"added": len(names)}


@router.delete("/{code}/topics/{tid}")
def drop(code: str, tid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    """Студент забирает своё предложение, преподаватель убирает тему, которую ещё никто не получил."""
    with tx(db):
        w = find(db, u, code)
        t = db.execute("SELECT * FROM coursework_topics WHERE id=? AND work_id=?", (tid, w["id"])).fetchone()
        if not t or not (w["host_id"] == u["id"] or (t["by_user"] == u["id"] and t["state"] != "ok")):
            raise HTTPException(404, "Темы нет в списке")
        if db.execute("SELECT 1 FROM coursework_people WHERE work_id=? AND topic_id=?", (w["id"], tid)).fetchone():
            raise HTTPException(409, "Эта тема уже закреплена за студентом")
        for p in db.execute("SELECT user_id, wishes FROM coursework_people WHERE work_id=?", (w["id"],)).fetchall():
            left = [i for i in json.loads(p["wishes"]) if i != tid]
            db.execute("UPDATE coursework_people SET wishes=? WHERE work_id=? AND user_id=?", (json.dumps(left), w["id"], p["user_id"]))
        db.execute("DELETE FROM coursework_topics WHERE id=?", (tid,))
    return {}


@router.post("/{code}/topics/{tid}")
def answer(code: str, tid: int, x: Answer, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        w = find(db, u, code, host=True)
        t = db.execute("SELECT * FROM coursework_topics WHERE id=? AND work_id=? AND state='wait'", (tid, w["id"])).fetchone()
        if not t:
            raise HTTPException(409, "На эту тему уже ответили")
        db.execute("UPDATE coursework_topics SET state=? WHERE id=?", ("ok" if x.ok else "no", tid))
        if x.ok:
            person(db, w["id"], t["by_user"])
            db.execute("UPDATE coursework_people SET topic_id=? WHERE work_id=? AND user_id=? AND topic_id IS NULL", (tid, w["id"], t["by_user"]))
    return {}


@router.post("/{code}/close")
def close(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        w = find(db, u, code, host=True)
        opened(w)
        db.execute("UPDATE courseworks SET until_at=? WHERE id=?", (now(), w["id"]))
    return {}


@router.post("/{code}/extend")
def extend(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        w = find(db, u, code, host=True)
        if w["state"] != "open":
            raise HTTPException(409, "Темы уже распределены")
        db.execute("UPDATE courseworks SET until_at=? WHERE id=?", (max(w["until_at"], now()) + 86400, w["id"]))
    return {}


@router.post("/{code}/draw")
def draw(code: str, x: Number, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        w = find(db, u, code, host=True)
        if w["state"] != "open":
            raise HTTPException(409, "Темы уже распределены")
        if w["until_at"] > now():
            raise HTTPException(409, "Сначала закройте выбор: пока он идёт, число называть нельзя")
        waiting = db.execute("SELECT COUNT(*) FROM coursework_topics WHERE work_id=? AND state='wait'", (w["id"],)).fetchone()[0]
        if waiting:
            raise HTTPException(409, f"Сначала ответьте на темы, которые предложили студенты: {waiting}")
        rows = db.execute("SELECT * FROM coursework_people WHERE work_id=?", (w["id"],)).fetchall()
        taken = {r["topic_id"] for r in rows if r["topic_id"]}
        people = [{"user_id": r["user_id"], "ticket": r["ticket"], "prio": 0, "wishes": json.loads(r["wishes"])} for r in rows if not r["topic_id"] and r["wishes"] != "[]"]
        if not people and not taken:
            raise HTTPException(409, "Темы ещё никто не выбрал. Продлите срок")
        order = queue.draw(people, w["secret"], x.number)
        got = allocate(order, taken)
        for pos, p in enumerate(order, 1):
            db.execute("UPDATE coursework_people SET pos=?, topic_id=? WHERE work_id=? AND user_id=?", (pos, got.get(p["user_id"]), w["id"], p["user_id"]))
        db.execute("UPDATE courseworks SET state='done', number=? WHERE id=?", (x.number, w["id"]))
        tell(db, w, f"Темы курсовых распределены, {w['subject']}. Посмотрите свою: «Справка», «Темы курсовых». Если темы нет, возьмите свободную.")
    return {}


@router.delete("/{code}")
def remove(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    db.execute("DELETE FROM courseworks WHERE id=?", (find(db, u, code, host=True)["id"],))
    return {}


# ---------- студент ----------
@router.post("/{code}/wishes")
def wish(code: str, x: Wishes, u=Depends(auth.current_user), db=Depends(get_db)):
    student(u)
    with tx(db):
        w = find(db, u, code)
        opened(w)
        ids = list(dict.fromkeys(x.topics))
        free = {r["id"] for r in db.execute("SELECT id FROM coursework_topics WHERE work_id=? AND state='ok' AND id NOT IN"
                                            " (SELECT topic_id FROM coursework_people WHERE work_id=? AND topic_id IS NOT NULL)", (w["id"], w["id"]))}
        if not set(ids) <= free:
            raise HTTPException(409, "Одной из тем уже нет в списке, отметьте другую")
        if person(db, w["id"], u["id"])["topic_id"]:
            raise HTTPException(409, "За вами уже закреплена тема")
        db.execute("UPDATE coursework_people SET wishes=? WHERE work_id=? AND user_id=?", (json.dumps(ids), w["id"], u["id"]))
    return {}


@router.post("/{code}/propose")
def propose(code: str, x: Title, u=Depends(auth.current_user), db=Depends(get_db)):
    student(u)
    with tx(db):
        w = find(db, u, code)
        if w["state"] == "open":
            opened(w)  # после жребия свою тему может предложить тот, кому не досталось
        if person(db, w["id"], u["id"])["topic_id"]:
            raise HTTPException(409, "За вами уже закреплена тема")
        if db.execute("SELECT 1 FROM coursework_topics WHERE work_id=? AND by_user=? AND state='wait'", (w["id"], u["id"])).fetchone():
            raise HTTPException(409, "Преподаватель ещё не ответил на прошлую тему")
        if db.execute("SELECT COUNT(*) FROM coursework_topics WHERE work_id=? AND by_user=?", (w["id"], u["id"])).fetchone()[0] >= 10:
            raise HTTPException(429, "Вы предложили уже десять тем, выберите из списка")
        title = clean([x.title], titles(db, w["id"]))[0]
        db.execute("INSERT INTO coursework_topics(work_id,title,by_user,state) VALUES(?,?,?,'wait')", (w["id"], title, u["id"]))
    return {}


@router.post("/{code}/take")
def take(code: str, x: Pick, u=Depends(auth.current_user), db=Depends(get_db)):
    """После жребия свободную тему берут сразу."""
    student(u)
    with tx(db):
        w = find(db, u, code)
        if w["state"] != "done":
            raise HTTPException(409, "Темы ещё не распределены")
        if person(db, w["id"], u["id"])["topic_id"]:
            raise HTTPException(409, "За вами уже закреплена тема")
        if not db.execute("SELECT 1 FROM coursework_topics WHERE id=? AND work_id=? AND state='ok'", (x.topic, w["id"])).fetchone():
            raise HTTPException(404, "Темы нет в списке")
        if db.execute("SELECT 1 FROM coursework_people WHERE work_id=? AND topic_id=?", (w["id"], x.topic)).fetchone():
            raise HTTPException(409, "Эту тему только что взяли, выберите другую")
        db.execute("UPDATE coursework_people SET topic_id=? WHERE work_id=? AND user_id=?", (x.topic, w["id"], u["id"]))
        db.execute("DELETE FROM coursework_topics WHERE work_id=? AND by_user=? AND state='wait'", (w["id"], u["id"]))
    return {}


def seed(db, space: str, host: str, subject: str, grps: list[str], names: list[str], wishes: dict[str, list[int]], own: tuple[str, str]) -> None:
    """Демо: темы опубликованы, несколько студентов уже выбрали, один предложил свою."""
    uid = lambda pid: (db.execute("SELECT * FROM users WHERE space=? AND person=?", (space, pid)).fetchone() or {"id": None})  # noqa: E731
    code = create(db, uid(host), subject, grps, names, topics.moment(date.fromtimestamp(now() + 2 * 86400).isoformat(), "18:00"))
    wid = db.execute("SELECT id FROM courseworks WHERE code=?", (code,)).fetchone()["id"]
    ids = [r["id"] for r in db.execute("SELECT id FROM coursework_topics WHERE work_id=? ORDER BY id", (wid,))]
    for pid, picks in wishes.items():
        if user := uid(pid)["id"]:
            person(db, wid, user)
            db.execute("UPDATE coursework_people SET wishes=? WHERE work_id=? AND user_id=?", (json.dumps([ids[i] for i in picks]), wid, user))
    if user := uid(own[0])["id"]:
        db.execute("INSERT INTO coursework_topics(work_id,title,by_user,state) VALUES(?,?,?,'wait')", (wid, own[1], user))
