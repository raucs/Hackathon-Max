"""Честное деление лабораторных по подгруппам.

ВятГУ ставит обе подгруппы на одну и ту же лабораторную: одно время, одна аудитория, один преподаватель.
На деле они ходят по очереди: сдвоенную лабораторную делает одна подгруппа, на следующей её делает другая.
Здесь мы распределяем такие занятия и храним решение, чтобы оно не менялось при обновлении расписания.
Правки старосты лежат отдельно и всегда важнее автоматического деления.
"""
import threading
import time
from collections import Counter
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, chats, schedule, univer
from .db import connect, get_db, tx

router = APIRouter(prefix="/api")
SCHEMA = """
CREATE TABLE IF NOT EXISTS split_auto(
  grp TEXT NOT NULL, subject TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL, sub INTEGER NOT NULL,
  PRIMARY KEY(grp, subject, day, start));
CREATE TABLE IF NOT EXISTS split_fixes(
  space TEXT NOT NULL, grp TEXT NOT NULL, subject TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL,
  sub INTEGER NOT NULL, by_name TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(space, grp, subject, day, start));
CREATE TABLE IF NOT EXISTS split_modes(
  space TEXT NOT NULL, grp TEXT NOT NULL, subject TEXT NOT NULL, mode TEXT NOT NULL,
  by_name TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(space, grp, subject));
CREATE TABLE IF NOT EXISTS elders(login TEXT PRIMARY KEY, at INTEGER NOT NULL);
"""
_lock = threading.Lock()


def init() -> None:
    db = connect()
    db.executescript(SCHEMA)
    db.close()


# ---------- деление ----------
def is_lab(x: dict) -> bool:
    return x["kind"].lower().startswith("лаб")


def find_units(lessons: list[dict]) -> list[dict]:
    """Занятия, на которые вуз поставил несколько подгрупп вместе. Пары подряд составляют одно занятие."""
    slots: dict[tuple, list[dict]] = {}
    for x in lessons:
        if x["sub"] and x["teacher"] and x["room"]:
            slots.setdefault((x["date"], x["subject"], x["kind"], x["start"], x["teacher"], x["room"]), []).append(x)
    units: dict[tuple, dict] = {}
    for (day, subject, kind, start, *_), rows in sorted(slots.items()):
        subs = sorted({x["sub"] for x in rows})
        if len(subs) < 2:
            continue
        unit = units.setdefault((day, subject, kind), {"day": day, "subject": subject, "kind": kind, "start": start, "slots": [], "subs": subs})
        unit["slots"].append(start)
        unit["end"] = rows[0]["end"]
    return sorted(units.values(), key=lambda u: (u["day"], u["start"], u["subject"]))


def distribute(units: list[dict], known: dict[tuple, int], load: Counter) -> dict[tuple, int]:
    """Кому какое занятие. known: решения, принятые раньше. load: пары, которые вуз уже дал каждой подгруппе отдельно.

    Внутри предмета подгруппы чередуются, поэтому поровну выходит у каждого. Начинает предмет та,
    у которой пока меньше пар: так нечётные занятия разных предметов уравнивают друг друга.
    """
    key = lambda u: (u["subject"], u["day"], u["start"])  # noqa: E731
    out = {key(u): known[key(u)] for u in units if known.get(key(u)) in u["subs"]}
    load = Counter(load)
    for u in units:
        if key(u) in out:
            load[out[key(u)]] += len(u["slots"])
    for u in units:
        if key(u) in out:
            continue
        same = [v for v in units if v["subject"] == u["subject"] and v["kind"] == u["kind"] and key(v) in out]
        count = Counter(out[key(v)] for v in same)
        before = [out[key(v)] for v in same if v["day"] < u["day"]]
        last = before[-1] if before else None
        sub = min(u["subs"], key=lambda s: (count[s], s == last, load[s], s))
        out[key(u)] = sub
        load[sub] += len(u["slots"])
    return out


def semester(grp: str) -> tuple[list[dict], bool]:
    """Пары группы за все периоды на сайте и признак, что загрузились все."""
    lessons, complete = [], True
    for p in schedule.index().get(grp, []):
        try:
            lessons += schedule.for_group(grp, date.fromisoformat(p["from"]))["lessons"]
        except LookupError:
            complete = False
    return lessons, complete


def is_defended(x: dict) -> bool:
    return x["kind"].lower().startswith(("лаб", "практ"))


def defended(grp: str) -> list[str] | None:
    """Предметы, по которым есть что защищать: практические и лабораторные. None: расписание узнать не удалось."""
    try:
        lessons = semester(grp)[0]
    except LookupError:
        return None
    return sorted({x["subject"] for x in lessons if is_defended(x)}) if lessons else None


