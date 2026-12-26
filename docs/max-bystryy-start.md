# MAX: быстрый старт

Как связать бота, мини-приложение и свой сервер. Подробности в соседних файлах: [мини-приложение](max-mini-prilozhenie.md) и [Bot API](max-bot-api.md).

Сверено 26 декабря 2026 года с [документацией MAX](https://dev.max.ru/docs), [схемой API](https://github.com/max-messenger/api-schema) и официальными библиотеками. Пометка **[не проверено]** значит, что в документации ответа нет или его надо проверить на своём боте. API меняется часто, поэтому при расхождении верьте сайту: [история изменений API](https://dev.max.ru/docs-api/changelog-api/).

## Как всё устроено

```text
Студент в MAX
  ├─ чат с ботом ──────► серверы MAX ──(webhook)──► наш сервер
  │                      серверы MAX ◄──(Bot API)── наш сервер
  └─ мини-приложение ──(обычный HTTPS + initData)──► наш сервер
```

- Мини-приложение — обычный сайт по HTTPS, который MAX открывает у себя. Без бота оно не существует.
- Токен один на бота. Он нужен и для вызовов API, и для проверки того, кто открыл мини-приложение. Живёт только на сервере.
- Мини-приложение не обращается к Bot API напрямую: иначе токен увидят все.

## Порядок подключения

1. **Токен.** [business.max.ru](https://business.max.ru/self) → «Чат-боты» → бот → `⋮` → «Настройки». Положить в `.env` на сервере.
2. **Сертификат Минцифры.** Без него сервер не соединится с API, см. [ниже](#сертификат-минцифры).
3. **Проверка токена.** Должны вернуться имя и `username` бота:

   ```bash
   curl --cacert russian_trusted_root_ca.pem https://platform-api2.max.ru/me -H "Authorization: $MAX_BOT_TOKEN"
   ```

4. **Адрес мини-приложения.** Там же в «Настройках» вставить ссылку `https://…`, выбрать кнопку («Открыть», «Старт», «Играть» или без названия), сохранить. В чате с ботом появится кнопка запуска.
5. **Webhook.** Подписать бота на события, см. [ниже](#включить-webhook).
6. **Групповые чаты, если нужны.** «Настройки» → «Приватность» → разрешить добавление (по умолчанию запрещено). Затем добавить бота в чат и сделать администратором с правами `read_all_messages` и `write`.

Менять имя, описание и аватар бота перед защитой рискованно: правка в «Основной информации» отправляет его на повторную модерацию, до 48 часов по рабочим дням. Пока она идёт, пользователи видят прежнюю версию. Про ссылку на мини-приложение и кнопку документация такого не говорит.

## Политика безопасности нашего сайта

Политику отправляет само приложение, она задана в `app/main.py`:

```text
default-src 'self'; script-src 'self' https://st.max.ru; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self' https://max.ru https://*.max.ru
```

- На заглушке с теми же правилами для скриптов и фрейма проверено в браузере: страница открывается во фрейме на `https://web.max.ru`, библиотека MAX загружается. Заголовка `X-Frame-Options` нет.
- **[не проверено]** Запуск из самого бота на телефоне, на компьютере и в веб-версии. Полный список адресов для `frame-ancestors` в документации не указан. Если страница пустая, посмотрите ошибку в консоли браузера и передайте адрес оттуда владельцу сервера.
- Скрипты и стили держите в отдельных файлах, не внутри HTML. Что ещё ограничено, написано в [инструкции по обновлению](obnovlenie-servisa.md#ограничения-сайта).

## Сертификат Минцифры

API работает только на `https://platform-api2.max.ru`, его сертификат выдан российским удостоверяющим центром. Python, Node и Docker-образы ему по умолчанию не доверяют. Признак: `CERTIFICATE_VERIFY_FAILED` или `unable to get local issuer certificate`.

```bash
curl -fsSL -o russian_trusted_root_ca.pem https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt
openssl x509 -in russian_trusted_root_ca.pem -noout -fingerprint -sha256
```

Отпечаток должен быть таким:

```text
D2:6D:2D:02:31:B7:C3:9F:92:CC:73:85:12:BA:54:10:35:19:E4:40:5D:68:B5:BD:70:3E:97:88:CA:8E:CF:31
```

- **Python (httpx):** добавить файл в контекст TLS, как в примере ниже.
- **Node:** запускать с `NODE_EXTRA_CA_CERTS=/путь/russian_trusted_root_ca.pem`.
- **Docker (Debian, Ubuntu):** положить файл в `/usr/local/share/ca-certificates/` с расширением `.crt` и выполнить `update-ca-certificates`. Для Node переменная всё равно нужна.
- Проверку сертификатов не отключать (`verify=False`, `NODE_TLS_REJECT_UNAUTHORIZED=0`): токен можно будет перехватить.

Сертификат нашего собственного сайта менять не нужно: MAX принимает обычные сертификаты доверенных центров.

## Минимальный рабочий пример

Python 3.10+, FastAPI. Один процесс отдаёт страницу, проверяет пользователя, принимает события и отвечает с кнопками. Язык выбран для примера, команда может взять другой.

```text
server.py
static/index.html
static/app.js
.env                            в git не класть
russian_trusted_root_ca.pem
```

```bash
pip install fastapi httpx uvicorn
```

`.env`:

```text
MAX_BOT_TOKEN=токен_бота
MAX_BOT_USERNAME=ник_бота_без_собаки
MAX_WEBHOOK_SECRET=случайная_строка_из_латиницы_и_цифр
MAX_CA_FILE=russian_trusted_root_ca.pem
```

`server.py`:

```python
import asyncio
import hashlib
import hmac
import json
import os
import ssl
import sys
import time
from collections import OrderedDict
from urllib.parse import unquote_plus

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles

API = os.getenv("MAX_API_URL", "https://platform-api2.max.ru")
TOKEN = os.environ["MAX_BOT_TOKEN"]
USERNAME = os.environ["MAX_BOT_USERNAME"]
SECRET = os.environ["MAX_WEBHOOK_SECRET"]
MAX_AGE = 3600  # MAX рекомендует считать initData годной один час

tls = ssl.create_default_context()
if os.getenv("MAX_CA_FILE"):
    tls.load_verify_locations(os.environ["MAX_CA_FILE"])
http = httpx.AsyncClient(
    base_url=API, headers={"Authorization": TOKEN}, verify=tls, timeout=40
)
app = FastAPI()


# --- Кто открыл мини-приложение ---

def check_init_data(raw: str) -> dict:
    """Проверяет подпись initData и возвращает данные. Иначе ValueError."""
    pairs = [part.partition("=") for part in raw.split("&")]
    data = {key: unquote_plus(value) for key, _, value in pairs}
    if len(data) != len(pairs):
        raise ValueError("параметр повторяется")
    received = data.pop("hash", "")
    text = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), received.encode()):
        raise ValueError("подпись не совпала")
    if abs(time.time() - int(data["auth_date"])) > MAX_AGE:
        raise ValueError("данные устарели")
    data["user"] = json.loads(data["user"])
    return data


@app.post("/api/login")
async def login(request: Request):
    raw = (await request.body()).decode("utf-8", "replace")
    try:
        data = check_init_data(raw)
    except (ValueError, KeyError):
        raise HTTPException(401, "Откройте приложение заново из MAX")
    # Здесь создайте свою сессию. user["id"] — постоянный ключ пользователя.
    return {"user": data["user"], "start_param": data.get("start_param")}


# --- Вызовы Bot API ---

async def call(method: str, path: str, **kwargs) -> dict:
    response = await http.request(method, path, **kwargs)
    try:
        body = response.json()
    except ValueError:
        body = {}
    # Часть методов сообщает об ошибке с HTTP 200 и success: false
    if response.is_error or body.get("success") is False:
        raise RuntimeError(f"{method} {path}: {response.status_code} {body.get('code')}")
    return body


def keyboard(*rows: list) -> list:
    return [{"type": "inline_keyboard", "payload": {"buttons": list(rows)}}]


MENU = keyboard(
    [{"type": "open_app", "text": "Открыть", "web_app": USERNAME, "payload": "menu"}],
    [{"type": "callback", "text": "Проверка связи", "payload": "ping"}],
)


# --- События ---

async def handle(update: dict) -> None:
    kind = update["update_type"]
    if kind == "bot_started":
        # update["payload"] — параметр из ссылки https://max.ru/<бот>?start=...
        await call("POST", "/messages", params={"chat_id": update["chat_id"]},
                   json={"text": "Привет! Это ВятГУру.", "attachments": MENU})
    elif kind == "message_created":
        message = update["message"]
        if message["recipient"]["chat_type"] != "dialog":
            return
        await call("POST", "/messages",
                   params={"chat_id": message["recipient"]["chat_id"]},
                   json={"text": "Всё главное по кнопке ниже.", "attachments": MENU})
    elif kind == "message_callback":
        callback = update["callback"]
        await call("POST", "/answers", params={"callback_id": callback["callback_id"]},
                   json={"notification": f"Получено: {callback.get('payload')}"})


async def handle_safely(update: dict) -> None:
    try:
        await handle(update)
    except Exception as error:  # одно плохое событие не должно ронять бота
        print("Ошибка обработки:", update.get("update_type"), error, file=sys.stderr)


seen: OrderedDict = OrderedDict()  # в рабочей версии хранить в базе


def is_repeat(update: dict) -> bool:
    key = hashlib.sha256(json.dumps(update, sort_keys=True).encode()).hexdigest()
    if key in seen:
        return True
    seen[key] = True
    if len(seen) > 10_000:
        seen.popitem(last=False)
    return False


@app.post("/webhook")
async def webhook(request: Request, tasks: BackgroundTasks,
                  x_max_bot_api_secret: str = Header("")):
    if not hmac.compare_digest(x_max_bot_api_secret.encode(), SECRET.encode()):
        raise HTTPException(403)
    update = await request.json()
    if not is_repeat(update):
        tasks.add_task(handle_safely, update)  # сначала 200, потом работа
    return {"ok": True}


# --- Для разработки без webhook: python server.py poll ---

async def poll() -> None:
    marker = None
    while True:
        params = {"timeout": 30} | ({"marker": marker} if marker is not None else {})
        try:
            result = await call("GET", "/updates", params=params)
        except (httpx.HTTPError, RuntimeError) as error:
            print(error, file=sys.stderr)
            await asyncio.sleep(3)
            continue
        marker = result.get("marker", marker)
        for update in result["updates"]:
            await handle_safely(update)


if __name__ == "__main__" and sys.argv[1:] == ["poll"]:
    asyncio.run(poll())
else:
    app.mount("/", StaticFiles(directory="static", html=True))
```

`static/index.html`:

```html
<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ВятГУру</title>
  <script src="https://st.max.ru/js/max-web-app.js"></script>
  <script src="app.js" defer></script>
</head>
<body><p id="hello">Загрузка…</p></body>
</html>
```

`static/app.js`:

```js
const hello = document.getElementById('hello');

async function start() {
  // Вне MAX initData пустая, а сам window.WebApp существует
  const initData = window.WebApp?.initData;
  if (!initData) {
    hello.textContent = 'Откройте приложение в MAX';
    return;
  }
  // Строку отправляем как есть, ничего не пересобирая
  const response = await fetch('/api/login', { method: 'POST', body: initData });
  if (!response.ok) {
    hello.textContent = 'Не получилось войти. Закройте и откройте приложение заново.';
    return;
  }
  const { user, start_param } = await response.json();
  hello.textContent = `Привет, ${user.first_name}!` + (start_param ? ` Параметр: ${start_param}` : '');
}

start().catch(() => { hello.textContent = 'Нет связи с сервером'; });
```

Запуск на сервере, за Caddy с HTTPS:

```bash
set -a; . ./.env; set +a
uvicorn server:app --host 127.0.0.1 --port 8000
```

Для разработки со своего компьютера бот работает и без сайта: `python server.py poll`. Этот режим не получает событий, пока у бота есть webhook. Два таких процесса на одного бота запускать нельзя.

Пример прогнан на имитации API: вход, поддельная и устаревшая подпись, webhook с верным и неверным секретом, повтор события, ответы на все три события, режим `poll`. **[не проверено]** С настоящим токеном и в самом MAX его ещё не запускали.

## Включить webhook

Один раз, когда сайт уже отвечает по HTTPS на порту 443:

```bash
curl --cacert "$MAX_CA_FILE" -X POST https://platform-api2.max.ru/subscriptions \
  -H "Authorization: $MAX_BOT_TOKEN" -H "Content-Type: application/json" \
  -d "{\"url\": \"https://ВАШ_ДОМЕН/webhook\", \"secret\": \"$MAX_WEBHOOK_SECRET\",
       \"update_types\": [\"bot_started\", \"message_created\", \"message_callback\", \"bot_added\", \"bot_removed\"]}"
```

Ответ `{"success": true}`. Посмотреть подписки: `GET /subscriptions`. Снять: `DELETE /subscriptions?url=…`.

Если сервер лежал больше 8 часов, MAX сам отпишет бота. После долгой поломки подписку надо создать снова.

## Проверка перед показом

- [ ] `GET /me` с сервера возвращает нашего бота.
- [ ] `GET /subscriptions` показывает наш адрес.
- [ ] «Начать» в боте присылает приветствие с кнопками, обе кнопки работают.
- [ ] Мини-приложение здоровается по имени на iPhone, Android и в веб-версии.
- [ ] Ссылка `https://max.ru/<бот>?startapp=test` открывает приложение и передаёт `test`.
- [ ] В обычном браузере приложение показывает понятный экран, а не ошибку.
- [ ] Токена нет в репозитории и в коде страницы.

## Уведомления: проверить правила до обещаний жюри

[Требования MAX](https://dev.max.ru/docs/legal/requirements/), пункт 1.5, запрещают отправлять через API сервисные, транзакционные, авторизационные и массовые сообщения без договора с компанией. Сервисными [правила](https://dev.max.ru/docs/legal/rules/) называют сообщения о событиях и статусах, связанных с использованием сервиса. Под это описание может попасть и «ваша очередь подходит».

Ответ на нажатие кнопки или сообщение студента выглядит безопаснее, но это наше толкование. Уточните у экспертов MAX, а на защите не обещайте рассылки как решённый вопрос. Статус очереди можно показывать в самом мини-приложении.

## Готовые заготовки MAX

- [max-front-app](https://github.com/max-messenger/max-front-app) — шаблон мини-приложения на React и Vite, есть режим с тестовыми данными.
- [MAX UI](https://dev.max.ru/ui/) — компоненты React в стиле мессенджера: `npm i @maxhub/max-ui`, нужен React 19.
- [max-bot-api-client-ts](https://github.com/max-messenger/max-bot-api-client-ts) — официальная библиотека для бота на TypeScript, Node 20.19 и новее. Есть [официальная для Go](https://github.com/max-messenger/max-bot-api-client-go).
- [maxapi](https://github.com/love-apples/maxapi) — библиотека для Python, **неофициальная**, лицензия MIT.
- [MAX Messenger Agent Skill](https://github.com/max-messenger/max-agents-skill) — официальный набор инструкций для ИИ-помощников. Он сверен с документацией в сентябре и местами отстаёт: например, утверждает, что отложенных сообщений нет.

Всё, что возьмёте, перечислите в корневом README с лицензиями: этого требует положение хакатона.
