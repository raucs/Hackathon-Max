"""Конспекты нейросетью по всем темам одного семестра Moodle. Включает команда scripts/all_notes.py, работает само приложение.

Берём только темы семестра из MOODLE_TERM на графе владельца учётки Moodle и только пустые: написанное людьми не трогаем.
Есть в курсе файл лекции, конспект делается по нему. Нет файла, пишем черновик по названию темы и так его и подписываем.
Каждая готовая тема сразу сохраняется, поэтому после перезапуска работа продолжается с места остановки.
"""
import hashlib
import json
import logging
import re
import secrets
import time
from collections import Counter

from . import ai, config, demo, llm, moodle, topics
from .db import connect, tx

log = logging.getLogger("autonotes")
KEY = "autonotes"
TRIES = 3
MANY = 3  # столько лекций предмета хватает, чтобы убрать в демо написанные нами примеры
SCHEMA = """
-- Что сделала нейросеть. made: отпечаток её текста, по нему видно, правил ли его потом человек
CREATE TABLE IF NOT EXISTS auto_notes(
  material_id INTEGER PRIMARY KEY REFERENCES materials ON DELETE CASCADE, kind TEXT NOT NULL DEFAULT '',
  made TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0, why TEXT NOT NULL DEFAULT '');
"""
SHORT = 1900  # короче этого конспект лекции выходит перечнем заголовков, в демо такой не показываем
_STUDY = re.compile(r"##.*(вопросы для самоконтроля|контрольные вопросы|литература|список источников)", re.I)
_SERVICE = re.compile(r"\bпособи|для обсуждения|страниц", re.I)
PAUSE = 120  # Moodle сбоит часто, но ненадолго: дольше двух минут не ждём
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
    """Подпись к конспекту. lecture: по лекции, title: только по названию темы, edited: по названию, но потом правил человек, demo: по лекции, копия в демо."""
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
    rows = db.execute("SELECT m.id, m.title, m.subject, m.body, t.course_id, t.item, COALESCE(a.tries,0) tries" + _FROM +
                      f"AND (m.body='' OR a.kind='title') AND COALESCE(a.tries,0)<{TRIES} GROUP BY m.id ORDER BY t.ord, m.id", _who(u)).fetchall()
    redo = state(db).get("redo")  # черновики по названию меняем на лекции только по команде --redo и только не тронутые людьми
    rows = [r for r in rows if not r["body"] or redo and mark(db, r) == "title"]
    # по одной теме из каждого предмета по кругу: иначе последние предметы ждали бы, пока закончатся первые
    seen, turn = Counter(), {}
    for r in rows:
        turn[r["id"]] = seen[r["subject"]]
        seen[r["subject"]] += 1
    return sorted(rows, key=lambda r: (r["tries"], turn[r["id"]]))


def report(db) -> dict:
    """Сколько тем готово и что осталось, для команды."""
    u = owner(db)
    out = {**state(db), "term": term(), "owner": bool(u), "total": 0, "lecture": 0, "title": 0, "people": 0, "left": 0, "failed": [],
           "used": db.execute("SELECT COUNT(*) c FROM ai_use WHERE user_id=0 AND at>?", (int(time.time()) - 86400,)).fetchone()["c"]}
    if not u or not term():
        return out
    out["left"] = len(pending(db, u))
    out["drafts"] = []
    for r in db.execute("SELECT m.id, m.title, m.subject, m.body<>'' ready, COALESCE(a.kind,'') kind, COALESCE(a.why,'') why, COALESCE(a.tries,0) tries" + _FROM + "GROUP BY m.id", _who(u)):
        out["total"] += 1
        if r["ready"]:
            out[r["kind"] or "people"] += 1
            if r["kind"] == "title" and r["why"]:
                out["drafts"].append(f"{r['subject']}: {r['title']}. {r['why']}")
        elif r["tries"] >= TRIES:
            out["failed"].append(f"{r['subject']}: {r['title']}. {r['why']}")
    # темы, которые ещё не легли на граф: он наполняется, когда его открывают или когда начнётся работа
    if u["grp"] == config.MOODLE_GROUP:
        new = sum(t["term"] == term() for t in topics.history_waiting(db, u))
        out["total"] += new
        out["left"] += new
    return out


# ---------- демо ----------
def in_demo(db) -> bool:
    """Демо связано с Moodle, пока его не отвязали командой scripts/demo_lectures.py --off."""
    return state(db).get("demo", True)


def _public(text: str, names: list[str]) -> str:
    """Демо видят посторонние, поэтому строки с фамилиями, почтой, телефонами и шифрами групп выбрасываем."""
    mask = llm.Mask(names)
    return "\n".join(line for line in text.split("\n") if mask.hide(line) == line).strip()


def _core(text: str) -> str:
    """Без списков литературы, вопросов для самопроверки и отсылок к пособиям: к содержанию лекции они не относятся."""
    parts = [p for p in re.split(r"\n(?=## )", text) if not _STUDY.match(p.strip())]
    return "\n".join(line for line in "\n".join(parts).split("\n") if not _SERVICE.search(line)).strip()


