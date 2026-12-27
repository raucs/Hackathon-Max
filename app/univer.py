"""Кто есть кто в университете: студенты групп и кто какую пару ведёт.

В демо-комнатах отвечает эмулятор (emulator.sql) с вымышленными людьми. У настоящих пользователей источник
один, открытое расписание: в нём написано, кто ведёт пару. Когда ВятГУ даст доступ к своей базе,
замените функции этого файла, остальной код обращается только к ним.
"""
import os
import re
import sqlite3
from pathlib import Path

from . import config

PATH = Path(config.DB_PATH).with_name("emulator.db")


def init() -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    fresh = PATH.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    db = sqlite3.connect(fresh)
    db.executescript((config.ROOT / "app" / "emulator.sql").read_text(encoding="utf-8"))
    db.close()
    os.replace(fresh, PATH)


def _rows(sql: str, *args) -> list[dict]:
    db = sqlite3.connect(PATH)
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute(sql, args)]
    finally:
        db.close()


def students(grp: str) -> list[dict]:
    return _rows("SELECT * FROM students WHERE grp=? ORDER BY id", grp)


def teachers() -> list[dict]:
    out = _rows("SELECT * FROM teachers ORDER BY id")
    for t in out:
        taught = _rows("SELECT * FROM teaching WHERE teacher_id=? ORDER BY rowid", t["id"])
        t["subjects"] = list(dict.fromkeys(x["subject"] for x in taught))
        t["groups"] = list(dict.fromkeys(x["grp"] for x in taught))
    return out


def everyone() -> dict:
    return {"admins": _rows("SELECT * FROM admins ORDER BY id"), "teachers": teachers(), "students": _rows("SELECT * FROM students ORDER BY id")}


def person(pid: str) -> dict | None:
    """Человек из эмулятора в виде, готовом для таблицы users."""
    for s in _rows("SELECT * FROM students WHERE id=?", pid):
        return {**s, "role": "student"}
    for a in _rows("SELECT * FROM admins WHERE id=?", pid):  # роль нужна таблице users, права даёт is_admin, а учебные разделы приложение ему не показывает
        return {**a, "role": "student", "subgroup": 0}
    for t in teachers():
        if t["id"] == pid:
            return {"id": pid, "name": t["name"], "role": "teacher", "grp": t["groups"][0], "subgroup": 0}
    return None


def is_admin(pid: str) -> bool:
    return bool(pid) and bool(_rows("SELECT 1 FROM admins WHERE id=?", pid))


def is_elder(pid: str, grp: str) -> bool:
    return bool(pid) and bool(_rows("SELECT 1 FROM students WHERE id=? AND grp=? AND elder=1", pid, grp))


def groups() -> list[str]:
    return [r["name"] for r in _rows("SELECT name FROM groups ORDER BY name")]


def groups_of(u) -> list[str]:
    """Группы преподавателя. Пусто: неизвестно, у настоящих преподавателей такого списка пока нет."""
    if u["role"] != "teacher" or u["space"] == "real":
        return []
    return next((t["groups"] for t in teachers() if t["id"] == u["person"]), [])


def subjects_of(u) -> list[str]:
    """Что ведёт преподаватель. Как и с группами, известно только для демо."""
    if u["role"] != "teacher" or u["space"] == "real":
        return []
    return next((t["subjects"] for t in teachers() if t["id"] == u["person"]), [])


def assign(u, lessons: list[dict]) -> list[dict]:
    """В демо подставляет в пары вымышленных преподавателей, чтобы не приписывать настоящим чужие действия."""
    if u["space"] == "real":
        return lessons
    who = {r["subject"]: r["name"] for r in _rows(
        "SELECT subject, name FROM teaching JOIN teachers ON id=teacher_id WHERE grp=?", u["grp"])}
    return [{**x, "teacher": initials(who[x["subject"]])} if x["subject"] in who else x for x in lessons]


def initials(name: str) -> str:
    """«Образцова Анна Игоревна» и «Образцова А. И.» дают «Образцова А.И.», как в расписании."""
    first, *rest = name.replace(".", " ").split() or [""]
    return f"{first} {''.join(w[0].upper() + '.' for w in rest[:2])}".strip()


def valid_name(name: str) -> bool:
    return bool(re.fullmatch(r"[А-ЯЁ][А-Яа-яЁё-]+ [А-ЯЁ]\.([А-ЯЁ]\.)?", initials(name)))


def own_queue(u, r) -> bool:
    """Приём этого преподавателя: открыл сам или староста открыл его от имени преподавателя."""
    return r["host_id"] == u["id"] or not r["by_teacher"] and owns(u, {"teacher": r["teacher"]})


def owns(u, lesson: dict) -> bool:
    """Ведёт ли этот преподаватель эту пару."""
    if u["role"] != "teacher" or not u["person"] or not lesson["teacher"]:
        return False
    name = u["person"] if u["space"] == "real" else u["name"]
    plain = lambda s: initials(s).lower().replace("ё", "е")  # noqa: E731
    return plain(name) == plain(lesson["teacher"])
