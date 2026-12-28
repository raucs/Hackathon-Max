import asyncio
import base64
import hmac
import json
import logging
import mimetypes
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import BackgroundTasks, Body, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import ai, alerts, answers, auth, autonotes, bot, chats, config, coursework, deadlines, demo, extract, files, knowledge, lectures, llm, moodle, places, planner, pulse, queue, rating, schedule, split, topics, univer
from .db import connect, get_db, init, prepared, tx

MAX_MATERIALS = 300
mimetypes.add_type("font/woff2", ".woff2")  # в образе сервера этого типа в системном списке нет
# пароли демо публичные, поэтому место, которое оно займёт, ограничено
MAX_ROOMS, DEMO_MATERIALS, DEMO_TEXT = 1000, 70, 200_000_000
NEW_QUEUE = 600  # через сколько секунд без открытой записи общая комната заводит новый приём
DEMO_LECTURE = 30_000  # лекцию преподавателя получает каждый студент группы, поэтому в демо она короче
MAX_BODY = 64 * 1024 * 1024
CSP = ("default-src 'self'; script-src 'self' https://st.max.ru/js/max-web-app.js; img-src 'self' data: blob:; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'self' https://max.ru https://*.max.ru")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init()
    univer.init()
    files.init()
    chats.init()
    split.init()
    rating.init()
    alerts.init()
    coursework.init()
    pulse.init()
    deadlines.init()
    autonotes.init()
    db = connect()
    files.sweep(db)
    close_foreign_queues(db)
    for r in db.execute("SELECT DISTINCT space FROM users WHERE space<>'real'").fetchall():
        seed_chats(db, r["space"])
    db.close()
    job = asyncio.create_task(watch_moodle()) if moodle.enabled() else None
    notes = asyncio.create_task(watch_notes()) if moodle.enabled() else None
    asyncio.get_running_loop().run_in_executor(None, split.warm, [config.MOODLE_GROUP, *univer.groups()])
    asyncio.get_running_loop().run_in_executor(None, places.warm)
    hook = asyncio.create_task(bot.keep_subscribed()) if bot.enabled() else None
    yield
    for task in filter(None, (job, hook, notes)):
        task.cancel()


async def watch_moodle():
    while True:
        try:
            await asyncio.to_thread(moodle.sync)
            await asyncio.to_thread(moodle.load_history)
            await asyncio.to_thread(plan_topics)
        except Exception:  # одна неудача не должна остановить проверку до перезапуска
            logging.getLogger("moodle").exception("проход не удался")
        await asyncio.sleep(60)


async def watch_notes():
    """Конспекты нейросетью по всем темам, если их включили командой."""
    while True:
        try:
            pause = await asyncio.to_thread(autonotes.step)
        except Exception:
            logging.getLogger("autonotes").exception("тема не сделана")
            pause = 60
        await asyncio.sleep(pause)


def plan_topics() -> None:
    db = connect()
    try:
        planner.ensure(db, "real", config.MOODLE_GROUP)
    finally:
        db.close()


# что лежит в общей комнате с самого начала и по какому полю адреса это находится
PREPARED = {
    "/api/alerts/{aid}": ("alerts", "id", "aid"), "/api/notices/{nid}": ("notices", "id", "nid"), "/api/deadlines/{did}": ("deadlines", "id", "did"),
    "/api/chats/{cid}": ("group_chats", "id", "cid"), "/api/coursework/{code}": ("courseworks", "code", "code"),
}


def keep_prepared(request: Request, authorization: str = Depends(auth.credentials), db=Depends(get_db)) -> None:
    """Начальное наполнение общей комнаты гость не удаляет: следующий пришёл бы в пустую. Своё удаляется как обычно."""
    if request.method not in ("DELETE", "PATCH") or request.scope["route"].path not in PREPARED:
        return
    mine = auth.session(db, authorization)
    if univer.is_admin(mine["via"]) or mine["space"] != shared_room(db):
        return
    table, column, name = PREPARED[request.scope["route"].path]
    row = db.execute(f"SELECT id FROM {table} WHERE {column}=? AND space=?", (request.path_params[name], mine["space"])).fetchone()
    if row and row["id"] <= prepared(db, mine["space"], table):
        raise HTTPException(409, "Это часть общей демо-комнаты, её видят все гости. Удалить и изменить можно то, что добавили вы")


app = FastAPI(title="ВятГУру", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(keep_prepared)])
app.include_router(chats.router)
app.include_router(split.router)
app.include_router(rating.router)
app.include_router(alerts.router)
app.include_router(coursework.router)
app.include_router(pulse.router)
app.include_router(deadlines.router)
app.include_router(bot.router)
app.include_router(ai.router)
app.include_router(lectures.router)
app.include_router(places.router)
login_fails = auth.Limiter(20, 600)  # вся аудитория сидит за одним адресом, поэтому порог не слишком строгий
account_fails = auth.Limiter(10, 600)
test_fails = auth.Limiter(200, 600)
demo_logins = auth.Limiter(300, 3600)
DIRECTORY = json.loads((config.ROOT / "app" / "directory.json").read_text(encoding="utf-8"))


