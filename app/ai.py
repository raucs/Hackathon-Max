"""Что студент может попросить у нейросети: вопросы по конспекту, конспект в порядок, поиск по справочнику.

Наружу текст уходит только после согласия и только свой. Сама работа с моделью в llm.py.
"""
import json
import threading
import time
from contextlib import contextmanager

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, config, extract, llm
from .db import connect, get_db, tx

router = APIRouter(prefix="/api/ai")
DIRECTORY = json.loads((config.ROOT / "app" / "directory.json").read_text(encoding="utf-8"))
_active: set[int] = set()
_lock = threading.Lock()


def consent(u) -> str:
    """yes, no или пусто, если ещё не спрашивали либо сервис с тех пор сменился."""
    return "yes" if u["ai"] == llm.label() else "no" if u["ai"] == "no" else ""


def names(db, u) -> list[str]:
    """Имена, которые нельзя отправлять: своё и однокурсников, известных приложению."""
    return [u["name"], *(r["name"] for r in db.execute(
        "SELECT name FROM users WHERE space=? AND grp=? AND grp<>'' LIMIT 200", (u["space"], u["grp"])))]


@contextmanager
def request(db, u, background: bool = False):
    """Согласие, лимиты и один запрос на человека за раз. Неудачный запрос из лимита возвращается."""
    if not llm.enabled():
        raise HTTPException(503, "Нейросеть не подключена")
    if consent(u) != "yes":
        raise HTTPException(403, "Сначала разрешите отправку текста нейросети")
    demo = int(u["space"] != "real")
    if not background:
        with _lock:
            if u["id"] in _active:
                raise HTTPException(429, "Нейросеть ещё отвечает на ваш прошлый запрос")
            _active.add(u["id"])
    try:
        with tx(db):
            day = int(time.time()) - 86400
            db.execute("DELETE FROM ai_use WHERE at<?", (day,))
            mine, common, shown = db.execute("SELECT COALESCE(SUM(user_id=?),0), COUNT(*), COALESCE(SUM(demo),0) FROM ai_use WHERE user_id<>0", (u["id"],)).fetchone()
            if mine >= config.LLM_PER_USER:
                raise HTTPException(429, f"За сутки можно {config.LLM_PER_USER} запросов к нейросети, вы их использовали")
            if common >= config.LLM_DAILY or demo and shown >= config.LLM_DAILY // 2:
                raise HTTPException(429, "Общий суточный запас запросов к нейросети закончился")
            row = db.execute("INSERT INTO ai_use(user_id,demo,at) VALUES(?,?,?)", (u["id"], demo, int(time.time()))).lastrowid
        try:
            yield
        except llm.Trouble as e:
            db.execute("DELETE FROM ai_use WHERE id=?", (row,))
            raise HTTPException(503, str(e)) from e
    finally:
        if not background:
            with _lock:
                _active.discard(u["id"])


def own(db, u, mid: int):
    m = db.execute("SELECT m.* FROM materials m JOIN shelf s ON s.material_id=m.id AND s.user_id=m.owner_id WHERE m.id=? AND m.owner_id=?", (mid, u["id"])).fetchone()
    if not m:
        raise HTTPException(404, "Нейросети можно отправить только свой конспект")
    if not m["body"]:
        raise HTTPException(409, "Сначала напишите конспект")
    return m


def replace_body(db, m, body: str) -> None:
    """Новый текст конспекта, а прежний откладывается, чтобы его можно было вернуть. Вызывать внутри tx."""
    if body == m["body"]:
        return
    old = [*json.loads(m["versions"]), *([m["body"]] if m["body"] else [])]
    old = old[:1] + old[1:][-4:]  # самый первый текст студента храним всегда
    db.execute("UPDATE materials SET body=?, versions=?, ai_questions='[]' WHERE id=?", (body, json.dumps(old, ensure_ascii=False), m["id"]))


def save_questions(db, m, found: list[dict]) -> None:
    # пока модель думала, текст могли изменить: цитаты от прежнего текста не годятся
    db.execute("UPDATE materials SET ai_questions=? WHERE id=? AND body=?", (json.dumps(found, ensure_ascii=False), m["id"], m["body"]))


def later(jobs: BackgroundTasks, u, ids: list[int]) -> None:
    """Вопросы к написанному конспекту в фоне. Загруженные файлы сами не уходят: их автором может быть преподаватель."""
    if llm.enabled() and consent(u) == "yes":
        jobs.add_task(job, u["id"], ids)


def job(uid: int, ids: list[int]) -> None:
    db = connect()
    try:
        for mid in ids:
            u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            m = db.execute("SELECT * FROM materials WHERE id=? AND owner_id=?", (mid, uid)).fetchone()
            if not u or not m or not m["body"]:
                continue
            try:
                with request(db, u, background=True):
                    found = llm.questions(m["title"], m["body"], names(db, u))
            except HTTPException: # лимит: вопросы можно попросить кнопкой
                return
            if found:
                save_questions(db, m, found)
    finally:
        db.close()


class Consent(BaseModel):
    ok: bool


class Body(BaseModel):
    body: str = Field(min_length=40, max_length=extract.MAX_TEXT)


class Question(BaseModel):
    q: str = Field(min_length=3, max_length=300)


@router.post("/consent")
def set_consent(x: Consent, u=Depends(auth.current_user), db=Depends(get_db)):
    db.execute("UPDATE users SET ai=? WHERE id=?", (llm.label() if x.ok else "no", u["id"]))
    return {}


@router.get("/queue")
def queue(u=Depends(auth.current_user)):
    return {"ahead": max(0, llm.waiting() - llm.PROVIDERS[llm.provider()]["threads"] + 1)}


@router.post("/materials/{mid}/questions")
def questions(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    m = own(db, u, mid)
    with request(db, u):
        # вопросы уже есть, значит просят новые; если ни один не прошёл проверку, пробуем ещё раз
        for fresh in (m["ai_questions"] != "[]", True):
            found = llm.checked(llm.raw_questions(m["title"], m["body"], names(db, u), fresh=fresh), m["body"])
            if found:
                break
        if not found:
            raise llm.Trouble("Нейросеть не нашла в тексте, о чём спросить. Допишите определения и выводы")
    save_questions(db, m, found)
    return {"count": len(found)}


@router.post("/materials/{mid}/tidy")
def tidy(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    """Предложение. В базе ничего не меняется, пока студент сам не нажмёт «Заменить»."""
    m = own(db, u, mid)
    with request(db, u):
        return llm.tidy(m["title"], m["body"], names(db, u))


@router.post("/materials/{mid}/apply")
def apply(mid: int, x: Body, jobs: BackgroundTasks, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        replace_body(db, own(db, u, mid), x.body)
    later(jobs, u, [mid])
    return {}


@router.post("/materials/{mid}/restore")
def restore(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        old = json.loads(own(db, u, mid)["versions"])
        if not old:
            raise HTTPException(409, "Прежнего текста нет")
        db.execute("UPDATE materials SET body=?, versions=?, ai_questions='[]' WHERE id=?", (old[-1], json.dumps(old[:-1], ensure_ascii=False), mid))
    return {}


@router.post("/directory")
def directory(x: Question, u=Depends(auth.current_user), db=Depends(get_db)):
    with request(db, u):
        return llm.find(x.q, DIRECTORY, names(db, u))
