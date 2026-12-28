"""Чаты учебных групп в MAX: справочник ссылок и кто их видит.

Сами чаты живут в MAX. Здесь только ссылка-приглашение и группа, к которой она относится.
Строка без группы это чат, куда добавили бота, но администратор ещё не сказал, чей он.
"""
import base64
import hashlib
import hmac
import re
import time
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import auth, config, schedule, univer
from .db import connect, get_db, tx

router = APIRouter(prefix="/api")
SCHEMA = """
CREATE TABLE IF NOT EXISTS group_chats(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL DEFAULT 'real', chat_id INTEGER UNIQUE,
  grp TEXT NOT NULL DEFAULT '', subgroup INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL DEFAULT '',
  link TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS group_chats_grp ON group_chats(space, grp);
"""
# wide: '' чат одной группы, 'faculty' факультета, 'dept' кафедры. who: название факультета или начала шифров групп


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    for column in ("wide", "who"):  # старая база
        if column not in {r["name"] for r in db.execute("PRAGMA table_info(group_chats)")}:
            db.execute(f"ALTER TABLE group_chats ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    db.close()


# ---------- права ----------
def is_admin(u) -> bool:
    if u["space"] != "real":
        return univer.is_admin(u["person"])
    if not u["account"]:
        return False
    return u["account"] in config.ADMIN_LOGINS or (auth.account_of(u) or {}).get("role") == "admin"


def only_admin(u) -> bool:
    """Чисто административная учётка: без пар, графа и очередей. Студент из команды с правами администратора сюда не входит."""
    return is_admin(u) and (u["space"] != "real" or (u["role"] == "student" and not u["grp"]))


def confirmed(u) -> bool:
    """Группа подтверждена, а не просто выбрана в списке: иначе ссылку на закрытый чат получит любой."""
    if u["space"] != "real" or is_admin(u):
        return True
    if u["role"] == "teacher":  # преподаватель подтверждён кодом или учёткой, но только для групп, где ведёт пары
        try:
            return any(univer.owns(u, x) for x in schedule.for_group(u["grp"])["lessons"])
        except LookupError:
            return False
    return bool(u["grp"]) and (auth.account_of(u) or {}).get("group") == u["grp"]


def for_user(db, u) -> tuple[list[dict], bool]:
    """Чаты группы этого человека и признак, что чат есть, но группа человека не подтверждена."""
    if not u["grp"]:
        return [], False
    rows = db.execute("SELECT * FROM group_chats WHERE space=? AND grp=? AND (subgroup=0 OR ?=0 OR subgroup=?)"
                      " ORDER BY subgroup, id", (u["space"], u["grp"], u["subgroup"], u["subgroup"])).fetchall()
    rows = [dict(r) for r in rows if r["link"] or u["space"] != "real"] + common(db, u)
    if not rows or confirmed(u):
        return rows, False
    return [], True


def common(db, u) -> list[dict]:
    """Общие чаты кафедры и факультета, к которым относится группа."""
    rows = [dict(r) for r in db.execute("SELECT * FROM group_chats WHERE space=? AND wide<>'' ORDER BY wide, title", (u["space"],)) if r["link"] or u["space"] != "real"]
    faculty = ""
    if any(r["wide"] == "faculty" for r in rows):
        try:
            faculty = schedule.faculties().get(u["grp"], "")
        except LookupError:
            pass  # сайт расписания молчит: чат факультета появится позже
    return [r for r in rows if (r["who"] == faculty if r["wide"] == "faculty" else any(_plain(u["grp"]).startswith(p) for p in ciphers(r["who"])))]


def ciphers(text: str) -> list[str]:
    return [p for p in (_plain(x) for x in re.split(r"[,;\s]+", text)) if p]


def label(r: dict) -> str:
    return r["title"] or ("Чат группы" if not r["subgroup"] else f"Чат, подгруппа {r['subgroup']}")


# ---------- группы и ссылки ----------
def clean_link(raw: str) -> str:
    """Только адреса MAX: по этой кнопке нажимает вся группа, чужой сайт сюда попасть не должен."""
    raw = raw.strip()
    try:
        url = urlsplit(raw if "://" in raw else "https://" + raw)
        ok = url.scheme == "https" and url.netloc.lower() in ("max.ru", "www.max.ru")
    except ValueError:
        ok = False
    if not ok or len(raw) > 500 or not re.fullmatch(r"/[\w./-]+", url.path):
        raise ValueError("нужна ссылка вида https://max.ru/join/…")
    return f"https://max.ru{url.path}"


def _plain(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def find_groups(text: str) -> list[str]:
    """Группы, шифр которых начинается с этого текста. «ивтб 1301» находит ИВТб-1301-06-00."""
    key = _plain(text)
    if len(key) < 4 or not any(ch.isdigit() for ch in key):
        return []
    names = sorted(schedule.index())
    exact = [n for n in names if _plain(n) == key]
    return exact or [n for n in names if _plain(n).startswith(key)]


def group_in(title: str) -> str:
    """Шифр группы внутри названия чата, если он там один."""
    found = {g for part in re.findall(r"[А-ЯЁа-яё]{2,8}[\s-]*\d{4}(?:-\d\d-\d\d)?", title) for g in find_groups(part)}
    return found.pop() if len(found) == 1 else ""


def one_group(text: str) -> str:
    found = find_groups(text)
    if len(found) != 1:
        raise ValueError(f"подходит несколько групп: {', '.join(found[:4])}" if found else "такой группы нет в расписании")
    return found[0]


def chat_code(grp: str) -> str:
    """Код, которым чат привязывает не администратор: подходит только к одной группе."""
    mac = hmac.new(config.BOT_TOKEN.encode(), b"chat:" + grp.encode(), hashlib.sha256).digest()
    return base64.b32encode(mac)[:10].decode()


def group_by_code(code: str) -> str:
    code = code.strip().upper().encode()
    if not config.BOT_TOKEN or len(code) != 10:
        return ""
    return next((g for g in schedule.index() if hmac.compare_digest(chat_code(g).encode(), code)), "")


def save(db, space: str, grp: str, link: str, subgroup: int = 0, title: str = "") -> None:
    """Одна ссылка одна строка: повторная загрузка того же списка ничего не удваивает."""
    old = db.execute("SELECT id FROM group_chats WHERE space=? AND link=?", (space, link)).fetchone()
    if old:
        db.execute("UPDATE group_chats SET wide='', who='', grp=?, subgroup=?, title=CASE WHEN ?='' THEN title ELSE ? END WHERE id=?",
                   (grp, subgroup, title, title, old["id"]))
    else:
        db.execute("INSERT INTO group_chats(space,grp,subgroup,title,link,created_at) VALUES(?,?,?,?,?,?)",
                   (space, grp, subgroup, title, link, int(time.time())))


def load(db, space: str, text: str) -> dict:
    """Строки «группа; ссылка; подгруппа; название». Последние две колонки можно не писать."""
    added, errors = 0, []
    rows = [r for r in text.lstrip("\ufeff").splitlines() if r.strip()]
    for n, row in enumerate(rows, 1):
        cells = [c.strip().strip('"') for c in re.split(r"[;\t]", row if re.search(r"[;\t]", row) else row.replace(",", ";"))]
        if n == 1 and not re.search(r"\d", row):
            continue  # заголовок таблицы
        cells += [""] * (4 - len(cells))
        try:
            sub = re.sub(r"\D", "", cells[2])
            save(db, space, one_group(cells[0]), clean_link(cells[1]), int(sub[:1] or 0), cells[3][:80])
            added += 1
        except ValueError as e:
            errors.append(f"Строка {n}: {e}")
    return {"added": added, "errors": errors[:20]}


# ---------- адреса API ----------
def admin(u=Depends(auth.current_user)):
    if not is_admin(u):
        raise HTTPException(403, "Это может только администратор")
    return u


class Lines(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


class Chat(BaseModel):
    grp: str = Field(max_length=40)
    link: str = Field("", max_length=500)
    subgroup: int = Field(0, ge=0, le=9)
    title: str = Field("", max_length=80)


@router.get("/chat")
def my_chats(u=Depends(auth.current_user), db=Depends(get_db)):
    rows, locked = for_user(db, u)
    return {"items": [{"id": r["id"], "title": label(r), "link": r["link"], "common": bool(r["wide"])} for r in rows], "locked": locked}


@router.get("/chats")
def all_chats(u=Depends(admin), db=Depends(get_db)):
    return [{**{k: r[k] for k in ("id", "grp", "subgroup", "title", "link", "wide", "who")}, "bot": r["chat_id"] is not None}
            for r in db.execute("SELECT * FROM group_chats WHERE space=? ORDER BY grp<>'', grp, subgroup, id", (u["space"],))]


@router.get("/chats/code")
def code_for(grp: str = Query(max_length=40), u=Depends(admin)):
    if u["space"] != "real" or not config.BOT_TOKEN:
        raise HTTPException(409, "Код работает только с настоящим ботом")
    try:
        name = one_group(grp)
    except ValueError as e:
        raise HTTPException(400, f"Группа: {e}") from e
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    return {"grp": name, "code": chat_code(name)}


@router.post("/chats")
def add_chats(x: Lines, u=Depends(admin), db=Depends(get_db)):
    try:
        schedule.index()
        with tx(db):
            return load(db, u["space"], x.text)
    except LookupError as e:
        raise HTTPException(503, str(e)) from e


class Common(BaseModel):
    wide: Literal["faculty", "dept"]
    who: str = Field(min_length=2, max_length=200)
    title: str = Field(min_length=3, max_length=80)
    link: str = Field("", max_length=500)


@router.get("/chats/faculties")
def faculty_names(_=Depends(admin)):
    try:
        return sorted(set(schedule.faculties().values()))
    except LookupError as e:
        raise HTTPException(503, str(e)) from e


@router.post("/chats/common")
def add_common(x: Common, cid: int = 0, u=Depends(admin), db=Depends(get_db)):
    """Чат кафедры или факультета. cid: уже известный чат, например тот, куда добавили бота."""
    who, title = " ".join(x.who.split()), x.title.strip()
    try:
        link = clean_link(x.link) if x.link.strip() or u["space"] == "real" else ""
        if x.wide == "faculty" and who not in schedule.faculties().values():
            raise ValueError("такого факультета нет в расписании")
        if x.wide == "dept":
            lost = [p for p in ciphers(who) if not any(_plain(g).startswith(p) for g in schedule.index())]
            if lost or not ciphers(who):
                raise ValueError(f"нет групп, шифр которых начинается с «{', '.join(lost)}»")
    except ValueError as e:
        raise HTTPException(400, str(e).capitalize()) from e
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    with tx(db):
        old = db.execute("SELECT id FROM group_chats WHERE space=? AND (id=? OR (link=? AND link<>'')) ORDER BY id<>?", (u["space"], cid, link, cid)).fetchone()
        if cid and (not old or old["id"] != cid):
            raise HTTPException(404, "Такого чата нет")
        if old:
            db.execute("UPDATE group_chats SET grp='', subgroup=0, wide=?, who=?, title=?, link=? WHERE id=?", (x.wide, who, title, link, old["id"]))
        else:
            db.execute("INSERT INTO group_chats(space,wide,who,title,link,created_at) VALUES(?,?,?,?,?,?)", (u["space"], x.wide, who, title, link, int(time.time())))
    return {}


@router.patch("/chats/{cid}")
def edit_chat(cid: int, x: Chat, u=Depends(admin), db=Depends(get_db)):
    try:
        grp, link = one_group(x.grp), clean_link(x.link) if x.link.strip() else ""
    except ValueError as e:
        raise HTTPException(400, str(e).capitalize()) from e
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    if not db.execute("UPDATE group_chats SET wide='', who='', grp=?, link=?, subgroup=?, title=? WHERE id=? AND space=?",
                      (grp, link, x.subgroup, x.title.strip(), cid, u["space"])).rowcount:
        raise HTTPException(404, "Такого чата нет")
    return {}


@router.delete("/chats/{cid}")
def delete_chat(cid: int, u=Depends(admin), db=Depends(get_db)):
    db.execute("DELETE FROM group_chats WHERE id=? AND space=?", (cid, u["space"]))
    return {}
