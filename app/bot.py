"""Чат-бот MAX: принимает события и отвечает на них.

Бот ничего не присылает сам: каждое сообщение это ответ на команду, кнопку или добавление в чат. Рассылки
и сервисные уведомления по правилам MAX (п. 1.5) требуют договора.

На вопросы обычными словами отвечает по справочнику, см. answers.py.
В общем чате бот реагирует только на команды с «/» и на своё имя и показывает лишь то, что можно видеть
всей группе: расписание и открытые приёмы без имён студентов. Чужие сообщения не хранит.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import ssl
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta

import httpx
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from . import ai, alerts, answers, auth, chats, config, llm, places, queue, rating, schedule, split as labs, talk, topics, univer
from .db import connect

log = logging.getLogger("bot")
router = APIRouter()
PATH = "/api/bot/webhook"
EVENTS = ["bot_started", "message_created", "message_callback", "bot_added", "bot_removed"]
COMMANDS = [("today", "Пары сегодня"), ("tomorrow", "Пары завтра"), ("now", "Что идёт сейчас"), ("queue", "Открытые приёмы"),
            ("notices", "Объявления преподавателей"),
            ("chat", "Чат моей группы"), ("find", "Поиск по справочнику"), ("group", "Выбрать группу"), ("help", "Что умеет бот")]
WORDS = {"today": "сегодня расписание пары", "tomorrow": "завтра", "now": "сейчас", "queue": "приём прием приёмы приемы очередь",
         "notices": "объявления объявление", "chat": "чат", "find": "найти справка поиск справочник", "group": "группа привязать", "unlink": "отвязать",
         "help": "помощь start начать старт привет меню команды"}
ALIAS = {w: k for k, words in WORDS.items() for w in [k, *words.split()]}
DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
WEEKS = ("week", "thisweek", "nextweek")
AHEAD = {"today": 0, "now": 0, "tomorrow": 1, "after": 2}
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
flood = auth.Limiter(30, 60)
warned = auth.Limiter(1, 60)  # о частых сообщениях говорим раз в минуту
LONG = 500  # длиннее не читаем: вопрос боту это одна-две фразы
_asking: dict[int, threading.Lock] = {}  # вопросы одного человека нейросети идут по очереди
_seen: OrderedDict = OrderedDict()
_lock = threading.Lock()
_http: httpx.Client | None = None


class ApiError(Exception):
    pass


# ---------- связь с MAX ----------
def enabled() -> bool:
    return bool(config.BOT_TOKEN and config.PUBLIC_URL.startswith("https://"))


def secret() -> str:
    """Секрет webhook выводим из токена, чтобы не заводить ещё одну настройку."""
    return hmac.new(config.BOT_TOKEN.encode(), b"webhook", hashlib.sha256).hexdigest()


def call(method: str, path: str, **kwargs) -> dict:
    global _http
    if _http is None:
        tls = ssl.create_default_context()
        tls.load_verify_locations(config.ROOT / "app" / "max_root_ca.pem")  # сертификат API выдан центром Минцифры
        _http = httpx.Client(base_url=config.MAX_API_URL, headers={"Authorization": config.BOT_TOKEN}, verify=tls, timeout=20)
    for attempt in (1, 2):
        try:
            r = _http.request(method, path, **kwargs)
        except httpx.HTTPError as e:
            raise ApiError(f"{method} {path}: {type(e).__name__}") from e
        if r.status_code != 429 or attempt == 2:
            break
        time.sleep(1)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.is_error or body.get("success") is False:  # часть методов сообщает об ошибке с HTTP 200
        raise ApiError(f"{method} {path}: {r.status_code} {body.get('code') or ''}")
    return body


def subscribe(fresh: bool) -> None:
    """Подписка на события. fresh: при запуске ставим заново, вдруг сменился токен, а с ним и секрет."""
    url = config.PUBLIC_URL + PATH
    have = any(s.get("url") == url for s in call("GET", "/subscriptions").get("subscriptions") or [])
    if have and not fresh:
        return
    if have:
        call("DELETE", "/subscriptions", params={"url": url})
    call("POST", "/subscriptions", json={"url": url, "secret": secret(), "update_types": EVENTS})
    log.warning("бот подписан на события")
    try:
        call("PATCH", "/me/commands", json={"commands": [{"name": n, "description": d} for n, d in COMMANDS]})
    except ApiError as e:
        log.warning("список команд не обновлён: %s", e)


async def keep_subscribed() -> None:
    """MAX снимает подписку после восьми часов без ответа, поэтому раз в час проверяем её."""
    fresh = True
    while True:
        try:
            await asyncio.to_thread(subscribe, fresh)
            fresh, pause = False, 3600
        except Exception as e:  # сеть или MAX недоступны: сайт работает и без бота
            log.warning("подписка бота не удалась: %s", e)
            pause = 60
        await asyncio.sleep(pause)


def repeated(update: dict) -> bool:
    """MAX повторяет событие, если не дождался ответа."""
    key = hashlib.sha256(json.dumps(update, sort_keys=True).encode()).digest()
    with _lock:
        if key in _seen:
            return True
        _seen[key] = True
        if len(_seen) > 10_000:
            _seen.popitem(last=False)
    return False


@router.post(PATH)
async def webhook(request: Request, jobs: BackgroundTasks, x_max_bot_api_secret: str = Header("")):
    if not config.BOT_TOKEN or not hmac.compare_digest(x_max_bot_api_secret.encode(), secret().encode()):
        raise HTTPException(403)
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > 1_000_000:
            raise HTTPException(413)
    try:
        update = json.loads(raw)
    except ValueError as e:
        raise HTTPException(400) from e
    if isinstance(update, dict) and not repeated(update):
        jobs.add_task(handle, update)  # сначала отвечаем MAX, потом работаем
    return {"ok": True}


# ---------- кнопки ----------
def cb(text: str, payload: str) -> dict:
    return {"type": "callback", "text": text, "payload": payload}


def app_button(text: str, payload: str = "") -> dict:
    return {"type": "open_app", "text": text, "web_app": config.BOT_NAME, **({"payload": payload} if payload else {})}


def ideas() -> list[list[dict]]:
    """Что нажать, если не знаешь, о чём спросить. Кнопка отправляет тот же вопрос, что и человек."""
    return [[cb("Условия ПГАС", "условия ПГАС"), cb("Пересдачи", "сколько раз можно пересдать")], [cb("Граф знаний", "граф"), cb("Тесты и рейтинг", "тесты")]]


def menu(private: bool, extra: list | None = None) -> list[list[dict]]:
    rows = list(extra or [])
    rows += [[cb("Сегодня", "today"), cb("Завтра", "tomorrow")], [cb("Сейчас", "now"), cb("Приёмы", "queue")]]
    if private:
        rows.append([cb("Чат группы", "chat"), cb("Группа", "group")])
        rows.append([cb("Справочник ВятГУ", "справочник")])
    if config.BOT_NAME:
        rows.append([app_button("Открыть ВятГУру")])
    return rows


def body(text: str, rows: list) -> dict:
    # без format: названия предметов и чатов не должны превращаться в разметку
    return {"text": text[:3900], "attachments": [{"type": "inline_keyboard", "payload": {"buttons": rows}}] if rows else []}


def send(chat_id: int, text: str, rows: list) -> None:
    call("POST", "/messages", params={"chat_id": chat_id}, json=body(text, rows))


class Reply:
    """Один ответ на сообщение. Пока думает нейросеть, в чате стоит «Думаю…», потом это же сообщение становится ответом."""

    def __init__(self, chat_id: int):
        self.chat_id, self.mid = chat_id, None

    def think(self) -> None:
        try:
            sent = call("POST", "/messages", params={"chat_id": self.chat_id}, json=body("Думаю…", []))
            self.mid = ((sent.get("message") or {}).get("body") or {}).get("mid")
        except ApiError:
            pass  # без пометки обойдёмся, ответ важнее

    def send(self, text: str, rows: list) -> None:
        if self.mid:
            try:
                call("PUT", "/messages", params={"message_id": self.mid}, json=body(text, rows))
                return
            except ApiError as e:
                log.warning("не удалось заменить «Думаю…»: %s", e)
                try:
                    call("DELETE", "/messages", params={"message_id": self.mid})
                except ApiError:
                    pass
        send(self.chat_id, text, rows)


# ---------- события ----------
def handle(update: dict) -> None:
    db = connect()
    try:
        kind = update.get("update_type")
        if kind == "bot_started":
            who = person(db, update["user"])
            send(update["chat_id"], *hello(who))
        elif kind == "bot_added" and not update.get("is_channel"):
            send(update["chat_id"], *added(db, update["chat_id"], update["user"]))
        elif kind == "bot_removed":
            forget(db, update["chat_id"])
        elif kind == "message_created":
            on_message(db, update["message"])
        elif kind == "message_callback":
            on_button(db, update["callback"], update.get("message"))
    except ApiError as e:
        log.warning("MAX не принял ответ: %s", e)
    except Exception:  # одно плохое событие не должно мешать остальным
        log.exception("событие %s не обработано", update.get("update_type"))
    finally:
        db.close()


def calm(user_id, limit: auth.Limiter | None = None) -> bool:
    limit = limit or flood
    try:
        limit.check(str(user_id))
    except HTTPException:
        return False
    limit.add(str(user_id))
    return True


def on_message(db, m: dict) -> None:
    sender, to = m.get("sender") or {}, m.get("recipient") or {}
    content = m.get("body") or {}
    if to.get("chat_type") == "dialog" and not content.get("text") and (m.get("link") or {}).get("type") == "forward":
        content = m["link"].get("message") or {}  # переслали чужое сообщение: отвечаем на его текст
    whole = " ".join((content.get("text") or "").split())
    text = whole[:LONG]
    if not sender or sender.get("is_bot") or not to.get("chat_id"):
        return
    if to.get("chat_type") == "dialog":
        if calm(sender["user_id"]):
            reply, u = Reply(to["chat_id"]), person(db, sender)
            if not text and content.get("attachments"):
                return reply.send("Я понимаю только текст: фото, голосовые, файлы и стикеры не разбираю. Напишите вопрос словами, например «условия ПГАС».", ideas() + menu(True))
            text, rows = private(db, u, text or "help", reply.think)
            if len(whole) > LONG:
                text += "\n\nСообщение длинное, я прочитал только начало. Лучше спросить одной короткой фразой."
            reply.send(text, rows)
        elif calm(sender["user_id"], warned):
            send(to["chat_id"], "Слишком много сообщений подряд. Подождите минуту и спросите снова.", [])
    elif to.get("chat_type") == "chat":
        rest = re.sub(rf"@{re.escape(config.BOT_NAME)}(?!\w)", " ", text, flags=re.I) if config.BOT_NAME else text
        called = rest != text  # имя бота может стоять и в конце вопроса
        if called:
            text = " ".join(rest.split()).strip(" ,:") or "help"
        if not called and (not text.startswith("/") or split(text)[0] is None):
            return  # обычный разговор или команда другого бота
        if calm(sender["user_id"]):
            reply = Reply(to["chat_id"])
            reply.send(*public(db, to["chat_id"], sender, text, called, reply.think))


def on_button(db, c: dict, m: dict | None) -> None:
    to = (m or {}).get("recipient") or {}
    if not calm(c["user"]["user_id"]):
        answer = {"notification": "Слишком часто, подождите минуту"}
    elif not to.get("chat_id"):
        answer = {"notification": "Это сообщение устарело, напишите боту ещё раз"}
    elif to.get("chat_type") == "dialog" and (c.get("payload") or "").startswith("ai:yes|"):
        u = person(db, c["user"])  # разрешил нейросеть под своим вопросом: сразу на него и отвечаем
        _, rows = neural(db, u, "ai:yes")
        call("POST", "/answers", params={"callback_id": c["callback_id"]}, json={"message": body("Готово, нейросеть разрешена. Отвечаю на ваш вопрос.", rows)})
        reply = Reply(to["chat_id"])
        return reply.send(*private(db, person(db, c["user"]), c["payload"].partition("|")[2], reply.think))
    elif to.get("chat_type") == "dialog":
        answer = {"message": body(*private(db, person(db, c["user"]), c.get("payload") or "help"))}
    else:
        payload = c.get("payload") or ""
        # сообщение общее, поэтому кнопкам в чате разрешены только общие ответы
        answer = {"message": body(*public(db, to["chat_id"], c["user"], "/" + payload))} if payload in ("today", "tomorrow", "now", "queue") else {
            "notification": "Эта кнопка работает только в личке с ботом"}
    call("POST", "/answers", params={"callback_id": c["callback_id"]}, json=answer)


def split(text: str) -> tuple[str | None, str]:
    """Команда и её хвост. None: первое слово не команда."""
    word, _, rest = text.lstrip("/").partition(" ")
    return ALIAS.get(word.lower().split("@")[0].strip(".,!?")), rest.strip()


# ---------- личка ----------
def person(db, user: dict):
    """Тот же человек, что и в мини-приложении: ключ у обоих id профиля MAX."""
    find = lambda: db.execute("SELECT * FROM users WHERE max_id=?", (str(user["user_id"]),)).fetchone()  # noqa: E731
    row = find()
    if not row:
        name = " ".join(filter(None, (user.get("first_name"), user.get("last_name"))))[:80] or "Студент"
        db.execute("INSERT INTO users(max_id,name,created_at) VALUES(?,?,?) ON CONFLICT(max_id) DO NOTHING",
                   (str(user["user_id"]), name, int(time.time())))
        row = find()
    return row


def hello(u) -> tuple[str, list]:
    text = ("Здравствуйте! Я ВятГУру, помощник студентов ВятГУ.\n\n"
            "Главное в приложении: граф знаний, краткие конспекты лекций и тесты с рейтингом. Оно открывается кнопкой ниже.\n\n"
            "А здесь можно спросить обычными словами:\n• условия ПГАС\n• сколько раз можно пересдать\n• как взять академ\n• пары завтра\n• где корпус 5\n\n"
            "Это студенческий проект, не официальный сервис вуза. Первым я не пишу.")
    rows = ideas() + menu(True)
    if config.BOT_NAME:
        rows = [[app_button("Открыть граф и тесты")]] + rows[:-1]
    return text + (f"\n\nВаша группа: {u['grp']}." if u["grp"] else "\n\nЧтобы видеть свои пары, напишите шифр группы, например ИВТб-1301."), rows


def private(db, u, text: str, think=None) -> tuple[str, list]:
    if text.startswith(("grp:", "sub:")):
        return choose(db, u, text)
    if text.startswith("ai:") or re.fullmatch(r"/?(как )?((включ|разреш|выключ|запрет)\w* )?нейросеть", answers.plain(text).strip(" ?!.")):
        return neural(db, u, text)
    cmd, rest = split(text)
    if cmd == "help":
        return hello(u)
    if cmd == "find":
        query = text if text.lower().startswith("справ") and rest else rest  # «справка в военкомат» ищем целиком
        return ask(db, u, u["max_id"], query or "справочник", think=think)
    if cmd == "group" and not rest:
        return ask_group(u)
    if cmd == "queue" and (not rest or text.startswith("/")):
        return my_receptions(db, u)
    if cmd == "notices" and (not rest or text.startswith("/")):
        return notices(db, u["grp"], u)
    if cmd in ("today", "tomorrow", "now", "chat") and (not rest or text.startswith("/")):
        if not u["grp"]:
            return ask_group(u)
        if cmd == "today" and rest:
            return service(db, asked_day(rest), u, u["grp"])
        if cmd == "chat":
            return my_chat(db, u)
        return lessons(db, cmd, u["grp"], u)
    if found := busy_teacher(text) or subject_teacher(u["grp"], text):
        return found, menu(True)
    day = next((i for i, d in enumerate(DAYS) if text.lower().removeprefix("в ").removeprefix("во ")[:5] == d[:5]), None)
    if day is not None and " " not in text.lower().removeprefix("в ").removeprefix("во "):
        return lessons(db, day, u["grp"], u) if u["grp"] else ask_group(u)
    try:
        found = chats.find_groups(rest if cmd == "group" else text)
    except LookupError:
        found = []
    if len(found) == 1:
        return choose(db, u, "grp:" + found[0])
    if found:
        return "Какая из них?", [[cb(g, "grp:" + g)] for g in found[:8]]
    if cmd == "group":
        return "Такой группы нет в расписании. Напишите шифр, например ИВТб-1301.", menu(True)
    what = answers.intent(text)
    if what is not None and not u["grp"] and what not in answers.TALK and what not in ("help", "queue"):
        return ask_group(u)
    return service(db, what, u, u["grp"]) or ask(db, u, u["max_id"], text, think=think)


def asked_day(rest: str) -> str | int | date:
    """«/пары завтра», «/расписание 28.12»: день стоит после команды."""
    what = answers.intent("пары " + rest)
    return "today" if what is None or what in answers.TALK or what in ("help", "queue", "chat", "notices") else what


def ask_group(u) -> tuple[str, list]:
    if u["grp"]:
        return f"Сейчас у вас {u['grp']}. Напишите шифр группы, например ИВТб-1301.", menu(True)
    try:
        names = sorted(schedule.index())
    except LookupError:
        names = []
    sample = next((g for g in names if g.startswith(("ИНБб-1", "ИВТб-1"))), names[0] if names else "")
    return ("Чтобы показать пары и приёмы, мне нужна группа. Напишите её шифр, например ИВТб-1301.\n\nНа вопросы об учёбе отвечу и без группы.",
            ([[cb(f"Посмотреть на примере {sample}"[:60], "grp:" + sample)]] if sample else []) + ideas())


def choose(db, u, payload: str) -> tuple[str, list]:
    what, value = payload[:4], payload[4:]
    if what == "sub:":
        if value in ("0", "1", "2", "3"):
            db.execute("UPDATE users SET subgroup=? WHERE id=?", (int(value), u["id"]))
        return "Запомнил. Что показать?", menu(True)
    fixed = (auth.account_of(u) or {}).get("group")
    if fixed and u["role"] != "teacher" and value != u["grp"]:
        return f"Ваша группа {u['grp']} взята из учётки ВятГУ, сменить её нельзя.", menu(True)
    try:
        if value not in schedule.index():
            return "Такой группы нет в расписании.", menu(True)
    except LookupError as e:
        return str(e), menu(True)
    if value != u["grp"]:
        db.execute("UPDATE users SET grp=?, subs='{}' WHERE id=?", (value, u["id"]))
    if u["role"] == "teacher":
        return f"Группа {value}. Что показать?", menu(True)
    return f"Группа {value}. Какая у вас подгруппа?", [[cb(x, "sub:" + x) for x in "123"], [cb("Не делимся", "sub:0")]]


def my_chat(db, u) -> tuple[str, list]:
    rows, locked = chats.for_user(db, u)
    if rows:
        return f"Чат группы {u['grp']}. Ссылка только для своих, не пересылайте её.", menu(
            True, [[{"type": "link", "text": chats.label(r)[:60], "url": r["link"]}] for r in rows[:5]])
    if locked:
        why = ("Ссылку видит преподаватель, у которого есть пары в этой группе." if u["role"] == "teacher" else
               "Ссылку видят только студенты группы. Привяжите учётку ВятГУ в приложении: Профиль, «Привязать учётку».")
        return f"Чат группы {u['grp']} есть. {why}", menu(True)
    return f"Ссылку на чат группы {u['grp']} ещё не добавили.", menu(True)


# ---------- общий чат ----------
def added(db, chat_id: int, user: dict) -> tuple[str, list]:
    row = register(db, chat_id, user)
    ready = f"Этот чат привязан к группе {row['grp']}. " if row["grp"] else (
        "Чтобы я знал, чья это группа, администратор ВятГУру пишет здесь /группа ИВТб-1301 или выбирает группу в приложении. ")
    return ("Здравствуйте, я ВятГУру. " + ready + "\n\nСделайте меня администратором чата, иначе я не увижу команды. "
            "Отвечаю только на сообщения с «/» и на вопросы, где есть моё имя: /сегодня, /завтра, /сейчас, /приём, /найти"
            + (f" или «@{config.BOT_NAME} как взять академ»" if config.BOT_NAME else "") + ". Остальную переписку не храню.",
            menu(False) if row["grp"] else [])


def register(db, chat_id: int, user: dict):
    """Находит или заводит строку чата. Название и ссылку берём у MAX, если он их отдаёт."""
    find = lambda: db.execute("SELECT * FROM group_chats WHERE chat_id=?", (chat_id,)).fetchone()  # noqa: E731
    row = find()
    if row and row["grp"]:
        return row
    try:
        info = call("GET", f"/chats/{chat_id}")
    except ApiError as e:
        log.warning("сведения о чате не получены: %s", e)
        info = {}
    title = (info.get("title") or "")[:80]
    try:
        link = chats.clean_link(info.get("link") or "")
    except ValueError:
        link = ""
    known = db.execute("SELECT * FROM group_chats WHERE space='real' AND link=? AND link<>'' AND chat_id IS NULL", (link,)).fetchone()
    if known:  # ссылку уже вписал администратор: это тот же чат
        db.execute("DELETE FROM group_chats WHERE chat_id=?", (chat_id,))
        db.execute("UPDATE group_chats SET chat_id=? WHERE id=?", (chat_id, known["id"]))
        return find()
    db.execute("INSERT INTO group_chats(chat_id,title,link,created_at) VALUES(?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET"
               " title=excluded.title, link=CASE WHEN excluded.link='' THEN link ELSE excluded.link END",
               (chat_id, title, link, int(time.time())))
    if admin(db, user):  # администратор добавил бота в чат, в названии которого есть шифр группы
        try:
            db.execute("UPDATE group_chats SET grp=? WHERE chat_id=?", (chats.group_in(title), chat_id))
        except LookupError:
            pass
    return find()


def forget(db, chat_id: int) -> None:
    """Бота убрали. Ссылка на чат остаётся верной, поэтому привязанную строку не удаляем."""
    db.execute("DELETE FROM group_chats WHERE chat_id=? AND (grp='' OR link='')", (chat_id,))
    db.execute("UPDATE group_chats SET chat_id=NULL WHERE chat_id=?", (chat_id,))


def admin(db, user: dict) -> bool:
    row = db.execute("SELECT * FROM users WHERE max_id=?", (str(user["user_id"]),)).fetchone()
    return bool(row) and chats.is_admin(row)


def public(db, chat_id: int, user: dict, text: str, called: bool = False, think=None) -> tuple[str, list]:
    cmd, rest = split(text)
    row = register(db, chat_id, user)
    if cmd == "group":
        return bind(db, row, user, rest)
    if cmd == "unlink":
        if not admin(db, user):
            return "Отвязать чат может администратор ВятГУру.", []
        db.execute("UPDATE group_chats SET grp='' WHERE id=?", (row["id"],))
        return "Чат отвязан от группы.", []
    if cmd == "find" and (not called or not rest or text.lower().startswith(("/", "найти", "поиск"))):
        return ask(db, None, user["user_id"], rest or "справочник", chat_id, think)
    if called and not text.startswith("/") and (cmd is None or rest):  # вопрос обычными словами
        if found := busy_teacher(text) or subject_teacher(row["grp"], text):
            return found, []
        what = answers.intent(text)
        if what is None or what in answers.TALK or row["grp"] and what not in ("help", "chat"):
            return service(db, what, None, row["grp"], row["subgroup"]) or ask(db, None, user["user_id"], text, chat_id, think)
        cmd = what
    if cmd == "chat":
        return "Ссылки на чаты я даю только в личке.", []
    if cmd == "help" and not row["grp"]:
        name = f"@{config.BOT_NAME} " if config.BOT_NAME else "/найти "
        return (f"Я ВятГУру, помощник студентов ВятГУ. Спросите меня прямо здесь: «{name}условия ПГАС», «{name}сколько раз можно пересдать».\n\n"
                "Пары и приёмы покажу, когда администратор ВятГУру привяжет чат к группе. Граф, конспекты и тесты в приложении."), (
                    [[app_button("Открыть граф и тесты")]] if config.BOT_NAME else [])
    if not row["grp"]:
        return "Этот чат пока не привязан к группе. Администратор ВятГУру пишет здесь: /группа ИВТб-1301", []
    if cmd == "queue":
        return receptions(db, row["grp"], None)
    if cmd == "notices":
        return notices(db, row["grp"], None)
    if cmd == "today" and rest:
        return service(db, asked_day(rest), None, row["grp"], row["subgroup"])
    if cmd in ("today", "tomorrow", "now"):
        return lessons(db, cmd, row["grp"], None, row["subgroup"])
    words = f"\n\nИли спросите словами: «@{config.BOT_NAME} как взять академ», «какие пары в пятницу», «где корпус 5»." if config.BOT_NAME else ""
    return f"Чат группы {row['grp']}. Команды: /сегодня, /завтра, /сейчас, /приём, /объявления, /найти.{words}", menu(False)


def bind(db, row, user: dict, value: str) -> tuple[str, list]:
    if not value:
        return (f"Чат привязан к группе {row['grp']}." if row["grp"] else "Напишите шифр: /группа ИВТб-1301"), menu(False) if row["grp"] else []
    try:
        by_code = chats.group_by_code(value)
        if by_code:
            # код мог увидеть любой участник чата, поэтому увести им уже занятую группу нельзя
            if db.execute("SELECT 1 FROM group_chats WHERE space='real' AND grp=? AND id<>?", (by_code, row["id"])).fetchone() or row["grp"]:
                return "Чат у этой группы уже есть. Заменить его может администратор ВятГУру.", []
            grp = by_code
        elif admin(db, user):
            grp = chats.one_group(value)
        else:
            return "Привязать чат может администратор ВятГУру или тот, кому он дал код: /группа КОД", []
    except ValueError as e:
        return f"Не получилось: {e}.", []
    except LookupError as e:
        return str(e), []
    db.execute("UPDATE group_chats SET grp=? WHERE id=?", (grp, row["id"]))
    note = "" if row["link"] else "\n\nСсылку на чат MAX мне не отдал, её вписывает администратор в приложении."
    return f"Готово, это чат группы {grp}.{note}", menu(False)


# ---------- ответы ----------
def title_of(d: date) -> str:
    return f"{DAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}"


def my_period(db, grp: str, u, subgroup: int, d: date) -> tuple[dict, list[dict]]:
    """Две недели расписания вокруг дня и пары, которые касаются спросившего."""
    subs = json.loads(u["subs"]) if u else {}
    s = schedule.for_group(grp, d)
    try:
        s["lessons"] = labs.apply(db, "real", grp, s["lessons"])
    except LookupError:  # деление требует расписания за семестр, без него показываем как у вуза
        pass
    teacher = u is not None and u["role"] == "teacher"
    return s, [x for x in s["lessons"] if (univer.owns(u, x) if teacher else schedule.is_mine(x, u["subgroup"] if u else subgroup, subs))]


def week(db, what: str, grp: str, u, subgroup: int) -> str:
    """Пары на неделю, по строке на пару. week: семь дней с сегодняшнего."""
    today = schedule.today()
    first = today + timedelta(days=7 - today.weekday() if what == "nextweek" else 0)
    days = [first + timedelta(days=i) for i in range(7 - today.weekday() if what == "thisweek" else 7)]
    s, mine, parts, known = None, [], [], False
    for d in days:
        if not s or not s["from"] <= d.isoformat() <= s["to"]:
            try:
                s, mine = my_period(db, grp, u, subgroup, d)
            except LookupError as e:
                return str(e.args[0] if e.args else "Расписание сейчас недоступно")
        if not s["from"] <= d.isoformat() <= s["to"]:
            continue
        known = True
        found = [f"{x['start']}  " + ", ".join(filter(None, (x["subject"], x["kind"].lower(), x["room"], f"подгруппа {x['sub']}" if x["sub"] else "")))
                 for x in mine if x["date"] == d.isoformat()]
        if found:
            parts.append(title_of(d).capitalize() + "\n" + "\n".join(found))
    head = f"{grp}\n{days[0].day} {MONTHS[days[0].month - 1]} – {days[-1].day} {MONTHS[days[-1].month - 1]}\n\n"
    return head + ("\n\n".join(parts) or ("Пар нет." if known else "Расписания на эти дни на сайте ВятГУ пока нет."))


def lessons(db, what, grp: str, u, subgroup: int = 0) -> tuple[str, list]:
    """what: today, tomorrow, now, номер дня недели, число или неделя целиком. u=None: ответ для общего чата."""
    today, rows = schedule.today(), menu(u is not None)
    if what == "nodate":
        return "Такого числа в календаре нет. Напишите, например: пары 28 декабря.", rows
    if what in WEEKS:
        return week(db, what, grp, u, subgroup), rows
    day = what if isinstance(what, date) else today + timedelta(days=1 if what == "tomorrow" else 0 if isinstance(what, str) else (what - today.weekday()) % 7)
    teacher = u is not None and u["role"] == "teacher"
    period = lambda d: my_period(db, grp, u, subgroup, d)  # noqa: E731

    try:
        s, mine = period(day)
    except LookupError as e:
        return str(e.args[0] if e.args else "Расписание сейчас недоступно"), rows
    now, known = int(time.time()), topics.titles(db, "real", grp)

    def show(x: dict) -> str:
        about = [x["kind"], x["room"], "" if teacher else x["teacher"], f"подгруппа {x['sub']}" if x["sub"] else ""]
        topic = known.get((x["date"], x["start"], x["subject"], x["sub"]))
        return (f"{x['start']}–{x['end']}  {x['subject']}\n" + ", ".join(filter(None, about))
                + (f"\nТема: {topic['title']}" if topic and topic["start_at"] <= now else ""))

    if what == "now":
        live = [x for x in mine if topics.moment(x["date"], x["start"]) <= now < topics.moment(x["date"], x["end"])]
        later = [x for x in mine if topics.moment(x["date"], x["start"]) > now]
        if not later and s.get("next"):  # двухнедельный файл кончился, а следующая пара уже в новом
            try:
                later = [x for x in period(date.fromisoformat(s["next"]))[1] if topics.moment(x["date"], x["start"]) > now]
            except LookupError:
                pass
        nearest = [x for x in later if (x["date"], x["start"]) == (later[0]["date"], later[0]["start"])]
        text = "Сейчас идёт:\n\n" + "\n\n".join(map(show, live)) if live else "Сейчас пар нет."
        if nearest:
            d = date.fromisoformat(nearest[0]["date"])
            text += f"\n\nДальше{'' if d == today else ', ' + title_of(d)}:\n\n" + "\n\n".join(map(show, nearest))
        return f"{grp}\n{text}", rows
    head = {"today": "Сегодня, ", "tomorrow": "Завтра, "}.get(what, "") + title_of(day)
    if not s["from"] <= day.isoformat() <= s["to"]:
        return f"{grp}\n{head}\n\nРасписания на этот день на сайте ВятГУ пока нет.", rows
    found = [show(x) for x in mine if x["date"] == day.isoformat()]
    return f"{grp}\n{head[0].upper() + head[1:]}\n\n" + ("\n\n".join(found) or ("Ваших пар нет." if teacher else "Пар нет.")), rows


def my_receptions(db, u) -> tuple[str, list]:
    """Только для лички. Кто вошёл в демо из MAX, видит и очереди своей демо-комнаты, с пометкой."""
    guest = auth.demo_guest(db, "max:" + str(u["max_id"]))
    if not guest:
        if not u["grp"]:
            return ask_group(u)
        text, rows = receptions(db, u["grp"], u)
        if not u["account"] and auth.test_accounts():
            text += "\n\nПриёмы из тестового входа здесь видны, если войти тестовым логином в приложении внутри MAX. Если вошли в браузере, смотрите там вкладку «Приём»."
        return text, rows
    text, rows = receptions(db, guest["grp"], guest, f"ДЕМО, люди вымышлены. Вы вошли как {guest['name']}.")
    if u["account"] and u["grp"]:  # настоящие приёмы первыми, демо их не заменяет
        real, real_rows = receptions(db, u["grp"], u)
        return real + "\n\n" + text, real_rows[:-len(menu(True))] + rows
    return text, rows


def receptions(db, grp: str, u, demo: str = "") -> tuple[str, list]:
    """Открытые приёмы группы. В общий чат имена и места в очереди не попадают."""
    space, title = u["space"] if demo else "real", demo or grp
    found = db.execute("SELECT * FROM receptions WHERE space=? AND (grp=? OR instr(grps, ','||?||',')>0 OR host_id=?) AND state<>'done' AND until_at>? ORDER BY until_at LIMIT 8",
                       (space, grp, grp, u["id"] if demo else 0, int(time.time()) - queue.OVERTIME)).fetchall()
    if u is not None and u["role"] == "teacher":
        found = [r for r in found if univer.own_queue(u, r)]
    if not found:
        return f"{title}\nОткрытых приёмов сейчас нет.", menu(u is not None)
    parts, rows = [], []
    for r in found:
        left = db.execute("SELECT * FROM entries WHERE reception_id=? AND state<>'done' ORDER BY state='now' DESC, pos, id", (r["id"],)).fetchall()
        until = "до " + time.strftime("%H:%M", time.gmtime(r["until_at"] + 3 * 3600))
        if r["start_at"] > time.time():
            until = time.strftime("%d.%m в %H:%M, ", time.gmtime(r["start_at"] + 3 * 3600)) + until
        state = {"signup": "идёт запись", "closed": "скоро жребий", "live": "приём идёт"}[r["state"]]
        text = (f"{r['subject']}, {r['teacher']}\n{r['room']}, {until}" + (f", подгруппа {r['subgroup']}" if r["subgroup"] else "")
                + f"\nВ очереди {len(left)}, {state}")
        place = next((i for i, e in enumerate(left, 1) if u is not None and e["user_id"] == u["id"]), 0)
        if place:
            text += "\nВы записаны" + ((": сейчас ваша очередь" if left[place - 1]["state"] == "now" else f": вы {place}-й по счёту")
                                       if r["state"] == "live" else ", место решит жребий")
        parts.append(text)
        if config.BOT_NAME:
            rows.append([app_button(f"{'Демо, очередь' if demo else 'Очередь'}: {r['subject']}"[:60], (space if demo else "") + "q_" + r["code"])])
    return f"{title}\n\n" + "\n\n".join(parts), menu(u is not None, rows)


def from_admin(db, topic: str = "") -> str:
    """Что администратор сейчас сообщает всем: сбой висит до «снова работает», прочее два дня. topic: danger или outage."""
    seen, parts, now = set(), [], int(time.time())
    for r in db.execute("SELECT * FROM alerts WHERE space='real' AND created_at>? ORDER BY id DESC LIMIT 50", (now - alerts.KEEP,)):
        old = r["about"] in seen or r["state"] != "down" and r["created_at"] < now - 2 * 86400
        if r["about"]:
            seen.add(r["about"])
        if not old and (not topic or not r["about"] or (r["about"] == "drone") == (topic == "danger")):
            parts.append(r["text"] + time.strftime("\n%d.%m в %H:%M", time.gmtime(r["created_at"] + 3 * 3600)))
    return "Сообщения администратора:\n\n" + "\n\n".join(parts[:3]) if parts else ""


def notices(db, grp: str, u) -> tuple[str, list]:
    """Сообщения администратора и последние объявления преподавателей группе. Отвечаем на вопрос, сами не рассылаем."""
    call, (text, rows) = from_admin(db), group_notices(db, grp, u)
    return "\n\n".join(filter(None, (call, text))), rows


def group_notices(db, grp: str, u) -> tuple[str, list]:
    """Личные объявления и файлы только в приложении."""
    if u is not None and not grp:
        return ask_group(u)
    if u is not None and not chats.confirmed(u):  # группу мог выбрать кто угодно
        return "Объявления группы вижу только у студентов с учёткой ВятГУ. Привяжите её в приложении.", menu(True)
    found = db.execute("SELECT n.*, (SELECT COUNT(*) FROM notice_files f WHERE f.notice_id=n.id) files FROM notices n WHERE space='real' AND grp=?"
                       " AND to_person='' AND created_at>? AND created_at<=? ORDER BY created_at DESC LIMIT 3", (grp, int(time.time()) - 14 * 86400, int(time.time()))).fetchall()
    parts = []
    for r in found:
        about = [r["author"], time.strftime("%d.%m в %H:%M", time.gmtime(r["created_at"] + 3 * 3600)), f"подгруппа {r['subgroup']}" if r["subgroup"] else "",
                 f"файлов в приложении: {r['files']}" if r["files"] else ""]
        parts.append(r["text"] + "\n" + ", ".join(filter(None, about)))
    return f"{grp}\n" + ("Объявления преподавателей:\n\n" + "\n\n".join(parts) if parts else "За две недели объявлений не было."), menu(u is not None)


STUDY = {
    "graph": "Граф знаний это карта тем по предметам: видно, какая тема на какую опирается. У темы открывается конспект, а по нему тест. "
             "Темы, которые в тесте не дались, краснеют: их стоит повторить.\n\nОн в приложении ВятГУру, вкладка «Граф».",
    "notes": "Конспекты лежат в приложении ВятГУру на графе: нажмите на тему, и откроется конспект. Часть собрана нейросетью по лекциям из Moodle, свой конспект тоже можно добавить. По каждому есть тест.",
    "tests": f"Тест собирается по конспекту темы: откройте тему на графе и нажмите «Тест по теме». Верный ответ с первой попытки даёт {rating.PAY[0]} балла, со второй {rating.PAY[1]}, с третьей {rating.PAY[2]}. "
             "После теста видно, что повторить.\n\nТесты в приложении ВятГУру, вкладка «Граф».",
    "rating": f"Рейтинг считается по тестам: {rating.PAY[0]} балла за верный ответ с первой попытки, {rating.PAY[1]} со второй, {rating.PAY[2]} с третьей. За одну тему можно набрать до {rating.PER_TOPIC} баллов, за день до {rating.PER_DAY}. "
              "Место видно в своей группе и на потоке.\n\nЭто рейтинг ВятГУру, на оценки в вузе он не влияет.",
}


def service(db, what, u, grp: str, subgroup: int = 0) -> tuple[str, list] | None:
    """Вопрос словами о том, что бот и так умеет: пары, приёмы. u=None: ответ для общего чата."""
    private_chat = u is not None
    if what is None:
        return None
    if what in answers.SMALL_TALK:
        return answers.SMALL_TALK[what], menu(True) if private_chat else []
    if what == "mygroup":
        if not private_chat:
            return (f"Это чат группы {grp}." if grp else "Этот чат пока не привязан к группе.") + " Вашу личную группу подскажу в личке.", []
        if not grp:
            return "Группу вы ещё не выбрали. Напишите её шифр, например ИВТб-1301.", menu(True)
        source = "взята из учётки ВятГУ" if (auth.account_of(u) or {}).get("group") else "вы выбрали сами"
        return f"Ваша группа: {grp}" + (f", подгруппа {u['subgroup']}" if u["subgroup"] else "") + f". Её {source}.", menu(True)
    if what == "date":
        return f"Сегодня {title_of(schedule.today())}, в Кирове {time.strftime('%H:%M', time.gmtime(time.time() + 3 * 3600))}.", menu(True) if private_chat else []
    if what == "model":
        return ("На частые вопросы отвечаю готовыми выдержками из документов и справочника ВятГУ, источник стоит под ответом. "
                + (f"На остальное может ответить нейросеть, это {llm.label()}, но только если вы её разрешили: напишите «нейросеть». Она может ошибаться."
                   if llm.enabled() else "Нейросеть сейчас не подключена.")), menu(True) if private_chat else []
    if what in STUDY:
        opened = [[app_button("Открыть граф и тесты")]] if config.BOT_NAME else []
        return STUDY[what], opened + ideas() if private_chat else opened
    if what == "rooms":
        return ("Свободные аудитории показывает приложение ВятГУру: внизу «Справка», потом «Свободные аудитории». Там выбирают корпус, день и пары.",
                menu(True) if private_chat else [[app_button("Открыть ВятГУру")]] if config.BOT_NAME else [])
    if what == "bells":
        return "Звонки в ВятГУ:\n" + "\n".join(f"{i} пара  {a}–{b}" for i, (a, b) in enumerate(places.SLOTS, 1)), menu(True) if private_chat else []
    if what in ("danger", "outage"):
        return from_admin(db, what) or (
            "Администратор ВятГУру об опасности не сообщал. Это не значит, что её нет: следите за официальными сообщениями и следуйте указаниям сотрудников университета."
            if what == "danger" else "О сбое администратор ВятГУру не сообщал. Если не открывается приложение, закройте его и откройте снова. Если не пускает в кабинет или Moodle, напишите мне «забыл пароль».\n\nТехническая поддержка ВятГУ: (8332) 742-996, tech_support@vyatsu.ru."), menu(True) if private_chat else []
    if what == "help":
        return hello(u)
    if what == "chat":
        return my_chat(db, u)
    if what == "queue":
        return my_receptions(db, u) if private_chat else receptions(db, grp, None)
    if what == "notices":
        return notices(db, grp, u)
    if what == "after":
        what = (schedule.today().weekday() + 2) % 7
    return lessons(db, what, grp, u, subgroup)


def busy_teacher(text: str) -> str | None:
    """«Занятость преподавателя Иванова на понедельник»: пары из таблиц занятости ВятГУ. None: спросили о другом."""
    asked = answers.about_teacher(text)
    guess = None if asked else answers.where_is(text)  # фамилия без слова «преподаватель»: не нашли, значит спросили о другом
    if not asked and not guess:
        return None
    words, when = asked or (guess, "today")
    today = schedule.today()
    day = when if isinstance(when, date) else today + timedelta(days=AHEAD[when] if when in AHEAD else (when - today.weekday()) % 7)
    try:
        ready, total = places.loaded(today.isoformat())
        names = places.named(ready, words)
        if guess and not names:
            return None
        if len(ready) < total:
            places.warm_later()
        if not names:
            who = " ".join(w.capitalize() for w in words)
            return (f"Таблицы занятости ещё загружаются, {who} пока не нашёл. Спросите через пару минут." if len(ready) < total
                    else f"Преподавателя {who} нет в расписании ВятГУ на эти две недели.")
        if len(names) > 1:
            return "Нашёл нескольких, уточните инициалы:\n" + "\n".join(names[:8])
        d = places.day_of(names[0], day.isoformat())
    except (LookupError, HTTPException):
        if guess:
            return None
        return "Таблицы занятости ВятГУ сейчас недоступны, поэтому про преподавателя сказать не могу. Попробуйте позже."
    head = f"{names[0]}\n{title_of(day).capitalize()}\n\n"
    if not d["slots"]:
        return head + "Таблицы занятости на этот день пока нет."
    lines = [f"{s['start']}–{s['end']}  " + "; ".join(f"{x['room']} {x['text']}".strip() for x in s["lessons"]) for s in d["slots"] if s["lessons"]]
    return head + ("\n".join(lines) or "Пар нет.") + "\n\nПо расписанию ВятГУ. Нет пары не значит, что преподаватель на месте."


def subject_teacher(grp: str, text: str) -> str | None:
    """«Кто ведёт математику»: ответ из расписания группы. None: спросили о другом или группы нет."""
    m = re.fullmatch(r"(?:а )?кто (?:у (?:нас|меня) |нам )?(?:ведет|преподает|читает)(?: у (?:нас|меня)| нам)?(?: лекции| практики| лабы| лабораторные)?(?: по)? (.+)",
                     answers.plain(text).strip(" ?!."))
    if not m or not grp:
        return None
    want = [w[:-1] if len(w) > 4 else w for w in re.findall(r"\w+", m[1])]
    try:
        found = {(x["subject"], x["teacher"], x["kind"].lower()) for x in schedule.for_group(grp, schedule.today())["lessons"]
                 if x["teacher"] and all(any(v.startswith(w) for v in re.findall(r"\w+", answers.plain(x["subject"]))) for w in want)}
    except LookupError as e:
        return str(e.args[0] if e.args else "Расписание сейчас недоступно")
    if not found:
        return f"В расписании {grp} на эти две недели такого предмета не нашёл."
    lines = [f"{s}: {t}, " + ", ".join(sorted(k for s2, t2, k in found if (s2, t2) == (s, t))) for s, t in sorted({f[:2] for f in found})]
    return f"{grp}\n" + "\n".join(lines[:8]) + "\n\nПо расписанию на эти две недели."


def ask(db, u, max_id, question: str, chat_id: int | None = None, think=None) -> tuple[str, list]:
    """Ответ по справочнику. chat_id указан, если спросили в общем чате: там меню не нужно."""
    row = u or db.execute("SELECT * FROM users WHERE max_id=?", (str(max_id),)).fetchone()

    failed = []

    def model(q: str) -> dict | None:
        if think:
            think()
        turn = _asking.setdefault(row["id"], threading.Lock())
        waited = turn.acquire(timeout=30)
        try:
            with ai.request(db, row):
                return talk.ask(q, ai.names(db, row))
        except HTTPException as e:  # лимит, очередь или сбой: отвечаем обычным поиском
            failed.append("Лимит вопросов к нейросети на сегодня закончился." if "За сутки" in str(e.detail) else "Нейросеть сейчас не отвечает, поэтому искал только в справочнике. Попробуйте чуть позже.")
            return None
        finally:
            if waited:
                turn.release()

    # вопрос уходит нейросети, только если сам спросивший разрешил это в приложении
    allowed = row is not None and llm.enabled() and ai.consent(row) == "yes"
    text, rows = answers.answer(question, model if allowed else None)
    if chat_id is not None:  # такие кнопки меняют сообщение для всех, в общем чате они выключены
        rows = [row for row in rows if row[0]["type"] != "callback"]
    lost = text == answers.unknown(answers.clean(question))
    if lost and failed:
        text += "\n\n" + failed[0]
    if lost and chat_id is None:
        rows = ideas()
    if lost and llm.enabled() and not allowed:
        if chat_id is None:
            rows = [[cb("Спросить нейросеть", "ai:ask|" + question[:200])]] + rows
        else:
            text += "\n\nС нейросетью отвечу и на такое. Разрешить её можно в личке со мной: напишите «нейросеть»."
    if chat_id is None and answers.section_for(answers.clean(question)):  # у раздела свои кнопки, общее меню под ними не поместится
        return text, rows + ([[app_button("Открыть ВятГУру")]] if config.BOT_NAME else [])
    return text, rows + (menu(True) if chat_id is None else [])


def neural(db, u, payload: str) -> tuple[str, list]:
    """Согласие на отправку вопросов нейросети прямо в личке. Слова те же, что в приложении."""
    if not llm.enabled():
        return "Нейросеть сейчас не подключена.", menu(True)
    payload, _, question = payload.partition("|")
    if payload in ("ai:yes", "ai:no"):
        db.execute("UPDATE users SET ai=? WHERE id=?", (llm.label() if payload == "ai:yes" else "no", u["id"]))
        return ("Готово. Повторите вопрос, теперь отвечу подробнее." if payload == "ai:yes" else "Хорошо, нейросети ничего не отправляю."), menu(True)
    if ai.consent(u) == "yes":
        return "Нейросеть разрешена: спрашиваю её, когда готового ответа нет.", [[cb("Запретить", "ai:no")]] + menu(True)
    return (f"Ответ готовит внешний сервис: {llm.label()}. Туда уйдёт ваш вопрос боту, а в приложении текст конспекта, если попросите о помощи с ним.\n\n"
            "Имена, логины, телефоны, почту и шифры групп заменяем метками, но программа может что-то пропустить. Не отправляйте личное.\n\n"
            "По конспектам, которые вы пишете сами, вопросы для теста будут составляться автоматически. Отказаться можно здесь же или в профиле."), [
        [cb("Согласен", "ai:yes" + (f"|{question}" if question else "")), cb("Не отправлять", "ai:no")]]
