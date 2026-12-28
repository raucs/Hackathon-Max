"""Вход: подпись MAX, цифровой аккаунт ВятГУ, демо-комната.

Цифровой аккаунт пока сверяется с .env или accounts.csv на нашем сервере. Чтобы подключить настоящую
проверку ВятГУ, достаточно заменить функцию check_account.
"""
import base64
import csv
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import unquote

from fastapi import Depends, HTTPException, Request, Response

from . import config, univer
from .db import get_db

SESSION_TTL = 7 * 24 * 3600
INIT_DATA_TTL = 3600
TEST_CSV = Path(config.DB_PATH).with_name("test_accounts.csv")  # создаёт scripts/test_accounts.py


def check_init_data(raw: str, bot_token: str, now: float | None = None) -> dict:
    """Алгоритм: https://dev.max.ru/docs/webapps/validation. Возвращает поле user."""
    now = now or time.time()
    pairs = [p.partition("=") for p in raw.split("&") if p]
    data = {k: unquote(v) for k, _, v in pairs}
    if len(data) != len(pairs):
        raise ValueError("повтор параметра")
    got = data.pop("hash", "")
    message = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    want = hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want.encode(), got.encode()):
        raise ValueError("подпись не совпала")
    if not -60 <= now - int(data.get("auth_date", 0)) <= INIT_DATA_TTL:
        raise ValueError("данные входа устарели")
    user = json.loads(data["user"])
    if not user.get("id"):
        raise ValueError("нет id")
    return user


def accounts() -> list[dict]:
    """Читаем при каждом входе: после правки файла перезапуск не нужен."""
    env = {k: os.getenv(f"VYATSU_{k.upper()}", "") for k in ("login", "password", "name", "group", "subgroup")}
    rows = [env]
    return [r for r in rows + _table(config.ACCOUNTS_CSV) if r.get("login") and r.get("password")]


def _table(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]


def test_accounts() -> list[dict]:
    """Учётки для экспертов. Хранятся отдельно от настоящих и открывают только вымышленную комнату."""
    return [r for r in _table(TEST_CSV) if r.get("login") and r.get("password") and r.get("test")]


def check_test(login: str, password: str) -> tuple[bool, str]:
    """Тестовый ли это логин и за кого он входит. Регистр и пробелы прощаем: пароль набирают с листка на телефоне."""
    plain = lambda s: "".join(s.split()).lower()  # noqa: E731
    row = next((r for r in test_accounts() if r["login"].lower() == plain(login)), None)
    ok = bool(row) and hmac.compare_digest(plain(row["password"]).encode(), plain(password).encode())
    return bool(row), row["test"] if ok else ""


def check_account(login: str, password: str) -> dict | None:
    """Сравниваем все аккаунты за одинаковое время, чтобы по задержке нельзя было угадать логин."""
    login = login.strip().lower().removeprefix("vyatsu/").removesuffix("@vyatsu.ru")
    found = None
    for a in accounts():
        same_login = hmac.compare_digest(a["login"].lower().encode(), login.encode())
        same_password = hmac.compare_digest(a["password"].encode(), password.encode())
        if same_login and same_password:
            found = a
    return found


def account_of(u) -> dict | None:
    """Строка подключённого аккаунта: имя и группа берутся из неё, сменить их в приложении нельзя."""
    return next((a for a in accounts() if u["account"] and a["login"].lower() == u["account"]), None)


def teacher_code(name: str) -> str:
    """Личный код: подходит только к одной фамилии, поэтому с ним нельзя назваться другим преподавателем."""
    plain = univer.initials(name).lower().replace("ё", "е")
    mac = hmac.new(config.TEACHER_CODE.encode(), b"teacher:" + plain.encode(), hashlib.sha256).digest()
    return base64.b32encode(mac)[:10].decode()