@app.middleware("http")
async def guard(request: Request, call_next):
    length = request.headers.get("content-length", "")
    # событие от MAX может прийти без Content-Length, его размер проверяет сам обработчик
    if request.url.path != bot.PATH and request.method in ("POST", "PATCH") and (not length.isdigit() or int(length) > MAX_BODY):
        return JSONResponse({"detail": "Слишком большой запрос"}, 413)
    if auth.foreign(request):  # cookie уходит сама, поэтому с чужого сайта менять ничего не даём
        return JSONResponse({"detail": "Запрос пришёл с другого сайта"}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    # фронтенд без сборки: пусть браузер каждый раз сверяет версию, а не показывает старую
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return response


@app.exception_handler(OverflowError)
@app.exception_handler(UnicodeEncodeError)
async def odd_value(_: Request, __: Exception):
    """Число длиннее, чем хранит база, или обрывок символа: это ошибка в запросе, а не сбой сервера."""
    return JSONResponse({"detail": "Проверьте, что поля заполнены верно"}, 400)


def now() -> int:
    return int(time.time())


def client_ip(request: Request) -> str:
    """За прокси настоящий адрес стоит последним: его дописал наш Caddy, а не посетитель."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return forwarded or (request.client.host if request.client else "")


def link(param: str, space: str = "real") -> str:
    """Ссылка на экран. В демо впереди стоит код комнаты, чтобы гость попал в неё же."""
    if space != "real":  # демо открывается и в браузере, чтобы гостю не нужен был MAX
        return f"{config.PUBLIC_URL}/?startapp={space}{param}"
    if config.BOT_NAME and config.BOT_TOKEN:
        return f"https://max.ru/{config.BOT_NAME}?startapp={param}"
    return f"{config.PUBLIC_URL}/?startapp={param}"


# ---------- вход ----------
class InitData(BaseModel):
    init_data: str = Field(max_length=8000)


class Account(BaseModel):
    login: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    init_data: str = Field("", max_length=8000)
    device: str = Field("", max_length=64)  # случайный номер браузера, только для тестовых учёток


class DemoLogin(BaseModel):
    room: str = Field("", max_length=40, pattern=r"^[A-Za-z0-9_-]*$")
    role: Literal["student", "teacher"] = "student"
    person: str = Field("", max_length=10)
    code: str = Field("", max_length=100)
    device: str = Field("", max_length=64)


class Guest(BaseModel):
    role: Literal["student", "elder", "teacher"] = "student"
    init_data: str = Field("", max_length=8000)
    device: str = Field("", max_length=64)


def guests_welcome() -> bool:
    return config.GUEST_LOGIN and bool(auth.test_accounts())


@app.get("/api/config")
def get_config():
    return {"demo": config.DEMO_MODE, "max": bool(config.BOT_TOKEN),
            "bot": config.BOT_NAME, "account": bool(auth.accounts()), "test": bool(auth.test_accounts()), "guest": guests_welcome(),
            "llm": llm.label() if llm.enabled() else "", "teacher": bool(config.TEACHER_CODE), "graph": config.GRAPH_VIEW}


def max_user(init_data: str) -> dict:
    if not config.BOT_TOKEN:
        raise HTTPException(503, "Вход через MAX ещё не настроен: на сервере нет токена бота")
    try:
        return auth.check_init_data(init_data, config.BOT_TOKEN)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(401, "MAX не подтвердил вход. Закройте мини-приложение и откройте снова") from e


class Token(BaseModel):
    token: str = Field("", max_length=100)


@app.post("/api/session")
def keep_session(x: Token, request: Request, response: Response, db=Depends(get_db)):
    """Перекладывает вход в cookie, которую не видят скрипты. Второй такой же запрос показывает, приняла ли её оболочка:
    внутри MAX сторонние cookie бывают запрещены, тогда приложение держит вход само до закрытия вкладки."""
    mine = auth.from_cookie(request)
    if x.token:
        if not auth.session(db, x.token)["space"]:
            raise HTTPException(401, "Войдите заново")
        auth.set_cookie(request, response, x.token)
        return {"cookie": secrets.compare_digest(mine.encode(), x.token.encode()), "user": True}
    known = bool(mine and auth.session(db, mine)["space"])
    if known:
        auth.set_cookie(request, response, mine, last=False)
    return {"cookie": known, "user": known}


@app.post("/api/login/max")
def login_max(x: InitData, db=Depends(get_db)):
    u = max_user(x.init_data)
    name = " ".join(filter(None, (u.get("first_name"), u.get("last_name"))))[:80] or "Студент"
    db.execute("INSERT INTO users(max_id,name,created_at) VALUES(?,?,?) ON CONFLICT(max_id) DO NOTHING",
               (str(u["id"]), name, now()))
    uid = db.execute("SELECT id FROM users WHERE max_id=?", (str(u["id"]),)).fetchone()["id"]
    auth.leave_demo(db, "max:" + str(u["id"]))
    return {"token": auth.new_session(db, uid)}


@app.post("/api/login/account")
def login_account(x: Account, request: Request, db=Depends(get_db)):
    ip = client_ip(request)
    is_test, pid = auth.check_test(x.login, x.password)
    if is_test:  # открывает только вымышленную комнату, поэтому подпись MAX не нужна и привязки к профилю нет
        limit = demo_logins if pid else test_fails  # ошибки считаем отдельно: эксперты сидят за одним Wi-Fi
        limit.check(ip)
        limit.add(ip)
        if not pid:
            raise HTTPException(401, "Логин или пароль не подошли")
        return open_test_room(db, pid, x)
    if not auth.accounts():
        raise HTTPException(503, "Вход по цифровому аккаунту ещё не настроен на сервере")
    # с ботом учётку можно только привязать к профилю MAX: одного пароля в браузере мало
    max_id = str(max_user(x.init_data)["id"]) if config.BOT_TOKEN else None
    who = "acc:" + x.login.strip().lower()[:100]
    login_fails.check(ip)
    account_fails.check(who)
    found = auth.check_account(x.login, x.password)
    if not found:
        login_fails.add(ip)
        account_fails.add(who)
        raise HTTPException(401, "Логин или пароль не подошли")
    key, sub = found["login"].lower(), str(found.get("subgroup") or "0")
    with tx(db):
        row = db.execute("SELECT id, max_id FROM users WHERE account=?", (key,)).fetchone()
        guest = db.execute("SELECT id, account FROM users WHERE max_id=?", (max_id,)).fetchone() if max_id else None
        if row:
            uid = row["id"]
            if max_id and row["max_id"] != max_id:  # учётку перенесли в другой профиль, прежний вход закрываем
                db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        elif guest and not guest["account"]:  # уже пользовался без учётки: продолжает со своими конспектами
            uid = guest["id"]
            db.execute("UPDATE users SET account=?, subgroup=? WHERE id=?", (key, int(sub) if sub.isdigit() else 0, uid))
        else:
            uid = db.execute("INSERT INTO users(account,name,subgroup,created_at) VALUES(?,?,?,?)",
                             (key, "Студент", int(sub) if sub.isdigit() else 0, now())).lastrowid
        if guest and guest["id"] != uid:
            db.execute("UPDATE users SET max_id=NULL WHERE id=?", (guest["id"],))
            if not guest["account"]:
                db.execute("UPDATE materials SET owner_id=? WHERE owner_id=?", (uid, guest["id"]))
                db.execute("UPDATE OR IGNORE shelf SET user_id=? WHERE user_id=?", (uid, guest["id"]))
        if max_id:
            db.execute("UPDATE users SET max_id=? WHERE id=?", (max_id, uid))
        if found.get("name"):
            db.execute("UPDATE users SET name=? WHERE id=?", (found["name"][:80], uid))
        if found.get("group"):
            db.execute("UPDATE users SET grp=? WHERE id=?", (found["group"], uid))
        if found.get("role") == "teacher":
            db.execute("UPDATE users SET role='teacher', person=? WHERE id=?", (univer.initials(found.get("name") or ""), uid))
    return {"token": auth.new_session(db, uid)}


def open_test_room(db, pid: str, x: Account | Guest) -> dict:
    who = "max:" + str(max_user(x.init_data)["id"]) if x.init_data and config.BOT_TOKEN else "device:" + (x.device or secrets.token_hex(16))
    with tx(db):
        space = test_room(db)
        who = auth.device_mark(who)
        mine = seat(db, space, pid, who)
        token = auth.new_session(db, enter_room(db, space, mine), who, pid)
    return {"token": token, "instead": univer.person(pid)["name"] if mine != pid else ""}


@app.post("/api/login/guest")
def login_guest(x: Guest, request: Request, db=Depends(get_db)):
    """Вход без пароля в ту же общую комнату, что и по тестовому логину. Администратора среди ролей нет."""
    if not guests_welcome():
        raise HTTPException(403, "Вход без пароля выключен")
    ip = client_ip(request)
    demo_logins.check(ip)
    demo_logins.add(ip)
    elder = next(p["id"] for p in univer.students(demo.GROUP) if univer.is_elder(p["id"], demo.GROUP))
    return open_test_room(db, {"student": demo.STUDENT, "elder": elder, "teacher": demo.TEACHER}[x.role], x)


@app.get("/api/demo/people")
def demo_people(u=Depends(auth.current_user)):
    """Вымышленные люди, за которых можно войти в демо."""
    if not config.DEMO_MODE:
        raise HTTPException(403, "Демо-режим выключен")
    people = univer.everyone()
    return people if univer.is_admin(u["via"]) else {**people, "admins": []}


@app.post("/api/login/demo")
def login_demo(x: DemoLogin, request: Request, authorization: str = Depends(auth.credentials), db=Depends(get_db)):
    if not config.DEMO_MODE:
        raise HTTPException(403, "Демо-режим выключен")
    demo_logins.check(client_ip(request))
    demo_logins.add(client_ip(request))
    with tx(db):
        drop_old_rooms(db)
        space = x.room if x.room.startswith("demo_") else ""
        if not space or not db.execute("SELECT 1 FROM users WHERE space=?", (space,)).fetchone():
            # войти в готовую комнату можно по её ссылке, а новую при работающем боте открывает только код
            if config.BOT_TOKEN and not (config.DEMO_CODE and secrets.compare_digest(x.code.encode(), config.DEMO_CODE.encode())):
                raise HTTPException(403, "Демо открывается по ссылке команды")
            space = "demo_" + secrets.token_urlsafe(9)  # всегда 12 знаков, на это опирается разбор ссылки
            seed_demo(db, space)
        pid = x.person or (demo.TEACHER if x.role == "teacher" else free_student(db, space))
        before = auth.session(db, authorization)
        if before["space"] != space:
            before = {"device": auth.device_mark("device:" + x.device) if x.device else "", "via": ""}
        if not auth.may_be(pid, before["via"]):
            raise HTTPException(403, "Администратор входит по своему логину")
        uid = enter_room(db, space, pid)
        # «Сменить» не отнимает права, полученные паролем: сбросить комнату может только вошедший логином администратора
        token = auth.new_session(db, uid, before["device"], before["via"])
    return {"token": token}


@app.get("/api/demo/busy")
def demo_busy(u=Depends(auth.current_user), authorization: str = Depends(auth.credentials), db=Depends(get_db)):
    """За кого в комнате уже вошли с других телефонов."""
    return sorted(auth.busy(db, u["space"], auth.session(db, authorization)["device"])) if u["space"] != "real" else []


def may_reset(db, u, authorization: str) -> bool:
    return u["space"] != "real" and univer.is_admin(u["person"]) and univer.is_admin(auth.session(db, authorization)["via"])


@app.post("/api/demo/reset")
def reset_room(u=Depends(auth.current_user), authorization: str = Depends(auth.credentials), db=Depends(get_db)):
    """Комната к показу: всё, что в ней сделали, стирается, остальные входят заново."""
    if not may_reset(db, u, authorization):
        raise HTTPException(403, "Сбросить комнату может только тот, кто вошёл логином администратора")
    space, mine = u["space"], auth.session(db, authorization)
    with tx(db):
        clear_room(db, space)
        seed_demo(db, space)
        token = auth.new_session(db, enter_room(db, space, u["person"]), mine["device"], mine["via"])
    files.sweep(db)
    return {"token": token}


def clear_room(db, space: str) -> None:
    db.execute("DELETE FROM users WHERE space=?", (space,))
    for table in ("topics", "topic_off", "group_chats", "split_fixes", "split_modes"):
        db.execute(f"DELETE FROM {table} WHERE space=?", (space,))
    db.execute("DELETE FROM cache WHERE key IN (?,?,?)", ("prepared:" + space, "no_queue:" + space, "lectures:" + space))
    planner.forget(space)


def drop_old_rooms(db) -> None:
    db.execute("DELETE FROM users WHERE space<>'real' AND created_at<?", (now() - 7 * 86400,))
    db.execute("DELETE FROM users WHERE space IN (SELECT space FROM users WHERE space NOT IN ('real',?) GROUP BY space"
               " ORDER BY MAX(id) DESC LIMIT -1 OFFSET ?)", (shared_room(db), MAX_ROOMS))  # самые давние освобождают место новым
    for table in ("topics", "topic_off", "group_chats"):
        db.execute(f"DELETE FROM {table} WHERE space<>'real' AND space NOT IN (SELECT space FROM users)")


def enter_room(db, space: str, pid: str) -> int:
    if not univer.person(pid):
        raise HTTPException(404, "Такого человека нет в демо")
    row = db.execute("SELECT id FROM users WHERE space=? AND person=?", (space, pid)).fetchone()
    uid = row["id"] if row else add_person(db, space, pid)
    if pid.startswith("s") and not db.execute("SELECT 1 FROM shelf WHERE user_id=?", (uid,)).fetchone():
        seed_notes(db, uid)
    return uid


def shared_room(db) -> str:
    """Имя общей комнаты. Получается из секрета, поэтому попасть в неё можно только по паролю или по ссылке из неё.

    С новой demo.VERSION комната тоже новая: иначе в старой не появятся добавленные конспекты и файлы.
    """
    find = "SELECT value FROM cache WHERE key='test_seed'"
    if not db.execute(find).fetchone():
        db.execute("INSERT OR IGNORE INTO cache VALUES('test_seed',?,?)", (secrets.token_hex(32), now()))
    key = db.execute(find).fetchone()["value"]
    return "demo_" + base64.urlsafe_b64encode(hmac.digest(key.encode(), f"{demo.VERSION}:all".encode(), "sha256")[:9]).decode()


def test_room(db) -> str:
    """Все, кто вошёл тестовым логином, в одной комнате: видят одну очередь, рейтинг и объявления."""
    drop_old_rooms(db)
    space = shared_room(db)
    if not db.execute("SELECT 1 FROM users WHERE space=? AND person=?", (space, demo.TEACHER)).fetchone():
        clear_room(db, space)
        seed_demo(db, space)
    # новую очередь заводим, когда вышло время прежней: завершённая на показе не должна сразу сменяться другой
    elif not db.execute("SELECT 1 FROM receptions WHERE space=? AND until_at>? AND start_at<=?", (space, now(), now())).fetchone():
        seed_queue(db, space)
    return space


def seat(db, space: str, pid: str, who: str) -> str:
    """Двое под одним логином студента мешали бы друг другу, поэтому второй получает свободного из той же группы.

    Преподаватель, староста и администратор одни на всех: у них общая очередь и общие объявления.
    """
    p = univer.person(pid)
    taken = auth.busy(db, space, who)
    if p["role"] != "student" or univer.is_admin(pid) or univer.is_elder(pid, p["grp"]) or pid not in taken:
        return pid
    given = {r["test"] for r in auth.test_accounts()}  # у этих студентов есть свои логины, их отдаём последними
    queued = {r["person"] for r in db.execute("SELECT u.person FROM entries e JOIN users u ON u.id=e.user_id JOIN receptions r ON r.id=e.reception_id"
                                              " WHERE u.space=? AND r.until_at>?", (space, now()))}
    free = [x for x in univer.students(p["grp"]) if x["id"] not in taken and not univer.is_elder(x["id"], p["grp"])]
    free.sort(key=lambda x: (x["id"] in given, x["id"] in queued, x["subgroup"] != p["subgroup"], x["id"]))
    if free:
        return free[0]["id"]
    # вход помнится неделю, поэтому места держат и те, кто давно ушёл: отдаём место того, кто вошёл раньше всех
    return longest_ago(db, space, [x["id"] for x in univer.students(p["grp"]) if not univer.is_elder(x["id"], p["grp"])])


def longest_ago(db, space: str, ids: list[str]) -> str:
    """За кого в этой комнате дольше всего никто не входил."""
    at = {r["person"]: r["at"] for r in db.execute("SELECT u.person, MAX(s.rowid) at FROM sessions s JOIN users u ON u.id=s.user_id"
                                                   " WHERE u.space=? GROUP BY u.person", (space,))}
    return min(ids, key=lambda i: at.get(i, 0))


@app.post("/api/login/test")
def login_test(u=Depends(chats.admin), db=Depends(get_db)):
    """Администратор с телефона переходит в тестовую комнату без пароля. Его привязка к MAX не меняется."""
    if u["space"] != "real":  # этот вход даёт право сбросить общую комнату
        raise HTTPException(403, "Это может только настоящий администратор")
    with tx(db):
        return {"token": auth.new_session(db, enter_room(db, test_room(db), demo.TEACHER), auth.device_mark("max:" + str(u["max_id"] or u["id"])), "a1")}


def free_student(db, space: str) -> str:
    """Каждому гостю комнаты свой студент: сначала те, кого в ней ещё нет, потом те, за кого никто не вошёл."""
    here = {r["person"]: r["busy"] for r in db.execute(
        "SELECT person, EXISTS(SELECT 1 FROM sessions s WHERE s.user_id=u.id) busy FROM users u WHERE space=?", (space,))}
    # права старосты по ссылке случайно не достаются: он один на группу, и выбирают его сами
    ids = [p["id"] for p in univer.students(demo.GROUP) if not univer.is_elder(p["id"], demo.GROUP)]
    found = [i for i in ids if i not in here] + [i for i in ids if not here.get(i, 1)]
    return found[0] if found else longest_ago(db, space, ids)


def add_person(db, space: str, pid: str) -> int:
    p = univer.person(pid)
    return db.execute("INSERT INTO users(space,name,role,grp,subgroup,person,created_at) VALUES(?,?,?,?,?,?,?)",
                      (space, p["name"], p["role"], p["grp"], p["subgroup"], pid, now())).lastrowid


def seed_demo(db, space: str) -> None:
    autonotes.settle(db, space)
    teacher = add_person(db, space, demo.TEACHER)
    name = univer.person(demo.TEACHER)["name"]
    others = [x["id"] for x in univer.students(demo.GROUP) if x["id"] != demo.STUDENT]
    people = [add_person(db, space, pid) for pid in others[:4]]
    subject, room = "Информатика", "1-109"
    old = add_reception(db, space, teacher, True, demo.GROUP, 0, name, subject, room, now() - 86400)
    db.execute("UPDATE receptions SET state='done' WHERE id=?", (old,))
    for uid in people[:2]:  # первого приняли, второго не успели: сегодня он пойдёт первым
        db.execute("INSERT INTO entries(reception_id,user_id,name,ticket,state) SELECT ?,id,name,?,? FROM users WHERE id=?",
                   (old, secrets.token_hex(4), "done" if uid == people[0] else "waiting", uid))
    seed_queue(db, space)
    seed_notices(db, space)
    coursework.seed(db, space, demo.TEACHER, *demo.COURSEWORK)
    deadlines.seed(db, space, demo.TEACHER, demo.DEADLINES)
    admin = add_person(db, space, univer.everyone()["admins"][0]["id"])
    db.execute("INSERT INTO alerts(space,author_id,text,created_at) VALUES(?,?,?,?)", (space, admin, demo.ALERT, now()))
    # ссылки пустые: настоящий чат в демо показывать нельзя, адрес демо увидят посторонние
    seed_chats(db, space)
    last = {t: db.execute(f"SELECT COALESCE(MAX(id),0) i FROM {t} WHERE space=?", (space,)).fetchone()["i"] for t, _, _ in PREPARED.values()}
    db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", ("prepared:" + space, json.dumps(last), now()))


def seed_chats(db, space: str) -> None:
    """По чату на каждую группу демо. Уже заведённые не трогаем: при запуске так же дополняются старые комнаты."""
    for grp in univer.groups():
        if not db.execute("SELECT 1 FROM group_chats WHERE space=? AND grp=?", (space, grp)).fetchone():
            db.execute("INSERT INTO group_chats(space,grp,title,created_at) VALUES(?,?,?,?)", (space, grp, "Чат " + grp.rsplit("-", 2)[0], now()))
    if not db.execute("SELECT 1 FROM group_chats WHERE space=? AND wide<>''", (space,)).fetchone():
        db.executemany("INSERT INTO group_chats(space,wide,who,title,created_at) VALUES(?,?,?,?,?)", [(space, *x, now()) for x in demo.CHATS])


def seed_notices(db, space: str) -> None:
    """Объявления с учебными файлами от разных преподавателей."""
    for pid, grp, text, name, hours in demo.NOTICES:
        author = db.execute("SELECT id FROM users WHERE space=? AND person=?", (space, pid)).fetchone()
        uid = author["id"] if author else add_person(db, space, pid)
        nid = db.execute("INSERT INTO notices(space,author_id,author,grp,text,created_at) VALUES(?,?,?,?,?,?)",
                         (space, uid, univer.person(pid)["name"], grp, text, now() - int(hours * 3600))).lastrowid
        data = (config.ROOT / "app" / "demo_files" / name).read_bytes()
        db.execute("INSERT INTO notice_files(notice_id,code,name,size) VALUES(?,?,?,?)", (nid, files.save(data), name, len(data)))


def seed_queue(db, space: str) -> None:
    """Открытый приём, на который уже записались трое."""
    teacher = db.execute("SELECT id, name FROM users WHERE space=? AND person=?", (space, demo.TEACHER)).fetchone()
    fresh = add_reception(db, space, teacher["id"], True, demo.GROUP, 0, teacher["name"], "Информатика", "1-109", now() + 3 * 3600)
    others = [x["id"] for x in univer.students(demo.GROUP) if x["id"] != demo.STUDENT][1:4]
    for pid, work in zip(others, ("Лабораторная 3", "Лабораторная 4", "Лабораторная 3")):
        db.execute("INSERT INTO entries(reception_id,user_id,name,work,ticket) SELECT ?,id,name,?,? FROM users WHERE space=? AND person=?",
                   (fresh, work, secrets.token_hex(4), space, pid))


def keep_queue(db, space: str) -> None:
    """Гость закрыл запись или завершил приём: через десять минут в общей комнате снова есть куда записаться."""
    if space != shared_room(db):
        return
    key = "no_queue:" + space
    if db.execute("SELECT 1 FROM receptions r JOIN users u ON u.id=r.host_id WHERE r.space=? AND u.person=? AND r.grp=? AND r.state='signup' AND r.start_at<=? AND r.until_at>?",
                  (space, demo.TEACHER, demo.GROUP, now(), now())).fetchone():
        db.execute("DELETE FROM cache WHERE key=?", (key,))
        return
    db.execute("INSERT OR IGNORE INTO cache VALUES(?,'',?)", (key, now()))
    with tx(db):  # удаляет строку только один из одновременных запросов, он и заводит приём
        if db.execute("DELETE FROM cache WHERE key=? AND at<?", (key, now() - NEW_QUEUE)).rowcount:
            seed_queue(db, space)


def seed_notes(db, uid: int) -> None:
    ready = demo.from_moodle(db, db.execute("SELECT space FROM users WHERE id=?", (uid,)).fetchone()["space"])
    for subject, title, body in demo.NOTES:
        if subject in ready:
            continue
        mid = add_material(db, uid, subject, title, "note", body)
        results = demo.RESULTS.get(title)
        if results:
            quiz = db.execute("INSERT INTO quizzes(user_id,items,created_at) VALUES(?,'[]',?)", (uid, now())).lastrowid
            db.executemany("INSERT INTO answers VALUES(?,?,?,?,?,?)",
                           [(quiz, n, uid, mid, ok, now()) for n, ok in enumerate(results)])
    autonotes.share(db, uid)


@app.post("/api/logout")
def logout(request: Request, response: Response, authorization: str = Depends(auth.credentials), db=Depends(get_db)):
    auth.end_session(db, authorization)
    auth.drop_cookie(request, response)
    return {}


# ---------- профиль ----------
class Profile(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    grp: str | None = Field(None, max_length=40)
    subgroup: int | None = Field(None, ge=0, le=9)
    subs: dict[str, int] | None = None


def fixed_of(u) -> dict:
    """Имя и группа, которые сменить нельзя: из учётки ВятГУ, а в демо из тестовой базы."""
    if u["space"] != "real":
        return {"name": u["name"], "group": u["grp"]}
    return auth.account_of(u) or {}


@app.get("/api/me")
def get_me(u=Depends(auth.current_user), authorization: str = Depends(auth.credentials), db=Depends(get_db)):
    return {"id": u["id"], "name": u["name"], "role": u["role"], "grp": u["grp"], "subgroup": u["subgroup"],
            "subs": json.loads(u["subs"]), "demo": u["space"] != "real", "admin": chats.is_admin(u), "office": chats.only_admin(u), "elder": split.is_elder(u), "account": bool(u["account"]), "ai": ai.consent(u),
            "fixed": [k for k in ("name", "group") if fixed_of(u).get(k) and (k == "name" or u["role"] != "teacher")],
            "groups": univer.groups_of(u), "subjects": univer.subjects_of(u), "person": univer.initials(u["person"]) if u["space"] == "real" else u["person"],
            "room": u["space"] if u["space"] != "real" else None,
            "shared": u["space"] != "real" and u["space"] == shared_room(db), "reset": may_reset(db, u, authorization),
            "app_link": link("", u["space"]),
            "room_link": link("", u["space"]) if u["space"] != "real" else None,
            "group_link": link(f"g_{group_code(u['grp'])}_{u['subgroup']}", u["space"]) if u["grp"] else None}


def group_code(grp: str) -> str:
    """Русские буквы в startapp нельзя, поэтому шифр передаём в шестнадцатеричном виде."""
    return grp.encode().hex()


@app.patch("/api/me")
def patch_me(x: Profile, u=Depends(auth.current_user), db=Depends(get_db)):
    known = fixed_of(u)
    if x.name and known.get("name") and x.name != u["name"]:
        raise HTTPException(403, "Имя взято из учётки, сменить его нельзя")
    if x.grp and known.get("group") and x.grp != u["grp"] and u["role"] != "teacher":
        raise HTTPException(403, "Группа взята из учётки, сменить её нельзя")
    if x.grp:
        try:
            if x.grp not in schedule.index():
                raise HTTPException(400, "Такой группы нет в расписании ВятГУ")
        except LookupError as e:
            raise HTTPException(503, str(e)) from e
    if x.subs is not None and (len(x.subs) > 60 or any(len(k) > 200 or not 0 <= v <= 9 for k, v in x.subs.items())):
        raise HTTPException(400, "Неверные подгруппы")
    data = x.model_dump(exclude_none=True)
    if "subs" in data:
        data["subs"] = json.dumps(data["subs"], ensure_ascii=False)
    elif "grp" in data and data["grp"] != u["grp"]:
        data["subs"] = "{}"  # у другой группы другие предметы
    for k, v in data.items():  # имена полей приходят только из модели Profile
        db.execute(f"UPDATE users SET {k}=? WHERE id=?", (v, u["id"]))
    return {}


class Code(BaseModel):
    code: str = Field(max_length=100)
    name: str = Field(max_length=80)


@app.post("/api/me/teacher")
def become_teacher(x: Code, request: Request, u=Depends(auth.current_user), db=Depends(get_db)):
    who = f"teacher:{u['id']}"
    login_fails.check(client_ip(request))
    account_fails.check(who)
    if not config.TEACHER_CODE or not secrets.compare_digest(x.code.strip().upper().encode(), auth.teacher_code(x.name).encode()):
        login_fails.add(client_ip(request))
        account_fails.add(who)
        raise HTTPException(403, "Код не подошёл к этой фамилии")
    if u["space"] != "real":
        raise HTTPException(409, "В демо преподавателя выбирают из списка")
    if not univer.valid_name(x.name):
        raise HTTPException(400, "Впишите фамилию и инициалы, как в расписании: Иванова А.И.")
    db.execute("UPDATE users SET role='teacher', person=? WHERE id=?", (univer.initials(x.name), u["id"]))
    return {}


@app.delete("/api/me")
def delete_me(u=Depends(auth.current_user), db=Depends(get_db)):
    if u["space"] != "real" and u["space"] == shared_room(db):
        raise HTTPException(409, "Этот человек вымышлен, и за него могут войти другие. Удалить его из общей комнаты нельзя")
    db.execute("DELETE FROM users WHERE id=?", (u["id"],))
    files.sweep(db)
    return {}


# ---------- расписание ----------
@app.get("/api/groups")
def groups(q: str = Query("", max_length=40)):
    try:
        names = sorted(schedule.index())
    except LookupError as e:
        raise HTTPException(503, str(e)) from e
    key = "".join(ch for ch in q.lower() if ch.isalnum())
    return [n for n in names if key in "".join(ch for ch in n.lower() if ch.isalnum())][:30]


@app.get("/api/schedule")
def get_schedule(day: date | None = None, everywhere: bool = False, u=Depends(auth.current_user), db=Depends(get_db)):
    """Расписание группы. everywhere: все пары преподавателя во всех его группах."""
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    try:
        return own_schedule(db, u, day) if everywhere and len(univer.groups_of(u)) > 1 else group_schedule(db, u, day)
    except KeyError as e:
        raise HTTPException(404, e.args[0]) from e
    except LookupError as e:
        raise HTTPException(503, str(e)) from e


def group_schedule(db, u, day: date | None) -> dict:
    s = schedule.for_group(u["grp"], day)
    subs = json.loads(u["subs"])
    s["subgroups"] = schedule.subgroup_sets(s["lessons"])  # до деления: в эти две недели лаба может быть только у одной
    s["lessons"] = univer.assign(u, split.apply(db, u["space"], u["grp"], s["lessons"]))
    teacher = u["role"] == "teacher"
    planner.ensure(db, u["space"], u["grp"])
    set_topics = topics.titles(db, u["space"], u["grp"])
    s["lessons"] = [{**x, "mine": univer.owns(u, x) if teacher else schedule.is_mine(x, u["subgroup"], subs),
                     "own": univer.owns(u, x), "groups": [u["grp"]],
                     "topic": set_topics.get((x["date"], x["start"], x["subject"], x["sub"]))} for x in s["lessons"]]
    s["moodle"] = moodle.enabled() and u["space"] == "real" and u["grp"] == config.MOODLE_GROUP
    s["today"] = schedule.today().isoformat()
    return s


def own_schedule(db, u, day: date | None) -> dict:
    """Пары преподавателя во всех группах. Общая для потока лекция стоит один раз, с перечнем групп."""
    found, skipped, error = [], [], None
    for g in univer.groups_of(u):
        try:
            found.append(group_schedule(db, {**dict(u), "grp": g}, day))
        except LookupError as e:  # одна недоступная группа не прячет остальные
            skipped.append(g)
            error = e
    if not found:
        raise error
    whole: dict[tuple, dict] = {}
    for x in (x for s in found for x in s["lessons"] if x["own"]):
        key = (x["date"], x["start"], x["end"], x["subject"], x["sub"], x["kind"], x["room"], (x["topic"] or {}).get("title"))
        if key in whole:
            whole[key]["groups"] += x["groups"]
        else:
            whole[key] = {**x, "groups": list(x["groups"])}
    return {**found[0], "group": "", "subgroups": {}, "skipped": skipped, "lessons": sorted(whole.values(), key=lambda x: (x["date"], x["start"], x["groups"])),
            "from": min(s["from"] for s in found), "to": max(s["to"] for s in found), "updated_at": min(s["updated_at"] for s in found),
            "stale": any(s.get("stale") for s in found)}


class Topic(BaseModel):
    day: date
    start: str = Field(pattern=r"^\d\d:\d\d$")
    subject: str = Field(max_length=200)
    sub: int = Field(0, ge=0, le=9)
    title: str = Field("", max_length=120)
    at_once: bool = False
    groups: list[Annotated[str, Field(max_length=40)]] = Field([], max_length=20)  # пусто: выбранная группа


def course(db, u, subject: str) -> dict:
    """Темы курса в Moodle, из которых преподаватель выбирает тему пары."""
    if u["role"] != "teacher":
        raise HTTPException(403, "Тему занятия ставит преподаватель")
    if u["space"] != "real":
        found, source = demo.program(db, u["space"]).get(subject, []), "demo"
    elif moodle.enabled() and u["grp"] == config.MOODLE_GROUP:
        try:
            found, source = moodle.choices(subject), "moodle"
        except (moodle.MoodleError, KeyError) as e:
            raise HTTPException(503, "Moodle сейчас не отвечает, тему можно вписать") from e
    else:
        found, source = [], ""
    used = {r["title"].lower() for r in db.execute("SELECT title FROM topics WHERE space=? AND grp=? AND subject=? AND source='teacher'",
                                                    (u["space"], u["grp"], subject))}
    return {"source": source, "items": [{"title": t, "used": t.lower() in used} for t in found]}


@app.get("/api/topics/choices")
def topic_choices(subject: str = Query(max_length=200), u=Depends(auth.current_user), db=Depends(get_db)):
    return course(db, u, subject)


def coming(db, u, subject: str) -> list[list[tuple[str, dict]]]:
    """Будущие лекции преподавателя без темы, по порядку. Общая для потока лекция это одна пара у нескольких групп."""
    found: dict[tuple, list] = {}
    for grp in univer.groups_of(u) or [u["grp"]]:
        me, known = {**dict(u), "grp": grp}, topics.titles(db, u["space"], grp)
        try:
            lessons = univer.assign(me, split.semester(grp)[0])
        except LookupError as e:
            raise HTTPException(503, "Расписание сейчас недоступно, попробуйте позже") from e
        for x in lessons:
            if x["subject"] == subject and x["kind"].lower().startswith("лекц") and univer.owns(me, x) and topics.moment(x["date"], x["start"]) > now():
                found.setdefault((x["date"], x["start"], x["sub"]), []).append((grp, x, known.get((x["date"], x["start"], subject, x["sub"]), {}).get("source") == "teacher"))
    return [[(g, x) for g, x, _ in same] for _, same in sorted(found.items()) if not any(busy for *_, busy in same)]


class Fill(BaseModel):
    subject: str = Field(max_length=200)
    save: bool = False  # сначала преподаватель видит, что куда встанет


@app.post("/api/topics/fill")
def fill_topics(x: Fill, u=Depends(auth.current_user), db=Depends(get_db)):
    """Темы курса по порядку на будущие лекции, начиная после последней поставленной. Практики и лабораторные не трогаем."""
    items = course(db, u, x.subject)["items"]
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    ready = [t["title"] for t in items[max((i for i, t in enumerate(items, 1) if t["used"]), default=0):]]
    pairs = list(zip(ready, coming(db, u, x.subject)))
    if x.save:
        with tx(db):
            for title, same in pairs:
                for grp, lesson in same:
                    topics.put(db, u["space"], grp, lesson, title[:120], "teacher")
    return [{"title": t, "day": same[0][1]["date"], "start": same[0][1]["start"]} for t, same in pairs]


@app.post("/api/topics/file")
def attach_lecture(file: UploadFile, day: Annotated[date, Form()], start: Annotated[str, Form(pattern=r"^\d\d:\d\d$")],
                   subject: Annotated[str, Form(max_length=200)], sub: Annotated[int, Form(ge=0, le=9)] = 0,
                   title: Annotated[str, Form(max_length=120)] = "", groups: Annotated[list[str], Form(max_length=20)] = [],
                   u=Depends(auth.current_user), db=Depends(get_db)):
    """Презентация или конспект преподавателя к паре. Текст появится на графе у группы вместе с темой."""
    if u["role"] != "teacher":
        raise HTTPException(403, "Лекцию к паре прикладывает преподаватель")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    x = Topic(day=day, start=start, subject=subject, sub=sub)
    ready = [(g, own_lesson({**dict(u), "grp": g}, x)) for g in dict.fromkeys(groups or [u["grp"]])]
    data = file.file.read(extract.MAX_FILE + 1)
    try:
        name, _, text = extract.from_file(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if u["space"] != "real":
        text = text[:DEMO_LECTURE]
    file.file.seek(0)
    try:  # сам файл придёт студентам объявлением в начале пары
        whole, sent = storable(db, u, [file], len(ready))[0], True
    except ValueError:
        whole, sent = ("", b""), False  # для хранения велик или место вышло: текст на графе всё равно будет
    codes = [files.save(whole[1]) for _ in ready] if sent else []
    for grp, _ in ready:  # тема по порядку курса лучше, чем имя файла
        planner.ensure(db, u["space"], grp)
    with tx(db):
        for i, (grp, lesson) in enumerate(ready):
            old = topics.titles(db, u["space"], grp).get((x.day.isoformat(), start, subject, sub))
            topics.put(db, u["space"], grp, lesson, " ".join(title.split()) or (old and old["title"]) or name, "teacher")
            topics.attach(db, u["space"], grp, lesson, text)
            if sent:
                topics.announce(db, u["space"], grp, lesson, u, whole[0], codes[i], len(whole[1]))
    for grp, _ in ready:
        planner.ensure(db, u["space"], grp, force=True)
    return {"file": sent}


@app.post("/api/topics")
def set_topic(x: Topic, u=Depends(auth.current_user), db=Depends(get_db)):
    """Тема пары. Пустое название убирает тему."""
    if u["role"] != "teacher":
        raise HTTPException(403, "Тему занятия ставит преподаватель")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    ready = [(g, own_lesson({**dict(u), "grp": g}, x)) for g in dict.fromkeys(x.groups or [u["grp"]])]  # сначала проверяем все
    title = " ".join(x.title.split())
    with tx(db):
        for grp, lesson in ready:
            if title:
                topics.put(db, u["space"], grp, lesson, title, "teacher", x.at_once)
            else:
                topics.remove(db, u["space"], grp, lesson)
    for grp, _ in ready:  # следующие темы сдвигаются вслед за этой
        planner.ensure(db, u["space"], grp, force=True)
    return {}


def own_lesson(u, x: Topic) -> dict:
    try:
        lessons = univer.assign(u, schedule.for_group(u["grp"], x.day)["lessons"])
    except LookupError as e:
        raise HTTPException(503, "Расписание сейчас недоступно, попробуйте позже") from e
    lesson = next((v for v in lessons if (v["date"], v["start"], v["subject"], v["sub"])
                   == (x.day.isoformat(), x.start, x.subject, x.sub)), None)
    if not lesson:
        raise HTTPException(404, "Такой пары нет в расписании")
    if not univer.owns(u, lesson):
        raise HTTPException(403, f"Эту пару ведёт {lesson['teacher'] or 'другой преподаватель'}, тему ставит он")
    return lesson


# ---------- объявления ----------
def recipients(db, u) -> list[dict]:
    """Кому в группе можно написать лично: в демо вся группа, иначе студенты с привязанной учёткой."""
    if u["space"] != "real":
        return [{"id": x["id"], "name": x["name"], "subgroup": x["subgroup"]} for x in univer.students(u["grp"])]
    return [{"id": f"user:{r['id']}", "name": r["name"], "subgroup": r["subgroup"]} for r in db.execute(
        "SELECT * FROM users WHERE space='real' AND grp=? AND role='student' AND account IS NOT NULL ORDER BY name", (u["grp"],)) if chats.confirmed(r)]


def in_group(u, grp: str) -> dict:
    """Преподаватель пишет любой своей группе, не меняя выбранную на экране. Его ли она, проверяет own_group."""
    return {**dict(u), "grp": grp} if grp and u["role"] == "teacher" else dict(u)


def own_group(u) -> None:
    """Писать группе может только тот, кто ведёт в ней хотя бы одну пару в текущем расписании."""
    if u["role"] != "teacher":
        raise HTTPException(403, "Объявления пишет преподаватель")
    if not u["grp"]:
        raise HTTPException(409, "Сначала выберите группу")
    try:
        lessons = univer.assign(u, schedule.for_group(u["grp"])["lessons"])
    except LookupError as e:
        raise HTTPException(503, "Расписание сейчас недоступно, попробуйте позже") from e
    if not any(univer.owns(u, x) for x in lessons):
        raise HTTPException(403, f"В расписании группы {u['grp']} нет ваших пар")


def notices_for(db, u, nid: int | None = None) -> list[dict]:
    """Студенту объявления его группы, подгруппы и личные, преподавателю его собственные."""
    if u["role"] == "student" and not chats.confirmed(u):
        return []  # группу, которой нет в учётке, можно выбрать любую, поэтому чужих объявлений и файлов не показываем
    if u["role"] == "teacher":
        where, args = "author_id=? AND (grp=? OR ?)", [u["id"], u["grp"], nid is not None]
    else:
        where = ("space=? AND grp=? AND (to_person IN (?,?) OR to_person='' AND (subgroup=0 OR ?=0 OR subgroup=?))")
        args = [u["space"], u["grp"], f"user:{u['id']}", u["person"] or "-", u["subgroup"], u["subgroup"]]
        where, args = where + " AND created_at<=?", [*args, now()]  # файл лекции приходит в начале пары
    if nid is not None:
        where, args = where + " AND n.id=?", [*args, nid]
    return [dict(r) for r in db.execute(
        "SELECT n.*, (SELECT COUNT(*) FROM notice_reads r WHERE r.notice_id=n.id) seen,"
        " EXISTS(SELECT 1 FROM notice_reads r WHERE r.notice_id=n.id AND r.user_id=?) done"
        f" FROM notices n WHERE {where} ORDER BY created_at DESC, id DESC LIMIT 100", (u["id"], *args))]


@app.get("/api/notices")
def notices(grp: str = Query("", max_length=40), u=Depends(auth.current_user), db=Depends(get_db)):
    out, u = [], in_group(u, grp)
    for r in notices_for(db, u):
        attached = [{"name": f["name"], "size": f["size"], "url": files.url(db, f["id"], u["id"])} for f in db.execute(
            "SELECT * FROM notice_files WHERE notice_id=? ORDER BY id", (r["id"],)).fetchall()]
        out.append({k: r[k] for k in ("id", "author", "subgroup", "to_name", "text", "created_at")}
                   | {"files": attached, "read": bool(r["done"]), "seen": r["seen"] if u["role"] == "teacher" else 0})
    return out


@app.get("/api/files/{fid}/{uid}/{until}/{sign}")
def download(fid: int, uid: int, until: int, sign: str, db=Depends(get_db)):
    if not files.check(db, fid, uid, until, sign):
        raise HTTPException(403, "Ссылка устарела. Откройте объявление в приложении ещё раз")
    f = db.execute("SELECT * FROM notice_files WHERE id=?", (fid,)).fetchone()
    u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not f or not u or not notices_for(db, u, f["notice_id"]) or not (files.DIR / f["code"]).is_file():
        raise HTTPException(404, "Файл удалён")
    # тип всегда общий и всегда «скачать»: содержимое чужого файла не должно открываться как страница сайта
    return FileResponse(files.DIR / f["code"], filename=f["name"], media_type="application/octet-stream")


@app.get("/api/notices/people")
def notice_people(grp: str = Query("", max_length=40), u=Depends(auth.current_user), db=Depends(get_db)):
    u = in_group(u, grp)
    own_group(u)
    return recipients(db, u)


def storable(db, u, uploads, copies: int = 1) -> list[tuple[str, bytes]]:
    """Имя и содержимое файлов, если для них есть место. copies: сколько раз каждый ляжет на диск."""
    is_demo = u["space"] != "real"
    size = lambda where, *a: db.execute(f"SELECT COALESCE(SUM(size),0) s FROM notice_files f JOIN notices n ON n.id=f.notice_id WHERE {where}", a).fetchone()["s"]  # noqa: E731
    extra = (copies - 1) * sum(f.size or 0 for f in uploads)
    used = (size("space<>'real'") if is_demo else size("author_id=?", u["id"])) + extra
    return files.read(uploads, is_demo, used, size("space=?", u["space"]) + extra if is_demo else 0)


@app.post("/api/notices")
def add_notice(text: str = Form(min_length=3, max_length=500), subgroup: int = Form(0, ge=0, le=9),
               to: str = Form("", max_length=30), grp: str = Form("", max_length=40), attached: list[UploadFile] = File([]),
               u=Depends(auth.current_user), db=Depends(get_db)):
    u = in_group(u, grp)
    own_group(u)
    person = next((p for p in recipients(db, u) if p["id"] == to), None)
    if to and not person:
        raise HTTPException(404, "Такого студента в группе нет")
    if len(text.strip()) < 3:
        raise HTTPException(400, "Напишите текст объявления")
    if db.execute("SELECT COUNT(*) c FROM notices WHERE author_id=? AND created_at>?",
                  (u["id"], now() - 86400)).fetchone()["c"] >= 50:
        raise HTTPException(429, "Сегодня уже 50 объявлений, продолжите завтра")
    try:
        ready = storable(db, u, attached)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    saved = [(files.save(data), name, len(data)) for name, data in ready]
    with tx(db):
        for old in db.execute("SELECT id FROM notices WHERE author_id=? AND grp=? AND subgroup=? AND to_person=? AND text=? AND created_at>?",
                              (u["id"], u["grp"], 0 if person else subgroup, to, text.strip(), now() - 60)).fetchall():
            had = db.execute("SELECT name, size FROM notice_files WHERE notice_id=? ORDER BY id", (old["id"],)).fetchall()
            if [tuple(f) for f in had] == [(name, size) for _, name, size in saved]:
                raise HTTPException(409, "Это объявление только что отправлено, второй раз не нужно")
        nid = db.execute("INSERT INTO notices(space,author_id,author,grp,subgroup,to_person,to_name,text,created_at)"
                         " VALUES(?,?,?,?,?,?,?,?,?)",
                         (u["space"], u["id"], u["name"], u["grp"], 0 if person else subgroup, to,
                          person["name"] if person else "", text.strip(), now())).lastrowid
        db.executemany("INSERT INTO notice_files(notice_id,code,name,size) VALUES(?,?,?,?)", [(nid, *f) for f in saved])
    files.sweep(db)
    return {}


@app.post("/api/notices/{nid}/read")
def read_notice(nid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    if u["role"] == "teacher" or not notices_for(db, u, nid):
        raise HTTPException(404, "Объявление не найдено")
    db.execute("INSERT OR IGNORE INTO notice_reads VALUES(?,?)", (nid, u["id"]))
    return {}


@app.delete("/api/notices/{nid}")
def delete_notice(nid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    codes = [f["code"] for f in db.execute("SELECT code FROM notice_files f JOIN notices n ON n.id=f.notice_id"
                                           " WHERE n.id=? AND author_id=?", (nid, u["id"]))]
    db.execute("DELETE FROM notices WHERE id=? AND author_id=?", (nid, u["id"]))
    for code in codes:
        (files.DIR / code).unlink(missing_ok=True)
    return {}


# ---------- материалы и граф ----------
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]  # из одних пробелов название не бывает


class NewMaterial(BaseModel):
    subject: Line
    title: Line
    body: str = Field(min_length=40, max_length=extract.MAX_TEXT)


class Mark(BaseModel):
    a: int
    b: int
    mark: Literal[-1, 0, 1]


def add_material(db, uid: int, subject: str, title: str, kind: str, body: str) -> int:
    mid = db.execute("INSERT INTO materials(owner_id,code,subject,title,kind,body,created_at) VALUES(?,?,?,?,?,?,?)",
                     (uid, secrets.token_urlsafe(12), subject.strip(), title.strip(), kind, body, now())).lastrowid
    db.execute("INSERT INTO shelf VALUES(?,?,?)", (uid, mid, now()))
    return mid


def same_material(db, uid: int, subject: str, title: str, body: str) -> int | None:
    """Такой же материал уже есть: ответ потерялся по дороге и человек нажал ещё раз или выбрал тот же файл."""
    row = db.execute("SELECT m.id FROM materials m JOIN shelf s ON s.material_id=m.id AND s.user_id=m.owner_id"
                     " WHERE m.owner_id=? AND m.subject=? AND m.title=? AND m.body=?", (uid, subject.strip(), title.strip(), body)).fetchone()
    return row["id"] if row else None


def shelf(db, uid: int) -> list[dict]:
    rows = db.execute("SELECT m.*, MAX(t.start_at) start_at, MAX(t.end_at) end_at, MIN(h.ord) ord, MAX(h.term) term FROM shelf s JOIN materials m ON m.id=s.material_id"
                      " LEFT JOIN topic_copies c ON c.material_id=m.id AND c.user_id=s.user_id"
                      " LEFT JOIN topics t ON t.id=c.topic_id"
                      " LEFT JOIN moodle_copies k ON k.material_id=m.id AND k.user_id=s.user_id LEFT JOIN moodle_topics h ON h.id=k.topic_id"
                      " WHERE s.user_id=? GROUP BY m.id ORDER BY m.id", (uid,))
    return [{**dict(r), "ai_questions": json.loads(r["ai_questions"])} for r in rows]


def levels(db, uid: int) -> dict[int, str]:
    results: dict[int, list[int]] = {}
    for r in db.execute("SELECT material_id, ok FROM answers WHERE user_id=? ORDER BY at, quiz_id, n", (uid,)):
        results.setdefault(r["material_id"], []).append(r["ok"])
    return {k: knowledge.level(v) for k, v in results.items()}


def one_material(db, uid: int, mid: int) -> dict:
    r = db.execute("SELECT m.* FROM shelf s JOIN materials m ON m.id=s.material_id WHERE s.user_id=? AND m.id=?",
                   (uid, mid)).fetchone()
    if not r:
        raise HTTPException(404, "Материал не найден")
    return dict(r)


def room_for(db, uid: int, more: int = 1) -> None:
    if db.execute("SELECT space<>'real' d FROM users WHERE id=?", (uid,)).fetchone()["d"]:
        if topics.own_count(db, uid) + more > DEMO_MATERIALS:
            raise HTTPException(409, f"В демо может быть до {DEMO_MATERIALS} материалов")
        if db.execute("SELECT SUM(LENGTH(body)) s FROM materials m JOIN users u ON u.id=m.owner_id WHERE space<>'real'").fetchone()["s"] > DEMO_TEXT:
            raise HTTPException(409, "В демо закончилось место для материалов")
    if topics.own_count(db, uid) + more > MAX_MATERIALS:
        raise HTTPException(409, f"В графе может быть до {MAX_MATERIALS} материалов")


_links: dict[int, tuple] = {}


def connections(db, uid: int, items: list[dict]) -> tuple:
    marks = {(r["a"], r["b"]): r["mark"] for r in db.execute("SELECT * FROM link_marks WHERE user_id=?", (uid,))}
    key = (tuple((m["id"], m["title"], m["body"], m["subject"], m["ord"], m["start_at"]) for m in items), tuple(sorted(marks.items())))
    have = _links.get(uid)
    if not have or have[0] != key:  # экран спрашивает граф раз в пять секунд, а меняется он редко
        if len(_links) > 200:
            _links.clear()
        have = _links[uid] = (key, knowledge.build_graph(items, marks))
    return have[1]


@app.get("/api/graph")
def graph(u=Depends(auth.current_user), db=Depends(get_db)):
    planner.ensure(db, u["space"], u["grp"])
    if topics.waiting(db, u):
        with tx(db):
            topics.deliver(db, u, MAX_MATERIALS)
    if topics.history_waiting(db, u):
        with tx(db):
            topics.deliver_history(db, u)
    items, lv = shelf(db, u["id"]), levels(db, u["id"])
    links, concepts, bridges = connections(db, u["id"], items)
    return {"nodes": [{"id": m["id"], "title": m["title"], "subject": m["subject"], "kind": m["kind"],
                       "level": lv.get(m["id"], ""), "empty": not m["body"], "term": m["term"] or "", "ord": m["ord"] or 0,
                       "day": time.strftime("%Y-%m-%d", time.gmtime(m["start_at"] + 3 * 3600)) if m["start_at"] else "",  # дата пары по Москве
                       "live": bool(m["start_at"] and m["start_at"] <= now() < m["end_at"])} for m in items],
            "links": links, "concepts": concepts, "bridges": bridges, "lectures": autonotes.counts(db, u), "moodle": moodle_state(db, u)}


def moodle_state(db, u) -> dict | None:
    """Что с темами из Moodle. Показываем только тем, для кого они загружаются: в демо и у чужих групп None."""
    if u["space"] != "real" or u["role"] != "student" or u["grp"] != config.MOODLE_GROUP or not config.MOODLE_GROUP:
        return None
    if not moodle.enabled():
        return {"state": "off", "text": "Moodle не подключён: на сервере не указан его адрес."}
    s = moodle.history_state()
    if s["state"] in ("error", "empty") and db.execute("SELECT 1 FROM moodle_copies WHERE user_id=? AND material_id IS NOT NULL LIMIT 1", (u["id"],)).fetchone():
        return {"state": "old", "text": "Показаны темы с прошлой загрузки. " + s["text"]}
    return s


@app.post("/api/materials")
def create_material(x: NewMaterial, jobs: BackgroundTasks, u=Depends(auth.current_user), db=Depends(get_db)):
    room_for(db, u["id"])
    with tx(db):
        same = same_material(db, u["id"], x.subject, x.title, x.body)
        mid = same or add_material(db, u["id"], x.subject, x.title, "note", x.body)
    if same:
        return {"id": mid}
    ai.later(jobs, u, [mid])
    return {"id": mid}


@app.post("/api/materials/upload")
def upload(files: list[UploadFile], subject: Annotated[Line, Form()],
           material_id: int | None = Form(None), u=Depends(auth.current_user), db=Depends(get_db)):
    if len(files) > 50:
        raise HTTPException(400, "За один раз можно загрузить до 50 файлов")
    if material_id is None:
        room_for(db, u["id"], len(files))
    elif one_material(db, u["id"], material_id)["owner_id"] != u["id"]:
        raise HTTPException(403, "Дополнять материал может только автор")
    added, errors = [], []
    for f in files:
        try:
            title, kind, body = extract.from_file(f.filename or "", f.file.read(extract.MAX_FILE + 1))
        except ValueError as e:
            errors.append({"name": f.filename, "error": str(e)})
            continue
        with tx(db):
            if material_id is None:
                added.append(same_material(db, u["id"], subject, title, body) or add_material(db, u["id"], subject, title, kind, body))
                continue
            m = one_material(db, u["id"], material_id)
            have = m["body"]
            if len(have) + len(body) + 2 > extract.MAX_TEXT:
                errors.append({"name": f.filename, "error": "Вместе с уже записанным получается слишком длинный текст"})
                continue
            ai.replace_body(db, m, f"{have}\n\n{body}".strip())
            added = [material_id]
    return {"added": added, "errors": errors}


@app.get("/api/materials/{mid}")
def get_material(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    m = one_material(db, u["id"], mid)
    return {"id": mid, "title": m["title"], "subject": m["subject"], "kind": m["kind"], "body": m["body"], "auto": autonotes.mark(db, m),
            "mine": m["owner_id"] == u["id"], "moodle": m["owner_id"] == u["id"] and lectures.source(db, u["id"], mid) is not None, "versions": len(json.loads(m["versions"])), "link": link("m_" + m["code"], u["space"]),
            "file": {"name": files.note_name(m["title"]), "url": files.note_url(db, mid, u["id"])} if m["body"] else None}


@app.get("/api/export/{mid}/{uid}/{until}/{sign}")
def export_material(mid: int, uid: int, until: int, sign: str, db=Depends(get_db)):
    """Конспект файлом Markdown. Входа здесь нет, потому что MAX качает файл сам: человека называет подпись."""
    if not files.note_check(db, mid, uid, until, sign):
        raise HTTPException(403, "Ссылка устарела. Откройте конспект в приложении ещё раз")
    m = one_material(db, uid, mid)
    if not m["body"]:
        raise HTTPException(404, "Конспект пока пустой")
    draft = "Черновик нейросети по названию темы, без лекции. Сверьте с учебником.\n\n" if autonotes.mark(db, m) in ("title", "edited") else ""
    return Response(files.note_text(m["title"], m["subject"], draft + m["body"]), media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(files.note_name(m['title']))}"})


def around(items: list[dict], links: list[dict], mid: int, depth: int) -> list[dict]:
    """Тема и всё, что связано с ней не дальше чем через depth шагов."""
    near = {mid}
    for _ in range(depth):
        near |= {v for x in links if {x["a"], x["b"]} & near for v in (x["a"], x["b"])}
    return [m for m in items if m["id"] in near]


def graph_part(db, uid: int, mid: int, depth: int) -> tuple[list[dict], list[dict]]:
    items = shelf(db, uid)
    links = connections(db, uid, items)[0]
    return (around(items, links, mid, depth) if mid else items), links


@app.get("/api/export-link")
def export_link(material: int = 0, depth: int = Query(1, ge=1, le=3), u=Depends(auth.current_user), db=Depends(get_db)):
    """Ссылка на архив: весь граф или одна тема со связанными. Качает его MAX, поэтому вход заменяет подпись."""
    if material:
        name = one_material(db, u["id"], material)["title"]
    found = graph_part(db, u["id"], material, depth)[0]
    if not found:
        raise HTTPException(404, "В графе пока пусто")
    return {"name": files.note_name(name if material else "Граф ВятГУру")[:-3] + ".zip", "count": len(found),
            "url": files.graph_url(db, u["id"], material, depth)}


@app.get("/api/export/graph/{uid}/{mid}/{depth}/{until}/{sign}")
def export_graph(uid: int, mid: int, depth: int, until: int, sign: str, db=Depends(get_db)):
    if not files.graph_check(db, uid, mid, depth, until, sign):
        raise HTTPException(403, "Ссылка устарела. Скачайте граф из приложения ещё раз")
    name = files.note_name(one_material(db, uid, mid)["title"] if mid else "Граф ВятГУру")[:-3] + ".zip"
    return Response(files.graph_zip(*graph_part(db, uid, mid, depth)), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(name)}"})


@app.patch("/api/materials/{mid}")
def edit_material(mid: int, x: NewMaterial, jobs: BackgroundTasks, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        m = one_material(db, u["id"], mid)
        if m["owner_id"] != u["id"]:
            raise HTTPException(403, "Менять материал может только автор")
        ai.replace_body(db, m, x.body)
        db.execute("UPDATE materials SET subject=?, title=?, ai_questions='[]' WHERE id=?", (x.subject, x.title, mid))
    ai.later(jobs, u, [mid])
    return {}


@app.delete("/api/materials/{mid}")
def delete_material(mid: int, u=Depends(auth.current_user), db=Depends(get_db)):
    """Убирает из своего графа. Из базы материал уходит, когда его не осталось ни у кого."""
    with tx(db):
        mine = one_material(db, u["id"], mid)["owner_id"] == u["id"]
        db.execute("DELETE FROM shelf WHERE user_id=? AND material_id=?", (u["id"], mid))
        db.execute("DELETE FROM link_marks WHERE user_id=? AND ? IN (a, b)", (u["id"], mid))
        for table in ("topic_copies", "moodle_copies"):
            db.execute(f"UPDATE {table} SET material_id=NULL WHERE user_id=? AND material_id=?", (u["id"], mid))
        if not db.execute("SELECT 1 FROM shelf WHERE material_id=?", (mid,)).fetchone():
            db.execute("DELETE FROM materials WHERE id=?", (mid,))
        elif mine:  # те, кто взял раньше, продолжают учиться, а разосланная ссылка больше не открывается
            db.execute("UPDATE materials SET code=?, versions='[]' WHERE id=?", (secrets.token_urlsafe(12), mid))
    return {}


def shared(db, code: str, space: str):
    m = db.execute("SELECT m.*, u.name owner FROM materials m JOIN users u ON u.id=m.owner_id WHERE m.code=? AND u.space=?",
                   (code, space)).fetchone()
    if not m:
        raise HTTPException(404, "Материал удалён или ссылка неверная")
    return m


@app.get("/api/shared/{code}")
def see_shared(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    m = shared(db, code, u["space"])
    return {"title": m["title"], "subject": m["subject"], "owner": m["owner"], "body": m["body"][:600]}


@app.post("/api/shared/{code}")
def take_shared(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    m = shared(db, code, u["space"])
    room_for(db, u["id"])
    db.execute("INSERT OR IGNORE INTO shelf VALUES(?,?,?)", (u["id"], m["id"], now()))
    return {"id": m["id"]}


@app.post("/api/links")
def mark_link(x: Mark, u=Depends(auth.current_user), db=Depends(get_db)):
    one_material(db, u["id"], x.a), one_material(db, u["id"], x.b)
    if x.a == x.b:
        raise HTTPException(400, "Нужны два разных материала")
    a, b = sorted((x.a, x.b))
    if x.mark:
        db.execute("INSERT OR REPLACE INTO link_marks VALUES(?,?,?,?)", (u["id"], a, b, x.mark))
    else:
        db.execute("DELETE FROM link_marks WHERE user_id=? AND a=? AND b=?", (u["id"], a, b))
    return {}


# ---------- тест ----------
class NewQuiz(BaseModel):
    material_id: int | None = None
    subject: str | None = Field(None, max_length=120)


class Answer(BaseModel):
    n: int = Field(ge=0, le=50)
    choice: int = Field(ge=0, le=3)


@app.post("/api/quiz")
def new_quiz(x: NewQuiz, u=Depends(auth.current_user), db=Depends(get_db)):
    items, lv = shelf(db, u["id"]), levels(db, u["id"])
    targets = [m for m in items if m["body"] and (x.material_id is None or m["id"] == x.material_id)
               and (x.subject is None or m["subject"] == x.subject)]
    order = {"gap": 0, "": 1, "ok": 2, "strong": 3}  # сначала пробелы, потом непроверенное
    targets.sort(key=lambda m: order[lv.get(m["id"], "")])
    quiz = knowledge.make_quiz(targets[:6], items)
    if not quiz:
        raise HTTPException(422, "Не хватает определений для теста. Помогают фразы вида «Матрица — это таблица чисел»")
    db.execute("DELETE FROM quizzes WHERE user_id=? AND created_at<? AND id NOT IN (SELECT quiz_id FROM answers)",
               (u["id"], now() - 86400))
    qid = db.execute("INSERT INTO quizzes(user_id,items,created_at) VALUES(?,?,?)",
                     (u["id"], json.dumps(quiz, ensure_ascii=False), now())).lastrowid
    named = {m["id"]: m for m in items}
    return {"id": qid, "items": [{"q": q["q"], "options": q["options"], "material_id": q["material_id"],
                                  "title": named[q["material_id"]]["title"], "subject": named[q["material_id"]]["subject"]} for q in quiz],
            "worth": quiz_worth(db, u, quiz)}


def quiz_worth(db, u, quiz: list[dict]) -> list[dict] | None:
    """Цена каждого вопроса на эту минуту: студент видит её до ответа."""
    return [rating.worth(db, u["id"], q, now()) for q in quiz] if u["role"] == "student" and u["grp"] else None


@app.post("/api/quiz/{qid}/answer")
def answer(qid: int, x: Answer, u=Depends(auth.current_user), db=Depends(get_db)):
    quiz = db.execute("SELECT items FROM quizzes WHERE id=? AND user_id=?", (qid, u["id"])).fetchone()
    items = json.loads(quiz["items"]) if quiz else []
    if x.n >= len(items):
        raise HTTPException(404, "Вопрос не найден")
    q = items[x.n]
    one_material(db, u["id"], q["material_id"])
    ok = x.choice == q["right"]
    # засчитывается только первый ответ
    with tx(db):
        new = db.execute("INSERT OR IGNORE INTO answers VALUES(?,?,?,?,?,?)", (qid, x.n, u["id"], q["material_id"], int(ok), now())).rowcount
        points = rating.record(db, u["id"], q, ok, now()) if new and u["role"] == "student" else 0
        if not new:  # повтор после обрыва связи: показываем то, что засчитано
            ok = bool(db.execute("SELECT ok FROM answers WHERE quiz_id=? AND n=?", (qid, x.n)).fetchone()["ok"])
    return {"ok": ok, "points": points, "worth": quiz_worth(db, u, items), "right": q["right"], "quote": q["quote"], "level": levels(db, u["id"])[q["material_id"]]}


# ---------- «Принимаю сейчас» ----------
class NewReception(BaseModel):
    teacher: str = Field(min_length=2, max_length=80)
    subject: Line
    room: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    minutes: int = Field(ge=10, le=600)
    subgroup: int = Field(0, ge=0, le=9)
    grp: str = Field("", max_length=40)
    day: date | None = None  # запланированный приём: дата и время по Кирову. Пусто: принимаем сейчас
    start: str = Field("", pattern=r"^(\d\d:\d\d)?$")
    groups: list[Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[^,]+$")]] = Field([], max_length=20)  # одна очередь на несколько групп


class Join(BaseModel):
    work: str = Field("", max_length=80)


OVERTIME = queue.OVERTIME
EXTRA = 30 * 60  # на столько продлевает приём одно нажатие
FOR_GROUP = "(grp=? OR instr(grps, ','||?||',')>0)"  # приём для этой группы, своей или в числе нескольких


def groups_in(r) -> list[str]:
    return [g for g in r["grps"].split(",") if g] or [r["grp"]]


def short(grps: list[str]) -> str:
    return ", ".join(g.rsplit("-", 2)[0] for g in grps)


def add_reception(db, space, host, by_teacher, grp, subgroup, teacher, subject, room, until) -> int:
    return db.execute(
        "INSERT INTO receptions(space,code,host_id,by_teacher,grp,subgroup,teacher,subject,room,until_at,secret,commitment,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,'','',?)",
        (space, secrets.token_urlsafe(9), host, int(by_teacher), grp, subgroup, teacher, subject, room, until,
         now())).lastrowid


def expire(db, space: str) -> None:
    """Приём, который забыли завершить, закрываем сами. Кого не успели принять, в следующий раз пойдут первыми."""
    for r in db.execute("SELECT id FROM receptions WHERE space=? AND state<>'done' AND until_at<=?", (space, now() - OVERTIME)).fetchall():
        finish(db, r["id"])


def finish(db, rid: int) -> None:
    db.execute("UPDATE receptions SET state='done' WHERE id=?", (rid,))
    db.execute("UPDATE entries SET state='waiting' WHERE reception_id=? AND state='now'", (rid,))


def reception(db, code: str, u) -> dict:
    expire(db, u["space"])
    r = db.execute("SELECT * FROM receptions WHERE code=? AND space=?", (code, u["space"])).fetchone()
    if not r:
        raise HTTPException(404, "Приём не найден")
    return dict(r)


def line(db, rid: int) -> list[dict]:
    return [dict(e) for e in db.execute(
        "SELECT e.*, (SELECT space='real' AND account IS NULL FROM users u WHERE u.id=e.user_id) unknown,"
        " (SELECT grp FROM users u WHERE u.id=e.user_id) grp"
        " FROM entries e WHERE reception_id=? ORDER BY state='done' DESC, done_at, state='now' DESC, pos, id", (rid,))]


def refusal(r: dict, u) -> tuple[int, str] | None:
    """Почему этого человека нельзя записать. По этому же ответу экран решает, показывать ли кнопку записи."""
    if r["state"] == "done":
        return 409, "Приём уже закончился"
    if r["host_id"] == u["id"] and u["role"] == "teacher":
        return 409, "Это ваш приём"
    if u["role"] != "student" or chats.only_admin(u):
        return 403, "На защиту записываются только студенты"
    if not u["grp"]:
        return 403, "Чтобы записаться, выберите свою группу"
    if u["grp"] not in groups_in(r):
        return 403, f"Этот приём для групп{'ы' if len(groups_in(r)) == 1 else ''} {short(groups_in(r))}"
    mine = json.loads(u["subs"]).get(r["subject"], u["subgroup"])
    if r["subgroup"] and mine != r["subgroup"]:
        return 403, f"Этот приём для подгруппы {r['subgroup']}. Свою подгруппу можно сменить в расписании"
    if r["until_at"] <= now() - (OVERTIME if r["state"] == "live" else 0) and r["state"] != "closed":
        return 409, "Время приёма вышло"
    if r["state"] == "closed":
        return 409, "Список закрыт, сейчас будет жребий. Записаться можно сразу после него"
    return None


def public(db, r: dict, u) -> dict:
    entries, grps = line(db, r["id"]), groups_in(r)
    out = {k: r[k] for k in ("code", "teacher", "subject", "room", "start_at", "until_at", "state", "grp", "subgroup")}
    # до жребия порядок записи не показываем как очередь: сортируем по имени
    if r["state"] in ("signup", "closed"):
        entries.sort(key=lambda e: e["name"])
    out |= {"groups": grps, "by_teacher": bool(r["by_teacher"]), "host": r["host_id"] == u["id"], "link": link("q_" + r["code"], u["space"]),
            "drawn": r["state"] == "live" or any(e["drawn_pos"] for e in entries), "refusal": (refusal(r, u) or (0, ""))[1],
            "entries": [{"id": e["id"], "name": e["name"], "grp": e["grp"] if len(grps) > 1 else "", "work": e["work"], "prio": e["prio"],
                         "late": e["late"], "unknown": bool(e["unknown"]), "state": e["state"], "drawn_pos": e["drawn_pos"],
                         "me": e["user_id"] == u["id"]} for e in entries]}
    return out


def previous(db, r: dict, grp: str) -> int:
    """Прошлый приём этого преподавателя у группы. Забытый и не завершённый тоже считается, а пустой, открытый по ошибке, нет.

    Имя сверяем по инициалам: преподаватель записан полностью, а староста выбирает его из расписания.
    """
    for old in db.execute(f"""SELECT id, teacher FROM receptions r WHERE space=? AND {FOR_GROUP} AND subject=? AND id<?
            AND (state='done' OR state='live' AND until_at<=?) AND EXISTS(SELECT 1 FROM entries e WHERE e.reception_id=r.id)
            ORDER BY id DESC""", (r["space"], grp, grp, r["subject"], r["id"], now() - OVERTIME)):
        if univer.initials(old["teacher"]) == univer.initials(r["teacher"]):
            return old["id"]
    return 0


def advance(db, rid: int) -> None:
    """Если никто не отвечает, вызывает следующего."""
    if not db.execute("SELECT 1 FROM entries WHERE reception_id=? AND state='now'", (rid,)).fetchone():
        db.execute("UPDATE entries SET state='now' WHERE id=(SELECT id FROM entries WHERE reception_id=? AND "
                   "state='waiting' ORDER BY pos LIMIT 1)", (rid,))


def to_end(db, rid: int, entry_id: int, why: int) -> None:
    db.execute("UPDATE entries SET state='waiting', late=?, pos=(SELECT MAX(pos)+1 FROM entries WHERE reception_id=?) "
               "WHERE id=?", (why, rid, entry_id))


@app.get("/api/receptions")
def receptions(u=Depends(auth.current_user), db=Depends(get_db)):
    expire(db, u["space"])
    keep_queue(db, u["space"])
    teacher = u["role"] == "teacher"  # преподаватель видит свои приёмы во всех группах, а чужие ему не нужны
    rows = db.execute(
        "SELECT r.*, (SELECT COUNT(*) FROM entries e WHERE e.reception_id=r.id AND e.state<>'done') waiting,"
        " EXISTS(SELECT 1 FROM entries e WHERE e.reception_id=r.id AND e.user_id=?) joined"
        f" FROM receptions r WHERE space=? AND ({FOR_GROUP} OR host_id=? OR ?) AND state<>'done'"
        # начатый приём может затянуться, а просроченную запись видит только тот, кто её открыл
        " AND (until_at>? OR until_at>? AND (state<>'signup' OR host_id=?)) ORDER BY until_at",
        (u["id"], u["space"], u["grp"], u["grp"], u["id"], teacher, now(), now() - OVERTIME, u["id"])).fetchall()
    if teacher:
        rows = [r for r in rows if univer.own_queue(u, r)]
    if u["role"] == "student":  # приём другой подгруппы не показываем: записаться на него нельзя
        subs = json.loads(u["subs"])
        rows = [r for r in rows if r["joined"] or r["host_id"] == u["id"] or not r["subgroup"] or subs.get(r["subject"], u["subgroup"]) == r["subgroup"]]
    return [{**{k: r[k] for k in ("code", "teacher", "subject", "room", "start_at", "created_at", "until_at", "state", "subgroup", "waiting")},
             "groups": groups_in(r), "by_teacher": bool(r["by_teacher"]), "joined": bool(r["joined"]), "host": r["host_id"] == u["id"]} for r in rows]


ROOM = re.compile(r"(\d{1,2})-(\d{1,4}[а-я]{0,2}\d?)", re.I)


def valid_room(raw: str, grps: list[str]) -> str:
    """Аудитория вида «1-109», «онлайн» или любое место, которое есть в расписании группы, например спортзал."""
    room = re.sub(r"\s*[-–—]\s*", "-", " ".join(raw.split()))
    if room.lower() in ("онлайн", "дистанционно", "online"):
        return "Онлайн"
    m = ROOM.fullmatch(room)
    if m and any(b["n"] == int(m[1]) for b in DIRECTORY["buildings"]):
        return room
    for grp in grps:
        try:
            if any(x["room"].lower() == room.lower() for x in split.semester(grp)[0]):
                return room
        except LookupError:
            pass
    raise HTTPException(400, "Укажите аудиторию как в расписании, например 1-109, или «онлайн»")


def opener(u=Depends(auth.current_user)):
    """Приём открывает сам преподаватель или староста группы. Остальные только записываются."""
    if u["role"] != "teacher" and not split.is_elder(u):
        raise HTTPException(403, "Приём открывает преподаватель или староста группы")
    return u


def defences(u) -> list[dict] | None:
    """Предметы с практиками и лабораторными и кто их ведёт. None: расписание недоступно."""
    found = split.defended(u["grp"]) if u["grp"] else None
    if found is None:
        return None
    lessons = [x for x in univer.assign(u, split.semester(u["grp"])[0]) if split.is_defended(x)]
    if u["role"] == "teacher":
        own = [s for s in found if any(x["subject"] == s and univer.owns(u, x) for x in lessons)]
        # вымышленный преподаватель может не совпасть с расписанием своей группы, тогда выбирает из всех её предметов
        found = own or (found if u["grp"] in univer.groups_of(u) else [])
    return [{"subject": s, "teachers": sorted({x["teacher"] for x in lessons if x["subject"] == s and x["teacher"]})} for s in found]


def close_foreign_queues(db) -> None:
    """Очереди, которые раньше мог открыть любой студент от имени преподавателя, закрываем при запуске."""
    for r in db.execute("SELECT r.id, u.* FROM receptions r JOIN users u ON u.id=r.host_id WHERE r.state<>'done' AND r.by_teacher=0").fetchall():
        if not split.is_elder(r):
            db.execute("UPDATE receptions SET state='done' WHERE id=?", (r[0],))


@app.get("/api/receptions/subjects")
def reception_subjects(u=Depends(opener)):
    """Из чего выбирать предмет и преподавателя. null: расписание недоступно, преподаватель вписывает предмет сам."""
    return defences(u)


@app.get("/api/receptions/groups")
def reception_groups(u=Depends(opener)):
    """Группы преподавателя и что он в них принимает. subjects=null: расписание недоступно."""
    found = [(g, defences({**dict(u), "grp": g})) for g in univer.groups_of(u) or [u["grp"]] if g]
    return [{"grp": g, "subjects": d and [x["subject"] for x in d]} for g, d in found if d is None or d]


@app.post("/api/receptions")
def create_reception(x: NewReception, u=Depends(opener), db=Depends(get_db)):
    begin = 0
    if x.day or x.start:
        try:
            begin = topics.moment(x.day.isoformat(), x.start)
        except (AttributeError, ValueError) as e:
            raise HTTPException(400, "Укажите дату и время приёма") from e
        if begin <= now():
            raise HTTPException(400, "Это время уже прошло. Выберите будущее или начните сейчас")
        if begin > now() + 90 * 86400:
            raise HTTPException(400, "Запланировать приём можно не дальше чем на три месяца")
    until = (begin or now()) + x.minutes * 60
    grps = list(dict.fromkeys(x.groups)) or [x.grp or u["grp"]]
    if u["role"] == "teacher":  # назваться другим преподавателем нельзя
        x.teacher = u["name"] if u["space"] != "real" else u["person"]
    if not grps[0]:
        raise HTTPException(409, "Сначала выберите группу")
    if u["role"] != "teacher" and grps != [u["grp"]]:
        raise HTTPException(403, "Староста открывает приём только для своей группы")
    for grp in grps:
        allowed = split.defended(grp)
        if allowed is not None and x.subject.strip() not in allowed:
            raise HTTPException(409, f"Записываются только на защиту практик и лабораторных, а по этому предмету их нет в расписании группы {short([grp])}")
        if u["role"] == "teacher" and allowed is not None and x.subject.strip() not in [d["subject"] for d in defences({**dict(u), "grp": grp}) or []]:
            raise HTTPException(403, f"По расписанию практики и лабораторные по этому предмету у группы {short([grp])} ведёте не вы")
    if u["role"] != "teacher":  # имя преподавателя староста выбирает из расписания, вписать любое нельзя
        known = defences(u)
        if known is None:
            raise HTTPException(503, "Расписание сейчас недоступно, поэтому приём может открыть только преподаватель")
        if not any(d["subject"] == x.subject.strip() and x.teacher.strip() in d["teachers"] for d in known):
            raise HTTPException(409, "По расписанию этот преподаватель не ведёт у группы практики или лабораторные по этому предмету")
    x.room = valid_room(x.room, grps)
    with tx(db):
        expire(db, u["space"])
        # второй очереди к тому же преподавателю не заводим, а открываем ту, что уже есть
        for old in db.execute("SELECT * FROM receptions WHERE space=? AND subject=? AND state<>'done' AND until_at>?"
                              " AND (subgroup=? OR subgroup=0 OR ?=0)", (u["space"], x.subject.strip(), now(), x.subgroup, x.subgroup)).fetchall():
            has = groups_in(old)
            if univer.initials(old["teacher"]) != univer.initials(x.teacher) or not set(has) & set(grps):
                continue
            if until <= (old["start_at"] or old["created_at"]) or old["until_at"] <= (begin or now()):
                continue  # другое время, значит другой приём: сегодняшний не мешает запланировать следующий
            if set(grps) <= set(has):
                return {"code": old["code"], "existing": True}
            # приём для одной группы расширяем до нескольких, пока идёт запись: порядок ещё не определён, никто ничего не теряет
            if old["host_id"] != u["id"] or old["state"] != "signup" or old["subgroup"] != x.subgroup:
                raise HTTPException(409, f"По этому предмету уже открыт приём: {short(has)}. Завершите его или выберите другую группу")
            both = sorted({*has, *grps})
            db.execute("UPDATE receptions SET grp=?, grps=?, room=?, until_at=? WHERE id=?",
                       (both[0], f",{','.join(both)},", x.room.strip(), max(old["until_at"], until), old["id"]))
            return {"code": old["code"], "added": short([g for g in both if g not in has])}
        active = db.execute("SELECT COUNT(*) c FROM receptions WHERE host_id=? AND state<>'done' AND until_at>?",
                            (u["id"], now())).fetchone()["c"]
        limit = 30 if u["space"] == shared_room(db) else 5  # в общей комнате один преподаватель на всех гостей
        if active >= limit:
            raise HTTPException(409, "У вас уже слишком много открытых приёмов, завершите лишние")
        rid = add_reception(db, u["space"], u["id"], u["role"] == "teacher", grps[0], x.subgroup, x.teacher.strip(),
                            x.subject.strip(), x.room.strip(), until)
        if begin:
            db.execute("UPDATE receptions SET start_at=? WHERE id=?", (begin, rid))
        if len(grps) > 1:
            db.execute("UPDATE receptions SET grps=? WHERE id=?", (f",{','.join(grps)},", rid))
    return {"code": db.execute("SELECT code FROM receptions WHERE id=?", (rid,)).fetchone()["code"]}


@app.get("/api/receptions/{code}")
def get_reception(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    return public(db, reception(db, code, u), u)


@app.post("/api/receptions/{code}/join")
def join(code: str, x: Join, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        r = reception(db, code, u)
        if no := refusal(r, u):
            raise HTTPException(*no)
        late = int(r["state"] == "live")
        pos = None
        if r["state"] == "live":
            pos = db.execute("SELECT COALESCE(MAX(pos),0)+1 p FROM entries WHERE reception_id=?", (r["id"],)).fetchone()["p"]
        db.execute("INSERT OR IGNORE INTO entries(reception_id,user_id,name,work,ticket,late,pos) VALUES(?,?,?,?,?,?,?)",
                   (r["id"], u["id"], u["name"], x.work.strip(), secrets.token_hex(4), late, pos))
        if late:
            advance(db, r["id"])
        return public(db, r, u)


@app.post("/api/receptions/{code}/draw")
def draw(code: str, u=Depends(auth.current_user), db=Depends(get_db)):
    with tx(db):
        r = reception(db, code, u)
        if r["host_id"] != u["id"]:
            raise HTTPException(403, "Это может только тот, кто открыл приём")
        if r["state"] != "closed":
            raise HTTPException(409, "Жребий бывает один раз, после закрытия записи")
        for i, e in enumerate(queue.draw(line(db, r["id"])), 1):
            db.execute("UPDATE entries SET pos=?, drawn_pos=? WHERE id=?", (i, i, e["id"]))
        db.execute("UPDATE receptions SET state='live' WHERE id=?", (r["id"],))
        advance(db, r["id"])
        return public(db, reception(db, code, u), u)


@app.post("/api/receptions/{code}/{action}")
def act(code: str, action: Literal["leave", "yield", "finished", "close", "skip", "end", "extend"],
        entry: Annotated[int | None, Body(embed=True)] = None, u=Depends(auth.current_user), db=Depends(get_db)):
    """entry: кого человек видел отвечающим, когда нажал «Принято» или «Не подошёл»."""
    with tx(db):
        r = reception(db, code, u)
        mine = db.execute("SELECT * FROM entries WHERE reception_id=? AND user_id=?", (r["id"], u["id"])).fetchone()
        current = db.execute("SELECT * FROM entries WHERE reception_id=? AND state='now'", (r["id"],)).fetchone()
        host = r["host_id"] == u["id"]
        if action in ("close", "skip", "end", "extend") and not host:
            raise HTTPException(403, "Это может только тот, кто открыл приём")
        if action in ("leave", "yield") and not mine:
            raise HTTPException(409, "Вас нет в этой очереди")
        if action in ("finished", "skip") and entry and (not current or current["id"] != entry):
            # студент и преподаватель нажали одновременно: второе нажатие не должно задеть следующего
            raise HTTPException(409, "Очередь уже сдвинулась, посмотрите, кто отвечает сейчас")
        if action == "close":
            if r["state"] != "signup":
                raise HTTPException(409, "Запись уже закрыта")
            if not db.execute("SELECT 1 FROM entries WHERE reception_id=?", (r["id"],)).fetchone():
                raise HTTPException(409, "Ещё никто не записался")
            db.execute("UPDATE receptions SET state='closed' WHERE id=?", (r["id"],))
            # кого в прошлый раз не успели принять не по их вине, идут первыми
            for grp in groups_in(r):  # у каждой группы свой прошлый приём
                db.execute("""UPDATE entries SET prio=1 WHERE reception_id=? AND user_id IN (
                    SELECT e.user_id FROM entries e JOIN users u ON u.id=e.user_id WHERE u.grp=? AND e.state<>'done' AND e.late=0 AND e.reception_id=?)""",
                           (r["id"], grp, previous(db, r, grp)))
        elif action == "leave":
            if r["state"] == "closed":
                raise HTTPException(409, "Список закрыт. Выйти можно после жребия")
            if mine["state"] != "done":
                db.execute("DELETE FROM entries WHERE id=?", (mine["id"],))
        elif action == "yield":
            if r["state"] != "live" or mine["state"] == "done":
                raise HTTPException(409, "Сейчас уступать нечего")
            to_end(db, r["id"], mine["id"], 2)
        elif action == "skip":
            if not current:
                raise HTTPException(409, "Сейчас никто не отвечает")
            to_end(db, r["id"], current["id"], 3)
        elif action == "finished":
            if not current or not (host or current["user_id"] == u["id"]):
                raise HTTPException(409, "Сейчас отвечает другой человек")
            db.execute("UPDATE entries SET state='done', done_at=? WHERE id=?", (time.time_ns() // 1000, current["id"]))
        elif action == "end":
            finish(db, r["id"])
        elif action == "extend":
            if r["state"] == "done":
                raise HTTPException(409, "Приём уже закончился, откройте новый")
            until = max(r["until_at"], now()) + EXTRA
            if until > max(r["start_at"], now()) + 12 * 3600:
                raise HTTPException(409, "Дольше продлить нельзя")
            db.execute("UPDATE receptions SET until_at=? WHERE id=?", (until, r["id"]))
        r = reception(db, code, u)
        if r["state"] == "live":
            advance(db, r["id"])
        return public(db, r, u)


# ---------- справочник и страница ----------
@app.get("/api/directory")
def directory():
    return DIRECTORY


@app.get("/api/directory/answer")
def directory_answer(q: str = Query(min_length=2, max_length=200), u=Depends(auth.current_user)):
    """Поиск в «Справке» ничего не нашёл: готовый ответ бота. Пустой text значит, что и бот не знает. Нейросеть здесь не спрашиваем."""
    text, rows = answers.answer(q)
    if text == answers.unknown(answers.clean(q)):
        text, rows = "", []
    return {"text": text, "links": [{"text": b["text"], "url": b["url"]} for row in rows for b in row if b["type"] == "link"]}


@app.get("/")
def page():
    return FileResponse(config.ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")
