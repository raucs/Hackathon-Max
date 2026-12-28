"""Темы курса сами встают на пары: сверху вниз, по порядку, отдельно для лекций, практик и лабораторных.

Поставленное преподавателем не трогаем, от его темы считаем дальше. Уже прошедшие пары не переставляем.
Автоматическая тема хранится с source='moodle': если во время лекции в курсе найдётся тема с датой, moodle.sync её уточнит.
"""
import json
import threading
import time

from . import config, demo, schedule, split, topics
from .db import tx

EVERY = 300  # секунд между пересчётами одной группы
_done: dict[tuple, float] = {}
_lock = threading.Lock()  # экран просит расписание и граф разом: второй запрос ждёт темы, а не показывает пары без них


def group_of(kind: str) -> str:
    kind = kind.lower()
    return "lecture" if kind.startswith("лекц") else "lab" if kind.startswith("лаб") else "practice" if kind.startswith(("практ", "семин")) else ""


def spread(items: list[str], fixed: list[str]) -> list[str]:
    """Темы на занятия по порядку. fixed: что поставил преподаватель, '' если ничего.

    Занятий больше, чем тем: тема занимает несколько занятий подряд, чтобы курс кончался вместе с семестром.
    """
    out, at, i = [], 0, 0
    while i < len(fixed):
        if fixed[i]:
            at = items.index(fixed[i]) + 1 if fixed[i] in items else at
            out.append("")
            i += 1
            continue
        end = next((j for j in range(i, len(fixed)) if fixed[j] in items), len(fixed))  # до следующей темы преподавателя
        last = items.index(fixed[end]) if end < len(fixed) else len(items)
        free, part = [j for j in range(i, end) if not fixed[j]], items[at:last]
        plan = {j: part[n] if len(part) >= len(free) else part[n * len(part) // len(free)] for n, j in enumerate(free)} if part else {}
        out += [plan.get(j, "") for j in range(i, end)]
        at, i = max(at, last), end
    return out


def courses(db, space: str, grp: str) -> dict[str, dict[str, list[str]]]:
    if space != "real":
        return {s: {"lecture": t, **demo.WORK.get(s, {})} for s, t in demo.program(db, space).items()}
    row = db.execute("SELECT value FROM cache WHERE key=?", ("course:" + grp,)).fetchone() if grp and grp == config.MOODLE_GROUP else None
    return json.loads(row["value"]) if row else {}


def ready(db, grp: str) -> bool:
    """Скачано ли уже расписание группы за весь семестр."""
    index = db.execute("SELECT value FROM cache WHERE key='index'").fetchone()
    periods = json.loads(index["value"]).get(grp, []) if index else []
    have = {r["key"] for r in db.execute("SELECT key FROM cache WHERE key LIKE 'pdf:%'")}
    return bool(periods) and all("pdf:" + p["id"] in have for p in periods)


def ensure(db, space: str, grp: str, force: bool = False) -> None:
    """Ставит темы на пары семестра. Без force не чаще раза в пять минут."""
    fresh = lambda: not force and time.time() - _done.get((space, grp), 0) < EVERY  # noqa: E731
    if not grp or fresh() and not _lock.locked():
        return
    with _lock:
        if not fresh():
            _plan(db, space, grp)


def forget(space: str) -> None:
    """Комнату очистили: темы нужно поставить заново сразу, а не через пять минут."""
    for k in [k for k in _done if k[0] == space]:
        _done.pop(k, None)


def _plan(db, space: str, grp: str) -> None:
    _done[space, grp] = time.time()
    known = courses(db, space, grp)
    if not known:
        return
    if not ready(db, grp):  # первая загрузка семестра идёт минуту: её делает split.warm, экран её не ждёт
        _done[space, grp] = time.time() - EVERY + 20
        return
    try:
        lessons, complete = split.semester(grp)
        lessons = split.apply(db, space, grp, lessons)
    except LookupError:
        return
    set_ = {(r["day"], r["start"], r["subject"], r["sub"]): r for r in db.execute("SELECT * FROM topics WHERE space=? AND grp=?", (space, grp))}
    off = {tuple(r) for r in db.execute("SELECT day,start,subject,sub FROM topic_off WHERE space=? AND grp=?", (space, grp))}
    rows: dict[tuple, dict] = {}
    for x in lessons:
        kind = group_of(x["kind"])
        if kind and known.get(x["subject"], {}).get(kind):
            rows.setdefault((x["subject"], kind, x["sub"]), {})[x["date"], x["start"]] = x
    want, moment = [], int(time.time())
    for (subject, kind, sub), found in rows.items():
        units: list[list[dict]] = []
        for _, x in sorted(found.items()):
            if kind == "lab" and units and units[-1][0]["date"] == x["date"]:  # сдвоенная лабораторная это одно занятие
                units[-1].append(x)
            else:
                units.append([x])
        key = lambda x: (x["date"], x["start"], subject, sub)  # noqa: E731
        by_hand = lambda x: set_[key(x)]["title"] if key(x) in set_ and set_[key(x)]["source"] == "teacher" else ""  # noqa: E731
        for unit, title in zip(units, spread(known[subject][kind], [next(filter(None, map(by_hand, u)), "") for u in units])):
            want += [(x, title, kind) for x in unit if title and key(x) not in off]
    fresh = []
    for x, title, kind in want:
        old = set_.get((x["date"], x["start"], x["subject"], x["sub"]))
        if not old or old["source"] == "moodle" and old["start_at"] > moment and old["title"] != title:
            fresh.append((x, title, kind))
    keys = {(x["date"], x["start"], x["subject"], x["sub"]) for x, *_ in want}
    gone = [r["id"] for k, r in set_.items() if complete and r["source"] == "moodle" and r["start_at"] > moment and k not in keys]  # пару отменили или перенесли
    if fresh or gone:
        with tx(db):
            for x, title, kind in fresh:
                if (now := db.execute(f"SELECT source FROM topics WHERE {topics.KEY}", topics.key(space, grp, x)).fetchone()) and now["source"] == "teacher":
                    continue
                topics.put(db, space, grp, x, title[:120], "moodle", kind="" if kind == "lecture" else kind)
            db.executemany("DELETE FROM topics WHERE id=?", [(i,) for i in gone])