def plan(db, space: str, grp: str) -> tuple[list[dict], list[dict]]:
    """Все совместные занятия семестра с итоговым решением и сами пары."""
    lessons, complete = semester(grp)
    units = find_units(lessons)
    if not units:
        return [], lessons
    shared = {(u["day"], u["subject"], s) for u in units for s in u["slots"]}
    own = Counter()
    for x in lessons:
        if is_lab(x) and x["sub"] and (x["date"], x["subject"], x["start"]) not in shared:
            own[x["sub"]] += 1
    read = lambda: {(r["subject"], r["day"], r["start"]): r["sub"] for r in db.execute("SELECT * FROM split_auto WHERE grp=?", (grp,))}  # noqa: E731
    known = read()
    # лабораторные делим первыми: практики в счёт нагрузки не идут, пока староста не включил для них очередь
    labs, other = [u for u in units if is_lab(u)], [u for u in units if not is_lab(u)]
    auto = distribute(labs, known, own) | distribute(other, known, Counter())
    if complete and any(k not in known for k in auto):
        with _lock, tx(db):
            db.executemany("INSERT OR IGNORE INTO split_auto VALUES(?,?,?,?,?)", [(grp, *k, sub) for k, sub in auto.items() if k not in known])
        auto |= {k: v for k, v in read().items() if k in auto}
    fixes = {(r["subject"], r["day"], r["start"]): r for r in db.execute("SELECT * FROM split_fixes WHERE space=? AND grp=?", (space, grp))}
    modes = {r["subject"]: r for r in db.execute("SELECT * FROM split_modes WHERE space=? AND grp=?", (space, grp))}
    for u in units:
        k = (u["subject"], u["day"], u["start"])
        mode, fix = modes.get(u["subject"]), fixes.get(k)
        name = mode["mode"] if mode else "alternate" if is_lab(u) else "together"
        turn = auto[k]
        if name == "swap":
            turn = u["subs"][(u["subs"].index(turn) + 1) % len(u["subs"])]
        u["sub"] = fix["sub"] if fix and fix["sub"] in (0, *u["subs"]) else 0 if name == "together" else turn
        u["mode"] = name
        who = fix or mode
        u["by"], u["at"], u["fixed"] = (who["by_name"], who["at"], bool(fix)) if who else ("", 0, False)
    return units, lessons


def apply(db, space: str, grp: str, lessons: list[dict]) -> list[dict]:
    """Оставляет в расписании только ту подгруппу, чья сейчас очередь. sub=0 у занятия значит, что идут все вместе."""
    if not find_units(lessons):
        return lessons
    turn = {(u["day"], u["subject"], u["kind"], s): u for u in plan(db, space, grp)[0] for s in u["slots"]}
    out = []
    for x in lessons:
        u = turn.get((x["date"], x["subject"], x["kind"], x["start"]))
        if not u or not x["sub"] or not u["sub"]:
            out.append(x)
        elif x["sub"] == u["sub"]:
            out.append({**x, "split": {"manual": bool(u["by"]), "at": u["at"]}})
    return out


def warm(groups: list[str]) -> None:
    """Первый расчёт читает расписание за весь семестр, поэтому делаем его заранее, при запуске."""
    db = connect()
    try:
        for g in filter(None, dict.fromkeys(groups)):
            try:
                plan(db, "real", g)
            except LookupError:
                continue
    finally:
        db.close()


# ---------- староста ----------
def is_elder(u) -> bool:
    """Староста правит только свою группу. В настоящем пространстве группа берётся из учётки, а не из выбора в приложении."""
    if u["role"] != "student" or not u["grp"]:
        return False
    if u["space"] != "real":
        return univer.is_elder(u["person"], u["grp"])
    account = auth.account_of(u)
    if not account or account.get("group") != u["grp"]:
        return False
    db = connect()
    try:
        return chats.is_admin(u) or bool(db.execute("SELECT 1 FROM elders WHERE login=?", (u["account"],)).fetchone())
    finally:
        db.close()


def elder(u=Depends(auth.current_user)):
    if not is_elder(u):
        raise HTTPException(403, "Менять деление может только староста этой группы")
    return u


def _units(db, u) -> tuple[list[dict], list[dict]]:
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    try:
        return plan(db, u["space"], u["grp"])
    except LookupError as e:
        raise HTTPException(503, "Расписание сейчас недоступно") from e


