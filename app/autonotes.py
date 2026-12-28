"""Конспекты нейросетью по всем темам одного семестра Moodle. Включает команда scripts/all_notes.py, работает само приложение.

Берём только темы семестра из MOODLE_TERM на графе владельца учётки Moodle и только пустые: написанное людьми не трогаем.
Есть в курсе файл лекции, конспект делается по нему. Нет файла, пишем черновик по названию темы и так его и подписываем.
Каждая готовая тема сразу сохраняется, поэтому после перезапуска работа продолжается с места остановки.
"""
import hashlib
import json
import logging
import time

from . import ai, config, llm, moodle, topics
from .db import connect, tx

log = logging.getLogger("autonotes")
KEY = "autonotes"
TRIES = 3
SCHEMA = """
-- Что сделала нейросеть. made: отпечаток её текста, по нему видно, правил ли его потом человек
CREATE TABLE IF NOT EXISTS auto_notes(
  material_id INTEGER PRIMARY KEY REFERENCES materials ON DELETE CASCADE, kind TEXT NOT NULL DEFAULT '',
  made TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0, why TEXT NOT NULL DEFAULT '');
"""
_fails = 0  # неудачи подряд: чем их больше, тем дольше ждём


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.close()


def _print(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def remember(db, mid: int, kind: str, body: str) -> None:
    db.execute("INSERT OR REPLACE INTO auto_notes(material_id,kind,made) VALUES(?,?,?)", (mid, kind, _print(body)))


def mark(db, m) -> str:
    """Подпись к конспекту. lecture: по лекции, title: только по названию темы, edited: по названию, но потом правил человек."""
    r = db.execute("SELECT kind, made FROM auto_notes WHERE material_id=? AND kind<>''", (m["id"],)).fetchone()
    if not r or not m["body"]:
        return ""
    return r["kind"] if r["made"] == _print(m["body"]) else "edited" if r["kind"] == "title" else ""


# ---------- включение ----------
def state(db) -> dict:
    row = db.execute("SELECT value FROM cache WHERE key=?", (KEY,)).fetchone()
    return json.loads(row["value"]) if row else {"on": False, "titles": True, "text": "ещё не запускали"}


def save(db, **changes) -> None:
    now = state(db)
    if now | changes != now:
        db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", (KEY, json.dumps(now | changes, ensure_ascii=False), int(time.time())))


def term() -> str:
    """Семестр. Без него не работаем: тем за все годы сотни, а нужны они за один."""
    want = moodle.target()
    return " ".join(map(str, want)) if want else ""


def owner(db):
    return db.execute("SELECT * FROM users WHERE space='real' AND account=? AND account<>''", (config.VYATSU_LOGIN.lower(),)).fetchone()


_FROM = """ FROM moodle_topics t JOIN moodle_copies k ON k.topic_id=t.id AND k.user_id=:uid JOIN materials m ON m.id=k.material_id AND m.owner_id=:uid
 JOIN shelf s ON s.material_id=m.id AND s.user_id=:uid LEFT JOIN auto_notes a ON a.material_id=m.id WHERE t.grp=:grp AND t.term=:term """


def _who(u) -> dict:
    return {"uid": u["id"], "grp": config.MOODLE_GROUP, "term": term()}


def pending(db, u) -> list:
    return db.execute("SELECT m.id, m.title, m.subject, t.course_id, t.item, COALESCE(a.tries,0) tries" + _FROM +
                      f"AND m.body='' AND COALESCE(a.tries,0)<{TRIES} GROUP BY m.id ORDER BY tries, t.ord, m.id", _who(u)).fetchall()


def report(db) -> dict:
    """Сколько тем готово и что осталось, для команды."""
    u = owner(db)
    out = {**state(db), "term": term(), "owner": bool(u), "total": 0, "lecture": 0, "title": 0, "people": 0, "left": 0, "failed": [],
           "used": db.execute("SELECT COUNT(*) c FROM ai_use WHERE user_id=0 AND at>?", (int(time.time()) - 86400,)).fetchone()["c"]}
    if not u or not term():
        return out
    out["left"] = len(pending(db, u))
    for r in db.execute("SELECT m.id, m.title, m.subject, m.body<>'' ready, COALESCE(a.kind,'') kind, COALESCE(a.why,'') why, COALESCE(a.tries,0) tries" + _FROM + "GROUP BY m.id", _who(u)):
        out["total"] += 1
        if r["ready"]:
            out[r["kind"] or "people"] += 1
        elif r["tries"] >= TRIES:
            out["failed"].append(f"{r['subject']}: {r['title']}. {r['why']}")
    # темы, которые ещё не легли на граф: он наполняется, когда его открывают или когда начнётся работа
    if u["grp"] == config.MOODLE_GROUP:
        new = sum(t["term"] == term() for t in topics.history_waiting(db, u))
        out["total"] += new
        out["left"] += new
    return out


# ---------- работа ----------
def _request(db, make):
    """Запрос к модели. В лимиты студентов не входит, у него свой."""
    row = db.execute("INSERT INTO ai_use(user_id,demo,at) VALUES(0,0,?)", (int(time.time()),)).lastrowid
    try:
        return make()
    except llm.Trouble:
        db.execute("DELETE FROM ai_use WHERE id=?", (row,))
        raise


def _calm() -> None:
    """Пропускаем вперёд живых людей: ждём, пока освободятся очередь и минутный лимит ключа."""
    while llm.crowded():
        time.sleep(2)


def _make(db, u, t, titles: bool) -> tuple[str, str, str]:
    """(вид, конспект, полный текст лекции)."""
    names = ai.names(db, u)
    try:
        text = moodle.lecture(t["course_id"], t["item"])
    except moodle.NoLecture as e:
        if e.later or not titles:
            raise
        _calm()
        return "title", _request(db, lambda: llm.draft(t["subject"], t["title"], names)), ""
    out = []
    for part in llm.parts(text)[:llm.MAX_PARTS]:
        _calm()
        out.append(_request(db, lambda p=part: llm.digest(t["title"], p, names)))
    return "lecture", "\n\n".join(out), text


def step() -> float:
    """Одна тема. Возвращает, через сколько секунд приходить за следующей."""
    global _fails
    db = connect()
    try:
        s = state(db)
        if not s["on"]:
            return 10
        u = owner(db)
        problem = ("нейросеть не подключена, на сервере нет ключа" if not llm.enabled() else "Moodle не подключён" if not moodle.enabled()
                   else "не указан семестр: впишите MOODLE_TERM в .env и перезапустите" if not term()
                   else "владелец учётки Moodle ещё не входил в приложение" if not u else "")
        if problem:
            save(db, text="Ждём: " + problem)
            return 30
        if topics.history_waiting(db, u):
            with tx(db):
                topics.deliver_history(db, u)
        db.execute("DELETE FROM ai_use WHERE at<?", (int(time.time()) - 86400,))
        todo = pending(db, u)
        if not todo:
            if moodle.history_state()["state"] == "ok":
                save(db, on=False, text="Готово, пустых тем не осталось")
            else:
                save(db, text="Ждём, когда загрузятся темы из Moodle")
            return 10
        if db.execute("SELECT COUNT(*) c FROM ai_use WHERE user_id=0").fetchone()["c"] >= config.LLM_NOTES_DAILY:
            save(db, text=f"Суточный запас {config.LLM_NOTES_DAILY} запросов израсходован, продолжим, когда он вернётся")
            return 300
        t = todo[0]
        save(db, text=f"Делаем: {t['subject']}: {t['title']}")
        try:
            kind, note, lecture = _make(db, u, t, s["titles"])
            if len(note) < 40:
                raise llm.Trouble("Конспект вышел пустым")
        except (moodle.NoLecture, llm.Trouble) as e:
            final = isinstance(e, moodle.NoLecture) and not e.later or isinstance(e, llm.Unknown)
            db.execute("INSERT INTO auto_notes(material_id,tries,why) VALUES(?,?,?) ON CONFLICT(material_id) DO UPDATE SET tries=tries+excluded.tries, why=excluded.why",
                       (t["id"], TRIES if final else 1, str(e)))
            _fails = 0 if final else _fails + 1
            return min(600, 15 * 2 ** _fails) if _fails else 1
        _fails = 0
        with tx(db):
            # пока модель думала, человек мог написать своё или удалить тему
            if db.execute("UPDATE materials SET body=?, versions=?, ai_questions='[]' WHERE id=? AND body=''",
                          (note, json.dumps([lecture] if lecture else [], ensure_ascii=False), t["id"])).rowcount:
                remember(db, t["id"], kind, note)
        return 1
    finally:
        db.close()
