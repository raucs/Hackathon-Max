# MAX: мини-приложение

Справочник по веб-части. Начните с [быстрого старта](max-bystryy-start.md): там рабочий пример страницы и сервера.

Сверено 26 декабря 2026 года с разделами [«Подключение»](https://dev.max.ru/docs/webapps/introduction/), [MAX Bridge](https://dev.max.ru/docs/webapps/bridge/), [«Валидация данных»](https://dev.max.ru/docs/webapps/validation/) и с кодом самой библиотеки. **[не проверено]** — в документации ответа нет.

## Требования к адресу

- Только `https://`, до 1024 символов. Разрешены латиница, цифры, точка и дефис, без пробелов.
- Обновили файлы по тому же адресу — пользователи получили новую версию, в MAX ничего менять не надо.
- Одновременно открыто одно мини-приложение: новое закрывает текущее.

## MAX Bridge

```html
<script src="https://st.max.ru/js/max-web-app.js"></script>
```

После загрузки доступен `window.WebApp`, отдельная инициализация не нужна.

| Свойство | Что внутри |
|---|---|
| `initData` | Подписанная строка с данными запуска. Её отправляем на сервер |
| `initDataUnsafe` | То же объектом. Только для показа на экране, не для входа |
| `platform` | `ios`, `android`, `desktop`, `web` |
| `version` | Версия MAX, например `25.9.16` |
| `deviceName` | Название устройства |

**В обычном браузере** `window.WebApp` тоже есть, но `initData` равна `null`. Поэтому проверяйте именно `initData`, а не наличие объекта. Методы с ответом вне MAX не сработают и завершатся ошибкой по тайм-ауту, обычно через 10 секунд. Это видно из кода библиотеки.

### Данные запуска

```ts
interface InitData {
  query_id: string;      // идентификатор сессии
  auth_date: number;     // время выдачи, Unix в секундах
  hash: string;          // подпись
  ip?: string;
  start_param: string;   // параметр из ссылки startapp
  user: { id: number; first_name: string; last_name: string;
          username: string; language_code: string; photo_url: string };
  chat: { id: number; type: 'DIALOG' | 'CHAT' | 'CHANNEL' };
}
```

`username` и `photo_url` бывают `null`, это видно из примера в документации. Ключом пользователя берите `user.id`.

## Проверка пользователя на сервере

Без неё любой назовётся любым студентом. Рабочая функция `check_init_data` есть в [примере](max-bystryy-start.md#минимальный-рабочий-пример), порядок такой:

1. Страница отправляет `initData` как есть, без `URLSearchParams.toString()` и другой пересборки.
2. Сервер делит строку по `&`, убирает `hash`, декодирует значения один раз. Повторяющиеся параметры отклоняет.
3. Сортирует пары по ключу и соединяет `ключ=значение` через `\n`.
4. Считает `secret = HMAC_SHA256(ключ="WebAppData", сообщение=токен_бота)`. Порядок именно такой, перепутать его — самая частая ошибка.
5. Считает `hex(HMAC_SHA256(ключ=secret, сообщение=строка))` и сравнивает с `hash`.
6. Проверяет возраст `auth_date`. MAX рекомендует один час.

Дальше сервер выдаёт свою сессию и берёт `user.id` из неё, а не из запроса. `platform` и `version` в подпись не входят, доверять им нельзя.

В документации рядом с `initDataUnsafe` есть пример, где на сервер уходит `user.id` без подписи. Так вход не делать.

## Ссылки

| Ссылка | Что делает |
|---|---|
| `https://max.ru/<бот>?startapp` | Открывает мини-приложение |
| `https://max.ru/<бот>?startapp=group_IVT-21` | То же, параметр придёт в `start_param` |
| `https://max.ru/<бот>?start=group_IVT-21` | Открывает чат с ботом, параметр придёт в событии `bot_started` |
| `https://max.ru/:share?text=…` | Экран «Отправить в MAX» с готовым текстом. На компьютерах пока не работает |

- `startapp`: до 512 символов, только `A–Z a–z 0–9 _ -`. Русские буквы нельзя, иначе параметр **молча исчезнет**. Для шифра группы используйте свой код, а не название кириллицей.
- `start`: до 128 символов.
- Параметр видит и может изменить кто угодно. Кладите туда случайный код приглашения, а право вступить в группу проверяйте на сервере.
- По `startapp` приложение открывается без запуска бота. Значит, пользователь может быть в приложении, но не нажать «Начать» в боте. **[не проверено]** Дойдёт ли ему тогда сообщение от бота, документация не говорит.
- Нужны MAX для iOS 2.7.0 или Android 2.9.0 и новее.

## Методы, которые пригодятся

Методы, где указан ответ, возвращают Promise.

| Метод | Ответ | На что обратить внимание |
|---|---|---|
| `openCodeReader(fileSelect = true)` | `{ value }` | Сканер QR. `false` — только камера, без галереи |
| `shareMaxContent({ text, link })` | `{ status }`: `shared` или `cancelled` | Отправить в чат MAX. Только после нажатия пользователя |
| `shareMaxContent({ mid, chatType })` | то же | Переслать сообщение бота. `chatType`: `DIALOG` или `CHAT` |
| `shareContent({ text, link })` | `{ status }` | Системное меню «Поделиться». В веб-версии нет |
| `downloadFile(url, имя)` | `{ status }`: `downloading` или `cancelled` | Только HTTPS и только после нажатия. Обычные ссылки на скачивание не работают |
| `openLink(url)` | нет | Внешний браузер, только после нажатия |
| `openMaxLink(url)` | нет | Ссылка `https://max.ru/…` внутри MAX |
| `BackButton.show()`, `.hide()`, `.onClick(f)`, `.offClick(f)` | нет | Кнопка «Назад» в шапке, по умолчанию скрыта |
| `enableClosingConfirmation()`, `disableClosingConfirmation()` | нет | Предупреждение о несохранённых данных |
| `getViewportSize()` | `{ width, height }` | Доступный размер окна |
| `requestContact()` | `{ phone, authDate, hash }` | Телефон. Нам не нужен, лишние личные данные не собираем |
| `requestScreenMaxBrightness()` | `{ maxBrightness }` | Яркость на 30 секунд, удобно для показа QR |
| `HapticFeedback.impactOccurred('light')` | Promise | Вибрация. На компьютере и в веб-версии нет |
| `DeviceStorage.setItem(k, v)`, `.getItem(k)`, `.removeItem(k)`, `.clear()` | `getItem` → `{ key, value }` | Хранилище на устройстве. В веб-версии нет |
| `SecureStorage`, те же методы | то же | Зашифровано, до 10 ключей на пользователя. В веб-версии нет |
| `PermissionsManager` | см. документацию | Камера и микрофон. Пока только Android и веб |

Ещё есть биометрия (только телефоны), NFC (только Android), запрет снимков экрана (`ScreenCapture`) и источник запуска (`getLaunchContext`).

В коде библиотеки также видны `ready()`, `close()`, `disableVerticalSwipes()` и `lockOrientation()`, но в документации их нет. **[не проверено]** Не стройте на них важное.

Ошибка приходит в `catch` объектом `{ error: { code } }`:

```js
document.getElementById('scan').addEventListener('click', async () => {
  try {
    const { value } = await window.WebApp.openCodeReader();
    console.log('QR:', value);
  } catch (e) {
    console.log('Не отсканировано:', e?.error?.code);
  }
});
```

### Обёртка для разработки в браузере

Чтобы верстать без MAX, прячьте вызовы за своими функциями с запасным вариантом:

```js
const app = window.WebApp;
export const inMax = Boolean(app?.initData);

export function share(text, link) {
  if (inMax) return app.shareMaxContent({ text, link });
  return navigator.clipboard.writeText(`${text} ${link}`);
}

export async function savedValue(key) {
  if (!inMax || app.platform === 'web') return localStorage.getItem(key);
  return (await app.DeviceStorage.getItem(key))?.value ?? null;
}
```

## Чего нет

- **Темы оформления.** Bridge не сообщает, светлая тема или тёмная. **[не проверено]** Срабатывает ли внутри MAX `prefers-color-scheme`.
- **Геолокации** в Bridge нет, об этом прямо сказано в [ответах на вопросы](https://dev.max.ru/help/miniapps/). У бота есть кнопка `request_geo_location`.
- **Привычек из Telegram.** `MainButton`, `themeParams` и `expand()` в MAX Bridge отсутствуют, код из Telegram Mini Apps напрямую не переносится.

## Правила, которые касаются нас

Из [требований MAX](https://dev.max.ru/docs/legal/requirements/) и [правил](https://dev.max.ru/docs/legal/rules/):

- Пользователю нужны сведения о приложении, о том, кто за него отвечает, и поддержка.
- Если студенты сами размещают материалы, нужны условия использования, запрет незаконного контента и удаление по жалобе.
- За персональные данные отвечает разработчик: согласие, защита, удаление по запросу.
- Конкурсы и акции только после согласования с MAX.