def lectures(db) -> list[tuple[str, str, str]]:
    """Готовые конспекты по лекциям семестра в том виде, в каком их можно показать в демо. Черновики и текст людей не берём."""
    u, out = owner(db), []
    if not u or not term():
        return out
    names = [n.split()[0] for n in ai.names(db, u) if n.strip()]  # только фамилии: имя «Андрей» бывает и в лекции по истории
    subjects = {s.lower(): s for s in demo.COURSES}
    for m in db.execute("SELECT m.*" + _FROM + "AND a.kind='lecture' GROUP BY m.id ORDER BY t.ord, m.id", _who(u)).fetchall():
        body = _core(_public(m["body"], names)) if mark(db, m) == "lecture" else ""
        if len(body) >= SHORT and _public(m["title"], names):
            title = re.sub(r"\s(в|вв|г|гг)$", r"\g<0>.", m["title"])  # «в XIII в»: точку в конце названия срезала загрузка
            out.append((subjects.get(m["subject"].lower(), m["subject"]), title, body))
    return out


def settle(db, space: str) -> None:
    """Решает для новой комнаты, какие предметы идут по лекциям Moodle. Потом не меняется, иначе темы пар прыгали бы на глазах у гостей."""
    found: dict[str, list[str]] = {}
    for subject, title, _ in lectures(db) if in_demo(db) else []:
        found.setdefault(subject, []).append(title)
    found = {s: t for s, t in found.items() if len(t) >= MANY and s != demo.SHOW}
    db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", ("lectures:" + space, json.dumps(found, ensure_ascii=False), int(time.time())))


def counts(db, u) -> list[dict]:
    """Сколько на графе гостя лекций из Moodle, по предметам, больше всего первыми."""
    if u["space"] == "real":
        return []
    return [dict(r) for r in db.execute("SELECT m.subject, COUNT(*) n FROM materials m JOIN auto_notes a ON a.material_id=m.id JOIN shelf s ON s.material_id=m.id AND s.user_id=?"
                                       " WHERE a.kind='demo' GROUP BY m.subject ORDER BY n DESC, m.subject", (u["id"],))]


def share(db, uid: int, ready: list | None = None) -> int:
    """Кладёт конспекты на граф студента из демо. Повторный вызов добавляет только новые."""
    if not in_demo(db):
        return 0
    have = {(r["subject"].lower(), r["title"].lower()) for r in db.execute("SELECT subject, title FROM materials WHERE owner_id=?", (uid,))}
    added, now = 0, int(time.time())
    for subject, title, body in lectures(db) if ready is None else ready:
        if (subject.lower(), title.lower()) in have:
            continue
        have.add((subject.lower(), title.lower()))
        mid = db.execute("INSERT INTO materials(owner_id,code,subject,title,kind,body,created_at) VALUES(?,?,?,?,'note',?,?)",
                         (uid, secrets.token_urlsafe(12), subject, title, body, now)).lastrowid
        db.execute("INSERT INTO shelf VALUES(?,?,?)", (uid, mid, now))
        remember(db, mid, "demo", body)
        demo.seed_answers(db, uid, mid, title)
        added += 1
    return added


def share_all(db) -> int:
    """Всем, кто уже сидит в демо: заново входить не нужно. Кто войдёт позже, получит при входе."""
    ready = lectures(db) if in_demo(db) else []
    if not ready:
        return 0
    with tx(db):
        return sum(share(db, r["id"], ready) for r in db.execute(
            "SELECT id FROM users WHERE space<>'real' AND role='student' AND EXISTS(SELECT 1 FROM shelf WHERE user_id=users.id)").fetchall())


def unshare(db) -> int:
    save(db, demo=False)
    return db.execute("DELETE FROM materials WHERE id IN (SELECT a.material_id FROM auto_notes a JOIN materials m ON m.id=a.material_id"
                      " JOIN users u ON u.id=m.owner_id WHERE a.kind='demo' AND u.space<>'real')").rowcount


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
        text = moodle.lecture(t["course_id"], t["item"], t["title"])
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
                save(db, on=False, redo=False, text="Готово, больше взять нечего")
            else:
                save(db, text="Ждём, когда загрузятся темы из Moodle")
            return 10
        if db.execute("SELECT COUNT(*) c FROM ai_use WHERE user_id=0").fetchone()["c"] >= config.LLM_NOTES_DAILY:
            save(db, text=f"Суточный запас {config.LLM_NOTES_DAILY} запросов израсходован, продолжим, когда он вернётся")
            return 300
        t = todo[0]
        save(db, text=f"Делаем: {t['subject']}: {t['title']}")
        try:
            kind, note, lecture = _make(db, u, t, s["titles"] and not t["body"])
            if len(note) < 40:
                raise llm.Trouble("Конспект вышел пустым")
        except (moodle.NoLecture, llm.Trouble) as e:
            final = isinstance(e, moodle.NoLecture) and not e.later or isinstance(e, llm.Unknown)
            db.execute("INSERT INTO auto_notes(material_id,tries,why) VALUES(?,?,?) ON CONFLICT(material_id) DO UPDATE SET tries=tries+excluded.tries, why=excluded.why",
                       (t["id"], TRIES if final else 1, str(e)))
            _fails = 0 if final else _fails + 1
            return min(PAUSE, 15 * 2 ** _fails) if _fails else 1
        _fails = 0
        with tx(db):
            # пока модель думала, человек мог написать своё или удалить тему
            if db.execute("UPDATE materials SET body=?, versions=?, ai_questions='[]' WHERE id=? AND body=?",
                          (note, json.dumps([lecture] if lecture else [], ensure_ascii=False), t["id"], t["body"])).rowcount:
                remember(db, t["id"], kind, note)
        if kind == "lecture":
            share_all(db)
        return 1
    finally:
        db.close()