@router.get("/split")
def overview(u=Depends(auth.current_user), db=Depends(get_db)):
    units, lessons = _units(db, u)
    load, shared = Counter(), {(x["day"], x["subject"], s): x for x in units for s in x["slots"]}
    counted = set()
    for x in lessons:
        if not is_lab(x) or not x["sub"]:
            continue
        unit = shared.get((x["date"], x["subject"], x["start"]))
        if not unit or unit["sub"] in (0, x["sub"]):
            spot = (x["date"], x["start"], x["subject"], x["sub"])
            load[x["sub"]] += spot not in counted
            counted.add(spot)
    subjects: dict[tuple, dict] = {}
    for x in units:
        s = subjects.setdefault((x["subject"], x["kind"]), {"subject": x["subject"], "kind": x["kind"], "mode": x["mode"], "subs": x["subs"], "units": []})
        s["units"].append({k: x[k] for k in ("day", "start", "end", "sub", "by", "at", "fixed")})
    for s in subjects.values():
        s["counts"] = {n: sum(x["sub"] in (0, n) for x in s["units"]) for n in s["subs"]}
    if u["space"] == "real" and not chats.confirmed(u):  # группу без учётки может выбрать кто угодно, фамилию старосты ему не показываем
        for x in (x for s in subjects.values() for x in s["units"]):
            x["by"] = ""
    admin = chats.is_admin(u)
    return {"grp": u["grp"], "today": schedule.today().isoformat(), "can": is_elder(u), "load": dict(sorted(load.items())),
            "subjects": sorted(subjects.values(), key=lambda s: (not is_lab(s), s["subject"])), "admin": admin and u["space"] == "real",
            "elders": [r["login"] for r in db.execute("SELECT login FROM elders ORDER BY login")] if admin and u["space"] == "real" else []}


def move_topics(db, u, before: list[dict]) -> None:
    """Тема пары записана на подгруппу, поэтому после правки переезжает вместе с занятием. Вызывать внутри tx."""
    now_sub = {(x["subject"], x["day"], x["start"]): x["sub"] for x in plan(db, u["space"], u["grp"])[0]}
    for x in before:
        sub = now_sub.get((x["subject"], x["day"], x["start"]))
        if sub and x["sub"] and sub != x["sub"]:
            db.executemany("UPDATE OR IGNORE topics SET sub=? WHERE space=? AND grp=? AND day=? AND start=? AND subject=? AND sub=?",
                           [(sub, u["space"], u["grp"], x["day"], s, x["subject"], x["sub"]) for s in x["slots"]])


class Fix(BaseModel):
    subject: str = Field(max_length=200)
    day: date
    start: str = Field(pattern=r"^\d\d:\d\d$")
    sub: int | None = Field(None, ge=0, le=9)  # 0: вместе, None: вернуть как было


@router.post("/split/unit")
def fix_unit(x: Fix, u=Depends(elder), db=Depends(get_db)):
    units = _units(db, u)[0]
    unit = next((v for v in units if (v["subject"], v["day"], v["start"]) == (x.subject, x.day.isoformat(), x.start)), None)
    if not unit:
        raise HTTPException(404, "Такого занятия в расписании уже нет")
    if x.sub and x.sub not in unit["subs"]:
        raise HTTPException(400, "Такой подгруппы на этом занятии нет")
    k = (u["space"], u["grp"], x.subject, x.day.isoformat(), x.start)
    with tx(db):
        db.execute("DELETE FROM split_fixes WHERE space=? AND grp=? AND subject=? AND day=? AND start=?", k)
        if x.sub is not None:
            db.execute("INSERT INTO split_fixes VALUES(?,?,?,?,?,?,?,?)", (*k, x.sub, u["name"], int(time.time())))
        move_topics(db, u, units)
    return {"ok": True}


class Mode(BaseModel):
    subject: str = Field(max_length=200)
    mode: str = Field(pattern="^(auto|alternate|swap|together)$")


@router.post("/split/subject")
def set_mode(x: Mode, u=Depends(elder), db=Depends(get_db)):
    """auto убирает все правки по предмету."""
    units = _units(db, u)[0]
    if not any(v["subject"] == x.subject for v in units):
        raise HTTPException(404, "Такого предмета в делении нет")
    k = (u["space"], u["grp"], x.subject)
    with tx(db):
        db.execute("DELETE FROM split_modes WHERE space=? AND grp=? AND subject=?", k)
        db.execute("DELETE FROM split_fixes WHERE space=? AND grp=? AND subject=?", k)
        if x.mode != "auto":
            db.execute("INSERT INTO split_modes VALUES(?,?,?,?,?,?)", (*k, x.mode, u["name"], int(time.time())))
        move_topics(db, u, units)
    return {"ok": True}


class Login(BaseModel):
    login: str = Field(min_length=1, max_length=80)
    on: bool = True


@router.post("/elders")
def set_elder(x: Login, u=Depends(chats.admin), db=Depends(get_db)):
    if u["space"] != "real":
        raise HTTPException(403, "В демо староста уже назначен")
    login = x.login.strip().lower()
    if x.on and not any(a["login"].lower() == login and a.get("group") for a in auth.accounts()):
        raise HTTPException(404, "Учётки с таким логином нет среди участников")
    with tx(db):
        if x.on:
            db.execute("INSERT OR IGNORE INTO elders VALUES(?,?)", (login, int(time.time())))
        else:
            db.execute("DELETE FROM elders WHERE login=?", (login,))
    return {"ok": True}
