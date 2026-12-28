"""Сообщения администратора сразу всем группам: «Moodle не работает», «Moodle снова работает».

Живут внутри приложения. Бот их по чатам не рассылает: пункт 1.5 требований MAX запрещает массовые сообщения без договора.
В демо сообщение видно только в своей комнате.
"""
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, chats, univer
from .db import connect, get_db, prepared, tx

router = APIRouter(prefix="/api")
KEEP = 14 * 86400  # старше двух недель не показываем
PER_DAY = 30
DEMO_FRESH = 900  # в демо чужая проба пропадает сама: сообщение всем не должно встречать следующего гостя
SCHEMA = """
-- about: о какой системе речь, новое сообщение о ней сменяет прежнее. state: down не работает, up снова работает, info просто новость
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, space TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  about TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'info', text TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS alerts_space ON alerts(space, created_at);
CREATE TABLE IF NOT EXISTS alert_reads(
  alert_id INTEGER NOT NULL REFERENCES alerts ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, PRIMARY KEY(alert_id, user_id));
"""


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.close()


class Alert(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    about: str = Field("", max_length=40)
    state: Literal["down", "up", "info"] = "info"


@router.get("/alerts")
def alerts(u=Depends(auth.current_user), db=Depends(get_db)):
    """Новые сверху. actual: о той же системе ничего новее не писали."""
    admin, seen, out = chats.is_admin(u), set(), []
    first = prepared(db, u["space"], "alerts") if u["space"] != "real" else 0
    for r in db.execute("SELECT a.*, (SELECT COUNT(*) FROM alert_reads r WHERE r.alert_id=a.id) seen,"
                        " EXISTS(SELECT 1 FROM alert_reads r WHERE r.alert_id=a.id AND r.user_id=?) done"
                        " FROM alerts a WHERE space=? AND created_at>? ORDER BY id DESC LIMIT 50", (u["id"], u["space"], int(time.time()) - KEEP)):
        old = u["space"] != "real" and r["id"] > first and time.time() - r["created_at"] > DEMO_FRESH
        if old and not admin:
            continue
        out.append({k: r[k] for k in ("id", "about", "state", "text", "created_at")}
                   | {"actual": r["about"] not in seen and not old, "read": bool(r["done"]), "seen": r["seen"] if admin else 0})
        if r["about"]:
            seen.add(r["about"])
    return out


@router.get("/alerts/groups")
def groups(u=Depends(chats.admin), db=Depends(get_db)):
    """Кто получит: в демо все группы комнаты, иначе группы, из которых уже кто-то вошёл."""
    if u["space"] != "real":
        return univer.groups()
    return [r["grp"] for r in db.execute("SELECT DISTINCT grp FROM users WHERE space='real' AND grp<>'' ORDER BY grp")]


@router.post("/alerts")
def send(x: Alert, u=Depends(chats.admin), db=Depends(get_db)):
    text = x.text.strip()
    if len(text) < 3:
        raise HTTPException(400, "Напишите текст сообщения")
    with tx(db):
        today = db.execute("SELECT text, created_at FROM alerts WHERE space=? AND created_at>? ORDER BY id DESC", (u["space"], int(time.time()) - 86400)).fetchall()
        if len(today) >= PER_DAY:
            raise HTTPException(429, f"За сутки уже {PER_DAY} сообщений всем, продолжите завтра")
        if today and today[0]["text"] == text and time.time() - today[0]["created_at"] < 60:
            raise HTTPException(409, "Это сообщение только что отправлено")
        db.execute("INSERT INTO alerts(space,author_id,about,state,text,created_at) VALUES(?,?,?,?,?,?)",
                   (u["space"], u["id"], x.about.strip(), x.state, text, int(time.time())))
    return {}


@router.post("/alerts/{aid}/read")
def read(aid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    if not db.execute("SELECT 1 FROM alerts WHERE id=? AND space=?", (aid, u["space"])).fetchone():
        raise HTTPException(404, "Сообщение не найдено")
    db.execute("INSERT OR IGNORE INTO alert_reads VALUES(?,?)", (aid, u["id"]))
    return {}


@router.delete("/alerts/{aid}")
def remove(aid: int, u=Depends(chats.admin), db=Depends(get_db)):
    db.execute("DELETE FROM alerts WHERE id=? AND space=?", (aid, u["space"]))
    return {}
