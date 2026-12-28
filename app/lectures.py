"""Конспект лекции: текст берём из файлов курса в Moodle или из самого материала, нейросеть делает из него конспект.

Работа идёт в фоне: скачивание и несколько запросов к модели дольше, чем телефон держит соединение.
Полный текст лекции остаётся прежней версией конспекта, его возвращает кнопка «Вернуть прежний текст».
"""
import logging
import threading
import time

from fastapi import APIRouter, Depends, HTTPException

from . import ai, auth, autonotes, llm, moodle
from .db import connect, get_db, tx

log = logging.getLogger("lectures")
router = APIRouter(prefix="/api/lectures")
KEEP = 3600  # сколько секунд помним, чем закончилось
_jobs: dict[tuple[int, int], dict] = {}
_lock = threading.Lock()
_loading = threading.Semaphore(2)  # разбор больших PDF занимает память


def source(db, uid: int, mid: int):
    """Тема Moodle, из которой появился материал."""
    return db.execute("SELECT t.course_id, t.item FROM moodle_copies k JOIN moodle_topics t ON t.id=k.topic_id"
                      " WHERE k.user_id=? AND k.material_id=? ORDER BY t.id DESC LIMIT 1", (uid, mid)).fetchone() if moodle.enabled() else None


def _material(db, uid: int, mid: int):
    m = db.execute("SELECT m.* FROM materials m JOIN shelf s ON s.material_id=m.id AND s.user_id=m.owner_id WHERE m.id=? AND m.owner_id=?", (mid, uid)).fetchone()
    if not m:
        raise HTTPException(404, "Конспект можно сделать только в своём материале")
    return m


def _swap(db, uid: int, mid: int, old: str, new: str) -> None:
    with tx(db):
        m = _material(db, uid, mid)
        if m["body"] != old:
            raise HTTPException(409, "Пока готовился конспект, текст изменили. Ваш текст оставили как есть")
        ai.replace_body(db, m, new)


def _work(uid: int, mid: int, say) -> str:
    db = connect()
    try:
        m = _material(db, uid, mid)
        text, came = m["body"], ""
        if not text:
            say("Скачиваю лекцию из Moodle")
            t = source(db, uid, mid)
            if not t:
                raise HTTPException(409, "Эта тема не из Moodle. Загрузите файл лекции сами")
            with _loading:
                text = moodle.lecture(t["course_id"], t["item"], m["title"])
            _swap(db, uid, mid, "", text)
            came = "Текст лекции загружен. "
        u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if came and (not llm.enabled() or ai.consent(u) != "yes"):
            return came.strip()
        pieces, out = llm.parts(text), []
        used = pieces[:llm.MAX_PARTS]
        try:
            for i, part in enumerate(used, 1):
                say(f"Нейросеть делает конспект, часть {i} из {len(used)}" if len(used) > 1 else "Нейросеть делает конспект")
                with ai.request(db, u, background=True):
                    out.append(llm.digest(m["title"], part, ai.names(db, u)))
        except HTTPException as e:
            raise HTTPException(e.status_code, f"{came}Конспект не получился: {e.detail}") from e
        _swap(db, uid, mid, text, "\n\n".join(out))
        if came:
            autonotes.remember(db, mid, "lecture", "\n\n".join(out))
            autonotes.share_all(db)
        return "Конспект готов" + (f". Лекция длинная, взяли первые {llm.MAX_PARTS * llm.PART // 1000} тысяч знаков" if len(pieces) > len(used) else ", полный текст можно вернуть")
    finally:
        db.close()


def _run(key: tuple[int, int]) -> None:
    say = lambda text, state="work": _jobs.__setitem__(key, {"state": state, "text": text, "at": time.time()})  # noqa: E731
    try:
        say(_work(*key, say), "done")
    except (HTTPException, moodle.NoLecture) as e:
        say(str(getattr(e, "detail", e)), "error")
    except Exception:
        log.exception("конспект лекции не сделан")
        say("На сервере случилась ошибка, конспект не сделан", "error")


@router.post("/{mid}")
def start(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    m = _material(db, u["id"], mid)
    if m["body"] and not llm.enabled():
        raise HTTPException(503, "Нейросеть не подключена")
    if m["body"] and ai.consent(u) != "yes":
        raise HTTPException(403, "Сначала разрешите отправку текста нейросети")
    if not m["body"] and not source(db, u["id"], mid):
        raise HTTPException(409, "Эта тема не из Moodle. Загрузите файл лекции сами")
    key = (u["id"], mid)
    with _lock:
        for k in [k for k, x in _jobs.items() if x["state"] != "work" and x["at"] < time.time() - KEEP]:
            del _jobs[k]
        if _jobs.get(key, {}).get("state") == "work":
            return {}  # уже делаем: окно просто покажет, как идёт
        if any(k[0] == u["id"] and x["state"] == "work" for k, x in _jobs.items()):
            raise HTTPException(429, "Сейчас готовится конспект другой темы, дождитесь его")
        _jobs[key] = {"state": "work", "text": "Начинаю", "at": time.time()}
    threading.Thread(target=_run, args=(key,), daemon=True).start()
    return {}


@router.get("/{mid}")
def progress(mid: int, u=Depends(auth.current_user)):
    x = _jobs.get((u["id"], mid))
    return {"state": x["state"], "text": x["text"]} if x else {"state": "error", "text": "Сервер перезапускался, начните ещё раз"}