class Limiter:
    """Не больше limit событий за window секунд с одного ключа. Живёт в памяти процесса."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window, self.hits = limit, window, defaultdict(deque)

    def check(self, key: str) -> None:
        q, now = self.hits[key], time.time()
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(429, "Слишком много попыток, подождите несколько минут")

    def add(self, key: str) -> None:
        if len(self.hits) > 10_000:
            self.hits.clear()
        self.hits[key].append(time.time())


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db, user_id: int, device: str = "", via: str = "") -> str:
    """device и via нужны только демо: чей это телефон и за кого вошли паролем до кнопки «Сменить»."""
    token, now = secrets.token_urlsafe(32), int(time.time())
    db.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
    if device:  # телефон занимает только того человека, за которого вошёл последним
        db.execute("UPDATE sessions SET device='' WHERE device=?", (device,))
    db.execute("INSERT INTO sessions(token_hash,user_id,expires_at,device,via) VALUES(?,?,?,?,?)", (_hash(token), user_id, now + SESSION_TTL, device, via))
    return token


def device_mark(who: str) -> str:
    """Профиль MAX или номер браузера в базе демо не храним, для сравнения хватает отпечатка."""
    return _hash(who)[:16]


def session(db, authorization: str) -> dict:
    row = db.execute("SELECT s.device, s.via, u.space FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=? AND s.expires_at>?",
                     (_hash(authorization.removeprefix("Bearer ")), int(time.time()))).fetchone()
    return dict(row) if row else {"device": "", "via": "", "space": ""}


def demo_guest(db, who: str):
    """За кого этот профиль MAX сейчас вошёл в демо. Кто вернулся к себе или вышел, уже не гость."""
    row = db.execute("SELECT u.*, s.via FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.device=? AND s.expires_at>? AND u.space<>'real'"
                      " ORDER BY s.expires_at DESC LIMIT 1", (device_mark(who), int(time.time()))).fetchone()
    return row if row and may_be(row["person"], row["via"]) else None


def leave_demo(db, who: str) -> None:
    db.execute("UPDATE sessions SET device='' WHERE device=?", (device_mark(who),))


def busy(db, space: str, device: str = "") -> set[str]:
    """За кого в этой комнате уже вошли с других телефонов."""
    return {r["person"] for r in db.execute("SELECT DISTINCT u.person FROM sessions s JOIN users u ON u.id=s.user_id"
                                            " WHERE u.space=? AND s.device NOT IN ('',?) AND s.expires_at>?", (space, device, int(time.time())))}


# Вход лежит в cookie, которую скрипты прочитать не могут. __Host-: только наш адрес и только HTTPS.
# SameSite=None нужен веб-версии MAX: там приложение открыто внутри max.ru. От чужих сайтов защищает foreign().
# У каждой вкладки своя cookie (номер в заголовке X-Tab), поэтому в соседних вкладках можно быть разными людьми.
COOKIE, TABS = "vyatguru", 6


def _name(request: Request, tab: str = "") -> str:
    return ("__Host-" if _https(request) else "") + COOKIE + (f"-{tab}" if tab else "")


def _https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip() == "https"


def _tab(request: Request) -> str:
    tab = request.headers.get("x-tab", "")
    return tab if re.fullmatch(r"[0-9a-f]{8}", tab) else ""


def _write(request: Request, response: Response, name: str, value: str, age: int | None) -> None:
    flags = "Secure; SameSite=None; Partitioned" if _https(request) else "SameSite=Lax"
    response.headers.append("Set-Cookie", f"{name}={value}; " + (f"Max-Age={age}; " if age is not None else "") + f"Path=/; HttpOnly; {flags}")


def from_cookie(request: Request) -> str:
    """Вход этой вкладки, а в новой вкладке последний вход в этом браузере."""
    return request.cookies.get(_name(request, _tab(request)), "") or request.cookies.get(_name(request), "")


def set_cookie(request: Request, response: Response, token: str, last: bool = True) -> None:
    """last: новые вкладки откроются с этим входом."""
    if last:
        _write(request, response, _name(request), token, SESSION_TTL)
    if tab := _tab(request):
        old = [n for n in request.cookies if n.startswith(_name(request) + "-") and n != _name(request, tab)]
        for n in old[:max(0, len(old) - TABS + 1)]:  # закрытые вкладки
            _write(request, response, n, "", 0)
        _write(request, response, _name(request, tab), token, None)


def drop_cookie(request: Request, response: Response) -> None:
    mine = from_cookie(request)
    for n, v in request.cookies.items():
        if n.startswith(_name(request)) and v == mine:
            _write(request, response, n, "", 0)


def credentials(request: Request) -> str:
    """Токен из заголовка, а если его нет, из cookie."""
    return request.headers.get("authorization", "") or from_cookie(request)


def foreign(request: Request) -> bool:
    """Запись с чужого сайта: cookie браузер приложил бы сам. С токеном в заголовке такой запрос не подделать."""
    if request.method in ("GET", "HEAD", "OPTIONS") or request.headers.get("authorization"):
        return False
    site, origin = request.headers.get("sec-fetch-site", ""), request.headers.get("origin", "")
    return site not in ("", "same-origin", "none") or bool(origin) and origin != config.PUBLIC_URL and origin.split("://")[-1] != request.headers.get("host", "")


def end_session(db, authorization: str) -> None:
    db.execute("DELETE FROM sessions WHERE token_hash=?", (_hash(authorization.removeprefix("Bearer ")),))


def may_be(person: str, via: str) -> bool:
    """Администратором демо бывает только вошедший его логином, остальные роли открыты всем гостям."""
    return not univer.is_admin(person) or univer.is_admin(via)


def current_user(authorization: str = Depends(credentials), db=Depends(get_db)):
    row = db.execute(
        "SELECT u.*, s.via FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
        (_hash(authorization.removeprefix("Bearer ")), int(time.time()))).fetchone()
    if not row or not may_be(row["person"], row["via"]):
        raise HTTPException(401, "Войдите заново")
    if config.BOT_TOKEN and row["space"] == "real" and not row["max_id"]:
        raise HTTPException(401, "Войдите через MAX")  # вход, сделанный в браузере до подключения бота
    return row
