import * as max from './max.js';
import { drawGraph } from './graph.js';
import { drawWeb } from './web.js';
import { chatsUi } from './chats.js';
import { splitUi } from './split.js';
import { ratingUi } from './rating.js';
import { courseworkUi } from './coursework.js';
import { pulseUi } from './pulse.js';
import { deadlinesUi } from './deadlines.js';
import { alertsUi } from './alerts.js';
import { aiUi } from './ai.js';
import { placesUi } from './places.js';

// ---------- основа ----------
const $ = s => document.querySelector(s);
const root = $('#app');
// Текст всегда вставляется как текст, поэтому чужая разметка в материалах не исполнится.
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else if (k === 'css') for (const [p, x] of Object.entries(v)) el.style.setProperty(p, x); // атрибут style запрещает политика безопасности
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false && x !== ''));
  return el;
}
const PATH = {
  today: 'M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM4 10h16M8 3v4M16 3v4M8 14h3', graph: 'M9 6.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM20 9a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM13.500 18a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM8.900 7.100l6.200 1.400M7.300 8.900l2.900 6.700M16.200 11.100l-3.900 4.900',
  receptions: 'M12 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM3 20c0-4 2.500-6 6-6s6 2 6 6M15.500 5.200a3 3 0 0 1 0 5.600M17.500 14.300c2.300.7 3.500 2.700 3.500 5.700', directory: 'M5 5.500A1.500 1.500 0 0 1 6.500 4H19v16H6.500A1.500 1.500 0 0 1 5 18.500zM5 17.500h14M9 8h6M9 11.500h4',
  places: 'M5 21V4h10v17M15 9h4v12M3 21h18M11.500 12.500v1.500',
  back: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', user: 'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM4 21c.6-4.200 3.600-6 8-6s7.400 1.800 8 6', share: 'M12 15V4M8 7.500L12 3.500l4 4M6 11H5v9h14v-9h-1', plus: 'M12 5v14M5 12h14', minus: 'M5 12h14',
  fit: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5', list: 'M9 6h11M9 12h11M9 18h11M4.500 6h.01M4.500 12h.01M4.500 18h.01', words: 'M4 7h10M4 12h16M4 17h7', repeat: 'M4 12a8 8 0 0 1 14-5.300L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.300L4 15M4 20v-5h5', bell: 'M6 10a6 6 0 0 1 12 0c0 5 2 6.500 2 6.500H4S6 15 6 10zM10 20h4',
  rays: 'M12 12L5 5M12 12l7-6M12 12l7 7M12 12l-7 5M12 12V3.500M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0z', tree: 'M5 12h5M10 5v14M10 5h5M10 12h5M10 19h5M17 5h2M17 12h2M17 19h2', grid: 'M6 6h.01M12 6h.01M18 6h.01M6 12h.01M12 12h.01M18 12h.01M6 18h.01M12 18h.01M18 18h.01',
  center: 'M12 3v5M12 16v5M3 12h5M16 12h5M13.500 12a1.500 1.500 0 1 1-3 0 1.500 1.500 0 0 1 3 0z', expand: 'M14 10l6-6M15 4h5v5M10 14l-6 6M9 20H4v-5', collapse: 'M20 4l-6 6M14 5v5h5M4 20l6-6M10 19v-5H5', hide: 'M4 4l16 16M9.500 5.500A10 10 0 0 1 12 5c5 0 8 4 9.500 7a15 15 0 0 1-3 4M6.500 7.500A14 14 0 0 0 2.500 12c1.500 3 4.500 7 9.500 7a9 9 0 0 0 4-1',
  more: 'M5.6 12a.6.6 0 1 1-1.2 0 .6.6 0 0 1 1.2 0zM12.6 12a.6.6 0 1 1-1.2 0 .6.6 0 0 1 1.2 0zM19.6 12a.6.6 0 1 1-1.2 0 .6.6 0 0 1 1.2 0z', pin: 'M7 11V8a5 5 0 0 1 10 0v3M5.500 11h13v9h-13z', find: 'M16 10.500a5.500 5.500 0 1 1-11 0 5.500 5.500 0 0 1 11 0zM15 15l5 5',
  close: 'M6 6l12 12M18 6L6 18', check: 'M5 12.500l4.500 4.500L19 7.500', file: 'M7 3h7l5 5v13H7zM14 3v5h5', write: 'M4 20l1-4L16.500 4.500l3 3L8 19zM14 7l3 3',
};
const icon = name => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'ic'); svg.setAttribute('aria-hidden', 'true'); path.setAttribute('d', PATH[name]); svg.append(path);
  return svg;
};
const round = (name, label, onclick, cls = '', props = {}) => h('button', { type: 'button', class: 'round ' + cls, 'aria-label': label, title: label, onclick, ...props }, icon(name));
/** Цвет предмета: светлый фон и тёмный текст. Выдаётся по порядку появления, одинаков в расписании и на карте. */
const HUES = [['#D9E7FB', '#0B4A9E'], ['#D6F1DF', '#0F6237'], ['#FBDDE6', '#9E1547'], ['#E5DEFB', '#5230AE'], ['#FFE2CB', '#934000'], ['#CFF0F1', '#075C63'], ['#EFEBB4', '#5A5400'], ['#E3E7ED', '#3B4758'], ['#FBE3F6', '#8A1C7C'], ['#DDEBC9', '#3F5E0B'], ['#FFE7A8', '#7A5200'], ['#D3E1EF', '#274C77'], ['#F6D9CE', '#8B2E12'], ['#D8D4F7', '#3A2C9B']];
const hues = new Map();
const hue = subject => { if (!hues.has(subject)) hues.set(subject, HUES[hues.size % HUES.length]); return hues.get(subject); };
const tint = subject => ({ '--tint': hue(subject)[0], '--tone': hue(subject)[1] });
const wide = matchMedia('(min-width:1000px)');
const btn = (text, onclick, cls = '', props = {}) => h('button', { type: 'button', class: 'btn ' + cls, onclick, ...props }, text);
const ext = (text, href, cls = '') => h('a', { href: max.safeUrl(href), target: '_blank', rel: 'noopener noreferrer', class: cls }, text);
const plural = (n, one, few, many) => {
  const a = n % 10, b = n % 100;
  return `${n} ${a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many}`;
};
const LEVEL = { gap: 'пробел', ok: 'почти', strong: 'знаю', '': 'не проверено' };
const tag = level => h('span', { class: 'tag l-' + (level || 'none') }, LEVEL[level]);

const store = {
  get: k => { try { return localStorage.getItem('vyatguru.' + k); } catch { return null; } },
  set: (k, v) => { try { v == null ? localStorage.removeItem('vyatguru.' + k) : localStorage.setItem('vyatguru.' + k, v); } catch { /* приватный режим */ } },
};
// Вход живёт в cookie, которую скрипты не видят. token не пустой, только если оболочка cookie не принимает: тогда он хранится до закрытия вкладки
const tab = {
  get: k => { try { return sessionStorage.getItem('vyatguru.' + k); } catch { return null; } },
  set: (k, v) => { try { v == null ? sessionStorage.removeItem('vyatguru.' + k) : sessionStorage.setItem('vyatguru.' + k, v); } catch { /* приватный режим */ } },
};
const tabId = tab.get('tab') || [...crypto.getRandomValues(new Uint8Array(4))].map(b => b.toString(16).padStart(2, '0')).join('');
tab.set('tab', tabId);
let token = null, era = 0;
let cfg = {}, me = null, start = '', ready = false;

class ApiError extends Error { constructor(status, text) { super(text); this.status = status; } }
async function api(method, path, body) {
  if (method !== 'GET') asking.clear(); // после записи прежний ответ уже устарел
  const form = body instanceof FormData;
  let r;
  try {
    r = await fetch('/api' + path, {
      method, signal: method === 'GET' ? AbortSignal.timeout?.(path === '/config' ? 12000 : 45000) : undefined, // зависший запрос не должен останавливать экран навсегда
      body: form ? body : method === 'GET' ? undefined : JSON.stringify(body || {}),
      headers: { 'X-Tab': tabId, ...(!form && method !== 'GET' && { 'Content-Type': 'application/json' }), ...(token && { Authorization: 'Bearer ' + token }) },
    });
  } catch { throw new ApiError(0, 'Нет связи с сервером. Проверьте интернет и повторите'); }
  if (method !== 'GET') asking.clear();
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && (token || me) && !path.startsWith('/login')) {
    signOut();
    go('welcome', {}, true);
    if (ready || !max.inMax) toast('Вход закончился, войдите ещё раз', true); // при запуске внутри MAX вход повторится сам
  }
  if (r.status >= 500 && typeof data.detail !== 'string') throw new ApiError(r.status, 'Сервер сейчас не отвечает. Подождите минуту и повторите');
  if (!r.ok) throw new ApiError(r.status, typeof data.detail === 'string' ? data.detail : 'Проверьте, что поля заполнены верно');
  return data;
}
// Один и тот же вопрос серверу, заданный с разных мест экрана, пока ответа ещё нет, уходит один раз
const asking = new Map();
function get(path) {
  const key = era + path;
  if (!asking.has(key)) asking.set(key, api('GET', path).finally(() => asking.delete(key)));
  return asking.get(key).then(structuredClone); // экраны правят ответ под себя, поэтому каждому своя копия
}
const post = (path, body) => api('POST', path, body);

/** Незаконченный текст: MAX легко закрыть случайно, а конспект на телефоне пишут долго. base: с какого текста начали правку. */
function draft(name, inputs, base = '') {
  const key = `draft.${me.id}.${name}`, first = inputs.map(i => i.value);
  const clear = () => store.set(key, null);
  let old;
  try { old = JSON.parse(store.get(key)); } catch { /* испорченный черновик не нужен */ }
  const found = old?.base === base && old.values.some((v, i) => v !== first[i]);
  if (found) inputs.forEach((x, i) => { x.value = old.values[i]; }); else if (old) clear();
  for (const x of inputs) x.addEventListener('input', () => store.set(key, JSON.stringify({ base, values: inputs.map(i => i.value) })));
  const note = found && h('div', { class: 'row between wrap' }, h('span', { class: 'soft small' }, 'Вернули текст, который вы не сохранили.'),
    btn('Убрать его', () => { inputs.forEach((x, i) => { x.value = first[i]; }); clear(); note.remove(); }, 'quiet'));
  return { clear, note };
}
function signOut() { token = null; me = null; era++; store.set('token', null); tab.set('token', null); }
/** Перекладывает вход в cookie. Если вторая проверка её не увидела, храним вход сами. */
async function adopt(value) {
  token = value; era++;
  await post('/session', { token: value });
  if ((await post('/session', { token: value })).cookie) { token = null; tab.set('token', null); } else tab.set('token', value);
  store.set('token', null); // раньше вход лежал здесь
}
async function signIn(path, body) {
  const r = await post('/login/' + path, body);
  await adopt(r.token);
  store.set('max', max.userId());
  me = await get('/me');
  return r;
}

let toastTimer;
function toast(text, err) {
  const t = $('#toast');
  t.textContent = text;
  t.className = err ? 'on err' : 'on';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = ''; }, err ? 5000 : 2600);
}
/** Действие по кнопке: блокирует повторное нажатие и показывает ошибку. */
const act = fn => async ev => {
  ev?.preventDefault?.();
  const b = ev?.submitter || ev?.currentTarget;
  if (b?.disabled) return;
  if (b) b.disabled = true;
  try { await fn(ev); } catch (e) {
    if (!(e instanceof ApiError)) console.error(e);
    max.buzz('error');
    toast(e instanceof ApiError ? e.message : 'Что-то пошло не так, обновите страницу', true);
  } finally { if (b) b.disabled = false; }
};
function sheet(title, ...body) {
  // первым выделяем заголовок: иначе на телефоне поле ввода сразу поднимает клавиатуру и закрывает окно
  const d = h('dialog', { 'aria-label': title }, h('div', { class: 'stack' }, h('h2', { tabindex: '-1', autofocus: true }, title), body,
    btn('Закрыть', () => d.close(), 'quiet')));
  d.addEventListener('close', () => { d.remove(); setTimeout(() => { if (!document.querySelector('dialog[open]')) closeStep(); }); });
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  document.body.append(d);
  d.showModal();
  if (!history.state?.sheet) { // «назад» на телефоне закрывает окно, а не уводит с экрана или с сайта
    history.pushState({ ...history.state, depth: (history.state?.depth || 0) + 1, sheet: true }, '');
    max.backButton(true, back);
  }
  return d;
}
function ask(title, text, yes, fn, look = 'danger') {
  const d = sheet(title, h('p', {}, text), btn(yes, act(async () => { await fn(); d.close(); }), look));
}
async function shareLink(text, path) {
  const url = new URL(path, location.origin).href;
  const r = await max.share(text, url);
  if (r === 'copied') toast('Ссылка скопирована, вставьте её в чат');
  else if (r !== 'failed' && r !== 'cancelled') toast('Готово, ссылка отправлена');
  if (r === 'failed') sheet('Скопируйте ссылку', h('input', { value: url, readonly: true, 'aria-label': 'Ссылка', onfocus: e => e.target.select() }));
}

/** Бот по чатам сам не пишет, это запрещено без договора с MAX. Поэтому сообщение в чат отправляет сам человек. */
const toChat = text => h('button', { type: 'button', class: 'icon yes', onclick: act(() => shareLink((me.demo ? 'Демо ВятГУру, не настоящее сообщение: ' : '') + text, me.app_link)) }, 'В чат MAX');

// ---------- даты ----------
const MONTH = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const WEEK = ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'];
const DAY = ['воскресенье', 'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота'];
const p2 = n => String(n).padStart(2, '0');
const parse = iso => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
const iso = d => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
const shift = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };
const human = s => { const d = parse(s); return `${d.getDate()} ${MONTH[d.getMonth()]}`; };
const clock = ts => new Date(ts * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' });
const mskMinutes = () => { const [a, b] = clock(Date.now() / 1000).split(':'); return a * 60 + +b; };
const mins = t => { const [a, b] = t.split(':'); return a * 60 + +b; };

// ---------- переходы ----------
// Адрес не меняем: в нём лежат данные запуска MAX. Экран хранится в history.state и переживает обновление.
let current, last = '', timer, shownScreen;
async function go(name, args = {}, replace = false) {
  await closeStep();
  const depth = replace ? (history.state?.depth || 0) : (history.state?.depth || 0) + 1;
  history[replace ? 'replaceState' : 'pushState']({ name, args, depth }, '');
  return show();
}
const back = () => { // открытое окно закрываем первым, а экран под ним остаётся
  const top = [...document.querySelectorAll('dialog[open]')].at(-1);
  return top ? top.close() : leave();
};
const leave = () => history.state?.depth ? history.back() : go('today', {}, true);
let stepping = null;
/** Убирает из истории шаг, который добавило открытое окно. */
function closeStep() {
  if (!stepping && history.state?.sheet) stepping = new Promise(done => {
    const end = () => { window.removeEventListener('popstate', end); clearTimeout(late); stepping = null; max.backButton((history.state?.depth || 0) > 0, back); done(); };
    const late = setTimeout(end, 500);
    window.addEventListener('popstate', end);
    history.back();
  });
  return stepping;
}
window.addEventListener('popstate', () => {
  if (stepping) return;
  const open = document.querySelectorAll('dialog[open]');
  open.forEach(d => d.close());
  if (open.length && !history.state?.sheet) { max.backButton((history.state?.depth || 0) > 0, back); return; }
  show();
});

const OFFICE = ['chats', 'broadcast', 'directory', 'places', 'profile', 'welcome', 'link']; // всё, что есть у чисто административной учётки
const STUDY = ['graph', 'material', 'add', 'edit', 'quiz', 'rating']; // граф, конспекты и тесты есть только у студентов
const studies = () => me?.role !== 'teacher' && !me?.office;
async function show() {
  if (me?.office && !OFFICE.includes(history.state?.name)) history.replaceState({ name: 'chats', args: {}, depth: history.state?.depth || 0 }, '');
  else if (me && !studies() && STUDY.includes(history.state?.name)) history.replaceState({ name: 'today', args: {}, depth: history.state?.depth || 0 }, '');
  const st = history.state || { name: 'today', args: {} };
  const screen = screens[st.name] || screens.today;
  const run = current = { screen, args: st.args, name: screens[st.name] ? st.name : 'today' };
  clearTimeout(timer);
  const bones = setTimeout(() => { // долгая загрузка: заготовка вместо пустоты
    if (run !== current || shownScreen === st.name) return;
    root.dataset.screen = 'load';
    root.replaceChildren(...[34, 120, 64, 64, 64].map(x => h('div', { class: 'bone', css: { '--h': x + 'px' } })));
    chrome(run);
  }, 250);
  let data;
  try { data = screen.load ? await screen.load(st.args) : null; } catch (e) {
    clearTimeout(bones);
    if (run !== current || e.status === 401) return;
    chrome(run);
    shownScreen = ''; root.dataset.screen = 'error';
    root.replaceChildren(h('div', { class: 'stack' }, h('h1', {}, 'Не получилось открыть'), h('p', {}, e.message),
      ![403, 404].includes(e.status) && btn('Повторить', show, 'main'), !me?.office && /выберите.* групп/i.test(e.message) && btn('Выбрать группу', () => go('profile')), // отказ повтором не исправить
      btn('На главную', () => go('today', {}, true), 'quiet')));
    if (!e.status || e.status >= 500) timer = setTimeout(() => { if (run === current) show(); }, 10000); // связь вернётся, экран откроется сам
    return;
  }
  clearTimeout(bones);
  if (run !== current) return;
  last = JSON.stringify(data);
  const moved = shownScreen !== st.name;
  shownScreen = st.name;
  draw(run, data);
  root.classList.remove('enter');
  if (moved && st.name !== 'graph') { void root.offsetWidth; root.classList.add('enter'); }
  scrollTo(0, 0);
  root.focus({ preventScroll: true });
  if (screen.poll) timer = setTimeout(() => poll(run), screen.poll);
}
function chrome(run) {
  const tab = run.screen.tab, nav = $('#nav'), demo = $('#demo');
  nav.hidden = !me || ['welcome', 'link'].includes(run.name);
  nav.classList.toggle('deep', !tab); // на телефоне вложенные экраны без нижней панели
  $('#navme')?.replaceChildren(icon('user'), h('span', {}, me?.name || '', h('small', {}, me?.office ? 'Администратор' : me?.role === 'teacher' ? 'Преподаватель' : me?.grp || '')));
  nav.querySelectorAll('[data-tab]').forEach(b => { b.hidden = b.dataset.tab !== 'directory' && ['chats', 'broadcast', 'profile'].includes(b.dataset.tab) !== !!me?.office || b.dataset.tab === 'graph' && !studies(); });
  nav.querySelectorAll('button').forEach(b => b.dataset.tab === tab ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  max.backButton((history.state?.depth || 0) > 0, back);
  demo.hidden = !me?.demo;
  if (me?.demo) demo.replaceChildren(h('span', {}, `Демо: ${me.name}`),
    h('button', { type: 'button', onclick: act(pickPerson) }, 'Сменить'));
  root.style.setProperty('--bar', demo.offsetHeight + 'px'); // карта занимает всё, что осталось под этой строкой
}
function draw(run, data) {
  root.dataset.screen = run.name;
  root.replaceChildren(...[run.screen.view(data, run.args)].flat(9).filter(Boolean));
  chrome(run);
}
/** Обновление само по себе не должно стирать начатый ввод и закрывать раскрытое. */
function redraw(run, data) {
  const name = x => x.getAttribute('aria-label') || x.placeholder, fields = () => [...root.querySelectorAll('input:not([type=checkbox],[type=file]),textarea')];
  const typed = new Map(fields().filter(x => x.value).map(x => [name(x), x.value]));
  const open = new Set([...root.querySelectorAll('details[open]>summary')].map(x => x.textContent));
  draw(run, data);
  for (const x of fields()) if (typed.has(name(x))) x.value = typed.get(name(x));
  for (const x of root.querySelectorAll('details>summary')) if (open.has(x.textContent)) x.parentElement.open = true;
}
async function poll(run) {
  if (run !== current) return;
  const typing = root.contains(document.activeElement) && document.activeElement.matches('input,textarea,select');
  if (!document.hidden && !typing) {
    try {
      const data = await run.screen.load(run.args);
      if (run !== current) return;
      $('#offline').hidden = true;
      const s = JSON.stringify(data);
      if (s !== last) { last = s; const y = scrollY; redraw(run, data); scrollTo(0, y); }
    } catch (e) {
      if (run !== current) return;
      if (!e.status || e.status >= 500) $('#offline').hidden = false; else return show();
    }
  }
  timer = setTimeout(() => poll(run), run.screen.poll);
}
const refresh = async () => { const y = scrollY; await show(); scrollTo(0, y); };
const backBtn = (text = 'Назад') => h('button', { type: 'button', class: 'back', onclick: back }, icon('back'), text);

/** В демо можно стать любым человеком из тестовой базы, комната остаётся той же. */
async function pickPerson() {
  const [{ teachers, students, admins }, busy] = await Promise.all([get('/demo/people'), get('/demo/busy')]);
  const row = (p, note) => h('button', { type: 'button', class: 'item', 'aria-current': String(p.id === me.person), onclick: act(async () => {
    d.close(); picked = known = null;
    await signIn('demo', { person: p.id, room: me.room, device: device() });
    await go('today', {}, true);
  }) }, h('span', { class: 'grow' }, p.name, h('span', { class: 'soft small block' }, note + (p.id !== me.person && busy.includes(p.id) ? ', занят другим гостем' : ''))));
  const d = sheet('За кого войти', h('p', { class: 'small soft' }, 'Тестовая база: люди вымышлены, группы и предметы настоящие.'),
    h('div', { class: 'scroll people' }, admins.length > 0 && [h('h2', {}, 'Администратор'), h('div', { class: 'list' }, admins.map(a => row(a, 'чаты групп, сообщения всем')))], h('h2', {}, 'Преподаватели'), h('div', { class: 'list' }, teachers.map(t => row(t, t.subjects.join(', ')))),
      [...new Set(students.map(x => x.grp))].map(g => [h('h2', {}, g), h('div', { class: 'list' }, students.filter(x => x.grp === g).map(x => row(x, `${x.subgroup} подгруппа`)))])));
}

// ---------- вход ----------
const screens = {};
/** Номер этого браузера: по нему сервер понимает, что студента уже занял другой телефон. */
function device() {
  let id = store.get('device');
  if (!id) { id = [...crypto.getRandomValues(new Uint8Array(16))].map(x => x.toString(16).padStart(2, '0')).join(''); store.set('device', id); }
  return id;
}
const showPassword = input => h('label', { class: 'check' }, h('input', { type: 'checkbox', onchange: e => { input.type = e.target.checked ? 'text' : 'password'; } }), 'Показать пароль');
const testForm = () => {
  const login = h('input', { name: 'login', autocapitalize: 'none', autocomplete: 'off', spellcheck: 'false', required: true, placeholder: 'student' });
  const password = h('input', { name: 'password', autocapitalize: 'none', autocomplete: 'off', spellcheck: 'false', type: 'password', required: true });
  const d = sheet('Тестовый вход', h('p', {}, 'Для экспертов: логин и пароль с листка команды. Люди внутри вымышлены, комната одна на всех: очередь, рейтинг и объявления общие.'),
    h('form', { class: 'stack', onsubmit: act(async () => {
      const { instead } = await signIn('account', { login: login.value, password: password.value, init_data: max.initData(), device: device() });
      d.close();
      await enter();
      if (instead) sheet(`Вы вошли как ${me.name}`, h('p', {}, `${instead}: за этого студента уже вошли с другого телефона. Вам достался другой студент той же группы, ${me.grp}.`));
    }) }, h('label', {}, 'Логин', login), h('label', {}, 'Пароль', password), showPassword(password), h('button', { class: 'btn main wide' }, 'Войти')));
};
const guest = async role => { await signIn('guest', { role, init_data: max.initData(), device: device() }); await enter(); };
/** Попробовать без пароля. Логины с листка команды подходят по-прежнему, поэтому их форма рядом. */
const testBtn = () => cfg.guest ? h('section', { class: 'stack tight guest' },
  btn('Попробовать как студент', act(() => guest('student')), 'main wide'),
  h('div', { class: 'pair' }, btn('Староста', act(() => guest('elder'))), btn('Преподаватель', act(() => guest('teacher')))),
  h('p', { class: 'small soft' }, 'Без пароля и регистрации. Люди внутри вымышлены, комната одна на всех.'),
  btn('Войти по тестовому логину', testForm, 'quiet'))
  : cfg.test && btn('Тестовый вход для экспертов', testForm, 'wide');
const accountForm = (button, cls = 'main wide') => {
  const login = h('input', { name: 'login', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', required: true, placeholder: 'stud000000' });
  const password = h('input', { name: 'password', type: 'password', autocomplete: 'current-password', required: true });
  return h('form', { class: 'stack', onsubmit: act(async () => {
    await signIn('account', { login: login.value, password: password.value, init_data: max.initData(), device: device() });
    password.value = '';
    return enter();
  }) },
  h('label', {}, 'Логин цифрового аккаунта ВятГУ', login), h('label', {}, 'Пароль', password),
  h('button', { class: 'btn ' + cls }, button),
  h('p', { class: 'small soft' }, 'Пока подходят только учётки участников пилота. Пароль проверяет наш сервер, в ВятГУ он не отправляется.'));
};
const owl = () => { // сова с герба ВятГУ
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 400 330'); svg.setAttribute('aria-hidden', 'true');
  for (const [d, fill] of [
    ['M62 330V120C62 84 64 48 58 14c40 2 78 18 100 40h84c22-22 60-38 100-40-6 34-4 70-4 106v210z', '#FFED00'],
    ['M62 330V190c34 20 52 70 54 140zM338 330V190c-34 20-52 70-54 140z', '#E8D200'],
    ['M58 14c40 2 78 18 100 40-34 0-70 14-96 44 0-30 0-58-4-84zM342 14c-40 2-78 18-100 40 34 0 70 14 96 44 0-30 0-58 4-84z', '#FFF680'],
    ['M200 134a62 62 0 1 1-124 0 62 62 0 0 1 124 0zM324 134a62 62 0 1 1-124 0 62 62 0 0 1 124 0z', '#fff'],
    ['M178 134a40 40 0 1 1-80 0 40 40 0 0 1 80 0zM302 134a40 40 0 1 1-80 0 40 40 0 0 1 80 0z', '#003A85'],
    ['M160 118a13 13 0 1 1-26 0 13 13 0 0 1 26 0zM284 118a13 13 0 1 1-26 0 13 13 0 0 1 26 0z', '#fff'],
    ['M182 176h36l-18 38z', '#101623'],
    ['M146 236q18 22 36 0 18 22 36 0 18 22 36 0v10q-18 22-36 0-18 22-36 0-18 22-36 0zM146 276q18 22 36 0 18 22 36 0 18 22 36 0v10q-18 22-36 0-18 22-36 0-18 22-36 0z', '#D9C400'],
  ]) { const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); p.setAttribute('fill', fill); svg.append(p); }
  return svg;
};
const gate = (...body) => h('div', { class: 'gate' }, h('div', { class: 'art' }, owl()), h('div', { class: 'form' }, h('h1', {}, 'ВятГУру'), body));
screens.welcome = {
  view() {
    const inMaxLink = cls => cfg.bot && ext('Открыть в MAX', `https://max.ru/${encodeURIComponent(cfg.bot)}?startapp${/^[\w-]+$/.test(start) ? '=' + start : ''}`, 'btn wide' + cls);
    if (cfg.max && cfg.guest) return gate(h('p', { class: 'big' }, 'Конспекты, граф тем и тесты по вашим лекциям'), testBtn(),
      h('section', { class: 'stack tight' }, h('h2', {}, 'Учитесь в ВятГУ?'), h('p', {}, 'Со своей группой сервис работает в MAX: он узнаёт вас по профилю.'), inMaxLink('')),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
    if (cfg.max) return gate(h('p', { class: 'big' }, 'Зайдите через MAX'),
      h('p', {}, 'Приложение узнаёт вас по профилю MAX, поэтому в браузере оно не открывается.'),
      inMaxLink(' main'),
      testBtn(),
      max.inMax && h('p', { class: 'small soft' }, 'Уже в MAX? Закройте мини-приложение и откройте снова.'),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
    return gate(
      h('p', {}, 'Расписание группы, конспекты и очередь к преподавателю.'),
      cfg.account ? accountForm('Войти') : h('p', {}, 'Вход по цифровому аккаунту ВятГУ скоро подключим. Пока всё можно попробовать в демо.'),
      cfg.demo && btn('Открыть демо', act(async () => { await signIn('demo', { room: '' }); return enter(); }), cfg.account ? 'wide' : 'main wide'),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
  },
};
/** Один раз после первого входа через MAX, потом из профиля. */
screens.link = {
  view: () => gate(h('p', { class: 'big' }, 'Привяжите учётку ВятГУ'),
    h('p', {}, 'Это нужно один раз. Имя и группа подставятся сами, а объявления преподавателей увидит только их получатель.'),
    accountForm('Привязать'), testBtn()),
};

/** После входа: выполняем то, зачем пришли по ссылке, иначе открываем главную. */
async function enter() {
  const p = start; start = '';
  if (me.demo && /^demo_/.test(p) && p.length === 17) toast('Вы в общей демо-комнате');
  const what = p.replace(/^demo_.{12}/, '');
  const shared = /^g_((?:[0-9a-f]{2})+)_(\d)$/i.exec(what);
  if (what.startsWith('g_') && !shared) toast('Ссылка на расписание повреждена, попросите прислать её ещё раз', true);
  if (shared && !me.office && me.role !== 'teacher') {
    const [, hex, sub] = shared;
    const grp = new TextDecoder().decode(new Uint8Array(hex.match(/../g).map(x => parseInt(x, 16))));
    const set = async () => { await api('PATCH', '/me', { grp, subgroup: +sub || 0 }); me = await get('/me'); };
    if (!me.grp) await set().catch(e => toast(e.message, true));
    else if (me.grp !== grp || me.subgroup !== +sub) ask('Сменить группу?', `Вам прислали расписание: ${grp}${+sub ? `, подгруппа ${sub}` : ''}. Сейчас у вас ${me.grp}.`, 'Сменить', async () => { await set(); await refresh(); });
  }
  if (what.startsWith('m_')) return go('shared', { code: what.slice(2) }, true);
  if (what.startsWith('q_')) return go('reception', { code: what.slice(2) }, true);
  return go(me.grp || me.office ? 'today' : 'profile', {}, true);
}

// ---------- профиль ----------
function groupPicker(onPick) {
  const list = h('div', { class: 'list' });
  let seq = 0;
  const find = async q => {
    const n = ++seq;
    try {
      const names = await get('/groups?q=' + encodeURIComponent(q));
      if (n === seq) list.replaceChildren(...(names.length ? names.map(x => h('button', { type: 'button', class: 'item', onclick: act(() => onPick(x)) }, x))
        : [h('p', { class: 'soft' }, 'Такой группы нет в расписании')]));
    } catch (e) { list.replaceChildren(h('p', { class: 'late' }, e.message)); }
  };
  find('');
  let wait;
  return [h('input', { type: 'search', placeholder: 'Например, ИВТб-1301', 'aria-label': 'Шифр группы',
    oninput: e => { clearTimeout(wait); wait = setTimeout(() => find(e.target.value), 250); } }), h('div', { class: 'scroll' }, list)];
}
screens.profile = {
  get tab() { return me?.office ? 'profile' : undefined; },
  load: async () => (me = await get('/me')),
  view(u) {
    const save = async body => { await api('PATCH', '/me', body); await refresh(); };
    const name = h('input', { value: u.name, maxlength: 80, required: true });
    const teacher = u.role === 'teacher', part = (title, ...items) => { const own = items.flat(9).filter(Boolean); return own.length > 0 && h('section', { class: 'stack part' }, h('h2', {}, title), own); };
    const pickGroup = then => { const d = sheet('Группа', groupPicker(async g => { d.close(); await then(g); })); };
    if (!u.grp && !u.office) return h('div', { class: 'stack' }, h('h1', {}, 'Выберите группу'), teacher && h('p', { class: 'soft' }, 'Любую, у которой ведёте пары: по ней откроется расписание.'),
      // из MAX сюда попадает и эксперт: без этой кнопки логин с листка вводить негде
      cfg.test && max.inMax && !u.demo && h('div', { class: 'stack tight' }, testBtn(), h('h2', {}, 'Или откройте расписание своей группы')),
      groupPicker(async g => { await api('PATCH', '/me', { grp: g }); me = await get('/me'); return go('today', {}, true); }),
      cfg.account && max.inMax && !u.account && !u.demo && btn('Привязать учётку ВятГУ', () => go('link')),
      btn('Выйти', act(async () => { await post('/logout'); signOut(); return go('welcome', {}, true); }), 'quiet'));
    const line = (label, value) => h('div', {}, h('span', { class: 'soft small block' }, label), h('span', {}, value));
    return h('div', { class: 'stack profile' }, !u.office && backBtn(), h('div', {}, h('h1', {}, u.fixed.includes('name') ? u.name : 'Профиль'),
      h('p', { class: 'soft' }, u.office ? 'Администратор: ведёт список чатов и пишет всем группам' : teacher ? 'Преподаватель' : u.elder ? `Староста, ${u.grp}` : `Студент, ${u.grp}`)),
    studies() && h('button', { type: 'button', class: 'score-link', onclick: () => go('rating') }, icon('repeat'), h('span', { class: 'grow' }, h('b', {}, 'Рейтинг по тестам'), h('span', { class: 'small block' }, 'Ваше место в группе и баллы')), icon('next')),
    part('Обо мне',
      u.fixed.includes('name') ? null : h('form', { class: 'stack', onsubmit: act(() => save({ name: name.value }).then(() => toast('Сохранено'))) },
        h('label', {}, u.office ? 'Имя' : 'Как вас видят в очереди', name), h('button', { class: 'btn' }, 'Сохранить имя')),
      teacher && [!u.demo && line('В расписании', u.person), u.subjects.length > 0 && line('Предметы', u.subjects.join(', ')), u.groups.length > 0 && line('Группы', u.groups.map(shortGroup).join(', '))],
      teacher && !u.groups.length && [line('Открыто расписание группы', u.grp), btn('Открыть другую группу', () => pickGroup(g => save({ grp: g })))],
      cfg.account && max.inMax && !u.account && !u.demo && btn('Привязать учётку ВятГУ', () => go('link')),
      !teacher && cfg.teacher && !u.demo && !u.office && btn('Я преподаватель', () => {
        const code = h('input', { type: 'password', autocomplete: 'off' }), who = h('input', { placeholder: 'Иванова А.И.', maxlength: 80 });
        const d = sheet('Я преподаватель', h('label', {}, 'Фамилия и инициалы, как в расписании', who), h('label', {}, 'Ваш личный код от команды', code), h('p', { class: 'small soft' }, 'Темы можно ставить только на свои пары.'), btn('Подтвердить', act(async () => { await post('/me/teacher', { code: code.value, name: who.value }); d.close(); await refresh(); }), 'main'));
      }),
      !u.demo && u.office && btn('Я ещё и студент, выбрать группу', () => pickGroup(async g => { await api('PATCH', '/me', { grp: g }); me = await get('/me'); return go('today', {}, true); }))),
    !teacher && !u.office && part('Учёба', subPicker(u.subgroup, v => save({ subgroup: v })),
      btn('Деление на подгруппы', () => go('split')),
      !u.fixed.includes('group') && btn('Сменить группу', () => pickGroup(g => save({ grp: g })))),
    u.admin && !u.office && part('Для администратора', btn('Чаты групп', () => go('chats')), btn('Сообщение всем группам', () => go('broadcast'))),
    part('Тестовый вход',
      u.admin && !u.demo && btn('Тестовые роли', act(async () => { await signIn('test'); return go('today', {}, true); })),
      !u.demo && max.inMax && testBtn(),
      u.demo && h('p', { class: 'small soft' }, u.shared ? 'Вы в общей демо-комнате: в ней все, кто вошёл тестовым логином.' : 'Это отдельная демо-комната. Чтобы попасть в общую, выйдите и войдите тестовым логином.'),
      u.demo && btn('Позвать в эту демо-комнату', act(() => shareLink('Демо ВятГУру, заходи в мою комнату', u.room_link))),
      u.reset && btn('Начать демо-комнату заново', () => ask('Начать комнату заново?', 'Записи, объявления, ответы и правки всех гостей исчезнут, вернётся начальное наполнение. Всем остальным придётся войти ещё раз.', 'Начать заново', async () => { const r = await post('/demo/reset'); await adopt(r.token); me = await get('/me'); await refresh(); toast('Комната как в начале'); })),
      u.demo && max.inMax && cfg.max && btn('Вернуться к себе', act(async () => { await signIn('max', { init_data: max.initData() }); return go('today', {}, true); }))),
    part('Данные и вход', studies() && ai.forProfile(),
      btn('Выйти', act(async () => { await post('/logout'); signOut(); return go('welcome', {}, true); })),
      !u.shared && btn('Удалить мои данные', () => ask('Удалить всё?', 'Материалы, ответы и записи в очереди исчезнут. Материалы пропадут и у тех, с кем вы поделились. Вернуть их нельзя.', 'Удалить', async () => { await api('DELETE', '/me'); signOut(); go('welcome', {}, true); }), 'quiet danger')));
  },
};
const seg = (label, options, value, onPick) => h('div', { class: 'seg', role: 'group', 'aria-label': label },
  options.map(([v, text]) => h('button', { type: 'button', 'aria-pressed': String(v === value), onclick: act(() => onPick(v)) }, text)));
const tabs = (...a) => { const el = seg(...a); el.className = 'tabs'; return el; };
const subPicker = (value, onPick) => h('div', { class: 'stack tight' }, h('span', { class: 'soft small' }, 'Моя подгруппа'),
  seg('Моя подгруппа', [[1, '1'], [2, '2'], [3, '3'], [0, 'Не делимся']], value, onPick));

const chat = chatsUi({ h, btn, ext, act, get, post, api, go, sheet, ask, toast, refresh, backBtn, me: () => me });
screens.chats = chat.screen;
const split = splitUi({ h, btn, act, get, post, sheet, ask, toast, refresh, backBtn, tint, human, week: d => WEEK[parse(d).getDay()], when: ts => when(ts) });
screens.split = split.screen;
const rating = ratingUi({ h, btn, act, get, post, go, toast, refresh, backBtn, tabs, plural });
rating.onQuiz(() => startQuiz({}));
const pulse = pulseUi({ h, btn, icon, act, get, post, go, toast, refresh, backBtn, human, me: () => me });
screens.questions = pulse.screen;
const deadlines = deadlinesUi({ h, btn, icon, act, api, get, post, go, ask, toast, refresh, backBtn, plural, when: ts => when(ts), shortGroup: g => shortGroup(g), me: () => me });
screens.deadlines = deadlines.screen;
const coursework = courseworkUi({ h, btn, icon, act, api, get, post, go, back: () => back(), sheet, ask, toast, refresh, backBtn, plural, when: ts => when(ts), shortGroup: g => shortGroup(g), me: () => me });
screens.coursework = coursework.screen; screens.newCoursework = coursework.create;
screens.rating = rating.screen;
const alerts = alertsUi({ h, btn, icon, act, get, post, api, ask, toast, refresh, backBtn, when: ts => when(ts), toChat: text => toChat(text), me: () => me });
screens.broadcast = alerts.screen;
const places = placesUi({ h, btn, ext, get, go, backBtn, tabs, shift, human, week: d => WEEK[parse(d).getDay()], mins, mskMinutes, when: ts => when(ts) });
screens.places = places.screen;
const ai = aiUi({ h, btn, act, get, post, sheet, toast, refresh, render: (...a) => render(...a), startQuiz: x => startQuiz(x), cfg: () => cfg, me: () => me });

// ---------- расписание ----------
let wholeGroup = false, nearby = [];
let oneGroup = false; // преподаватель выбрал одну группу, иначе видит свои пары во всех
const everywhere = () => me.role === 'teacher' && me.groups.length > 1 && !oneGroup;
const SCHEDULE_PAGE = 'https://old.vyatsu.ru/studentu-1/spravochnaya-informatsiya/raspisanie-zanyatiy-dlya-studentov.html';
const planned = r => r.start_at * 1000 > Date.now();
/** «до 17:05» у идущего приёма, «28 декабря, 14:00–15:30» у запланированного. */
const over = r => r.state !== 'done' && r.until_at * 1000 <= Date.now(); // время вышло, но очередь ещё не разошлась
const span = r => over(r) ? `время вышло в ${clock(r.until_at)}` : planned(r) ? `${new Date(r.start_at * 1000).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', timeZone: 'Europe/Moscow' })}, ${clock(r.start_at)}–${clock(r.until_at)}` : `до ${clock(r.until_at)}`;
const liveRow = r => h('button', { type: 'button', class: 'alert', onclick: () => go('reception', { code: r.code }) },
  h('span', { class: 'grow' }, h('strong', {}, planned(r) ? `${r.teacher}, приём ${span(r)}` : `${r.teacher} принимает`), h('span', { class: 'small' }, `${r.subject}, ${r.room}${planned(r) ? '' : `, ${span(r)}`}`)),
  h('span', { class: 'count' }, h('b', {}, String(r.waiting)), r.joined ? 'вы тоже' : 'в очереди'));
/** Приём в расписании стоит как пара: в свой день и час. Начатый сразу стоит с минуты, когда его открыли. */
const inPlan = r => { const at = r.start_at || r.created_at; return { meet: r, start: clock(at), end: clock(r.until_at), date: new Date(at * 1000).toLocaleDateString('sv-SE', { timeZone: 'Europe/Moscow' }) }; };
const meetRow = x => h('button', { type: 'button', class: 'lesson meet', onclick: () => go('reception', { code: x.meet.code }) },
  h('span', { class: 'time' }, h('span', {}, x.start), h('small', {}, x.end)),
  h('span', { class: 'grow' }, h('span', { class: 'name' }, 'Приём: ', x.meet.subject), h('span', { class: 'soft small' }, [me.role !== 'teacher' && x.meet.teacher, x.meet.joined ? 'вы в очереди' : `в очереди ${x.meet.waiting}`].filter(Boolean).join(', '))),
  h('span', { class: 'room' }, x.meet.room));
screens.today = {
  tab: 'today', poll: 10000,
  async load({ day }) {
    if (!me.grp) { queueMicrotask(() => go('profile', {}, true)); return null; }
    const [s, live, g, notes, groupChat, calls, asked, due] = await Promise.all([get(`/schedule?everywhere=${everywhere()}${day ? '&day=' + day : ''}`).catch(e => {
      if (e.status !== 503 && e.status !== 404) throw e;
      return { missing: e.message, wrong: e.status === 404 }; // без расписания остальное на экране работает
    }), get('/receptions'), studies() ? get('/graph') : { nodes: [] }, get('/notices'), get('/chat'), get('/alerts'), get('/pulse/new'), get('/deadlines')]);
    const d = await directory();
    if (!s.missing && s.today >= s.from && s.today <= s.to) nearby = s.next && !ahead(s.lessons, s.today) ? [...s.lessons, ...await get(`/schedule?everywhere=${everywhere()}&day=${s.next}`).then(x => x.lessons, () => [])] : s.lessons; // расписание приходит по две недели: в последние выходные следующая пара уже в новом файле
    return { s, live, notes, groupChat, calls, asked, due, d, gaps: g.nodes.filter(n => n.level === 'gap'), minute: mskMinutes() }; // минута перерисовывает «ещё 20 мин»
  },
  view(data, args) {
    if (!data) return h('p', {}, 'Выбираем группу');
    const { s, live, gaps, notes, groupChat, calls, asked, due, d: dirs } = data, teacher = me.role === 'teacher';
    const unread = notes.filter(n => !n.read && n.created_at * 1000 > Date.now() - 14 * 864e5);
    return [
      h('section', { class: 'hero' }, h('header', { class: 'top' }, me.groups.length > 1
        ? h('span', { class: 'grow' }, h('select', { 'aria-label': 'Группа', onchange: act(async e => { oneGroup = !!e.target.value; if (oneGroup) { await api('PATCH', '/me', { grp: e.target.value }); me = await get('/me'); } await refresh(); }) },
          h('option', { value: '', selected: everywhere() }, 'Все группы'), me.groups.map(g => h('option', { value: g, selected: !everywhere() && g === me.grp }, g.split('-').slice(0, 2).join('-')))))
        : h('h1', { class: 'grow' }, me.grp.split('-').slice(0, 2).join('-')),
        !everywhere() && round('share', 'Поделиться расписанием', act(() => shareLink(`Расписание ${me.grp}${me.subgroup ? `, подгруппа ${me.subgroup}` : ''}`, me.group_link))),
        round('user', 'Профиль', () => go('profile'))),
      s.missing ? h('div', { class: 'next' }, h('span', { class: 'what' }, 'Расписания пока нет')) : upcoming(s, dirs)),
      h('div', { class: 'today' }, h('div', { class: 'rail' }, alerts.fresh(calls), gaps.length > 0 && h('button', { type: 'button', class: 'todo', onclick: () => go('graph') }, icon('graph'), h('span', { class: 'grow line' }, h('b', {}, 'Повторить'), h('span', { class: 'soft small' }, gaps.map(g => g.title).join(', '))), icon('next')),
        studies() && h('button', { type: 'button', class: 'todo', onclick: () => go('rating') }, icon('repeat'), h('span', { class: 'grow line' }, h('b', {}, 'Рейтинг по тестам'), h('span', { class: 'soft small' }, 'Ваше место в группе и на потоке')), icon('next')),
        live.length > 0 && h('section', { class: 'live' }, live.map(liveRow)), pulse.rail(asked), deadlines.rail(due), !everywhere() && chat.button(groupChat),
        !teacher && unread.length > 0 && h('section', { class: 'list' }, inbox(unread.slice(0, 2))),
        !teacher && (notes.length > Math.min(unread.length, 2) || calls.some(a => a.read)) && h('button', { type: 'button', class: 'link', onclick: () => go('notices') }, unread.length > 2 ? `Все объявления, непрочитанных ещё ${unread.length - 2}` : 'Прошлые объявления'),
        teacher && btn([icon('write'), 'Написать группе'], writeToGroup, 'wide write')),
      h('div', { class: 'plan' }, s.missing ? this.noPlan(s, args) : this.plan(s, args, live.map(inPlan)))),
    ];
  },
  noPlan: (s, args) => [h('h2', {}, 'Расписание'), h('p', {}, `${s.missing}.`),
    s.wrong ? btn('Проверить группу', () => go('profile')) : [h('p', { class: 'soft' }, 'Сохранённой копии на эти дни нет. Когда сайт ответит, пары появятся здесь сами.'), h('p', {}, ext('Расписание на сайте ВятГУ', SCHEDULE_PAGE)), args.day && btn('К сегодняшним парам', () => go('today', {}, true))]],
  plan(s, args, meets) {
    const teacher = me.role === 'teacher', inside = s.today >= s.from && s.today <= s.to;
    const day = args.day && args.day >= s.from && args.day <= s.to ? args.day : inside ? s.today : s.from;
    const show = s.lessons.filter(x => wholeGroup || x.mine), all = everywhere();
    const days = []; for (let d = s.from; d <= s.to; d = shift(d, 1)) days.push(d);
    const pickDay = d => go('today', { day: d }, true);
    const strip = h('div', { class: 'days' },
      s.prev && h('button', { type: 'button', 'aria-label': 'Предыдущие две недели', onclick: () => pickDay(s.prev) }, '‹'),
      days.map(d => h('button', { type: 'button', 'aria-pressed': String(d === day), class: (d === s.today ? 'now ' : '') + (show.concat(meets).some(x => x.date === d) ? '' : 'free'), onclick: () => pickDay(d), 'aria-label': human(d) },
        h('small', {}, WEEK[parse(d).getDay()]), h('b', {}, String(parse(d).getDate())),
        h('i', {}, [...new Set(show.filter(x => x.date === d).map(x => x.start))].slice(0, 5).map(t => h('u', { css: tint(show.find(x => x.date === d && x.start === t).subject) }))))),
      s.next && h('button', { type: 'button', 'aria-label': 'Следующие две недели', onclick: () => pickDay(s.next) }, '›'));
    requestAnimationFrame(() => { const b = strip.querySelector('[aria-pressed=true]'); if (b) strip.scrollLeft = b.offsetLeft - strip.clientWidth / 2 + 24; });
    // Выбранный день и дальше подряд до конца периода: завтрашние пары видны без лишних нажатий.
    const list = days.filter(d => d === day || (d > day && show.concat(meets).some(x => x.date === d))).map(d => {
      const lessons = show.concat(meets).filter(x => x.date === d).sort((a, b) => a.start.localeCompare(b.start)), name = DAY[parse(d).getDay()];
      return [h('h2', { class: 'date' }, d === s.today ? 'Сегодня' : d === shift(s.today, 1) ? 'Завтра' : name[0].toUpperCase() + name.slice(1), h('span', {}, ` ${human(d)}`)),
        lessons.length ? h('div', { class: 'lessons' }, lessons.map((x, i) => x.meet ? meetRow(x) : [i > 0 && !lessons[i - 1].meet && pause(lessons[i - 1], x), lesson(x, s)])) : h('p', { class: 'soft' }, 'Пар нет')];
    });
    return [
      all ? s.skipped?.length > 0 && h('p', { class: 'small late' }, `Не загрузилось расписание: ${s.skipped.map(shortGroup).join(', ')}.`) : h('div', { class: 'row between' }, tabs('Чьё расписание', [[false, !teacher && me.subgroup ? `${me.subgroup} подгруппа` : 'Мои пары'], [true, 'Вся группа']], wholeGroup, v => { wholeGroup = v; return refresh(); }),
        !teacher && Object.keys(s.subgroups).length > 0 && btn('Подгруппы', () => subjectSubs(s.subgroups), 'quiet', { 'aria-label': 'Подгруппы по предметам' })),
      wide.matches ? week(s, day, show, pickDay, meets) : [strip, list],
      h('p', { class: 'small soft gap' }, ext('Расписание на сайте ВятГУ', s.source), `, обновлено ${when(s.updated_at)}`), s.stale && h('p', { class: 'small late' }, 'Сайт ВятГУ сейчас не отвечает, это сохранённая копия.')];
  },
};
wide.addEventListener('change', () => { if (me) refresh(); });
const inMinutes = n => n < 60 ? `${n} мин` : `${Math.floor(n / 60)} ч${n % 60 ? ` ${n % 60} мин` : ''}`;
const ahead = (lessons, today) => { const t = mskMinutes(); return lessons.find(x => x.mine && (x.date > today || (x.date === today && mins(x.end) > t))); };
/** Главное на экране: какая пара идёт или будет следующей и куда идти. */
function upcoming(s, dirs) {
  const t = mskMinutes(), x = ahead(nearby, s.today);
  if (!x) return h('div', { class: 'next' }, h('span', { class: 'what' }, 'Ближайших пар нет'));
  const today = x.date === s.today, on = today && t >= mins(x.start), name = DAY[parse(x.date).getDay()];
  const at = on ? ['Идёт сейчас, ещё ', h('b', {}, inMinutes(mins(x.end) - t))] : today ? ['Следующая через ', h('b', {}, inMinutes(mins(x.start) - t)), `, в ${x.start}`]
    : ['Следующая: ', h('b', {}, x.date === shift(s.today, 1) ? 'завтра' : x.date < shift(s.today, 7) ? name : human(x.date)), `, ${x.start}`];
  const b = /^\d+-/.test(x.room) && dirs.buildings.find(v => v.n === +x.room.split('-')[0]);
  return h('button', { type: 'button', class: 'next' + (on ? ' on' : ''), onclick: act(() => lessonSheet(x, s.moodle)) },
    h('span', { class: 'when' }, at), h('span', { class: 'what' + (x.subject.length > 26 ? ' long' : ''), lang: 'ru' }, x.subject), x.room && h('span', { class: 'plate' }, x.room),
    h('span', { class: 'who' }, [x.topic && `Тема: ${x.topic.title}`, x.topic ? x.kind.toLowerCase() : x.kind, me.role !== 'teacher' && x.teacher, everywhere() && x.groups.map(shortGroup).join(', '), b && b.address.replace(/(ул|д)\. /g, '$1.\u00a0')].filter(Boolean).join(', ')),
    on && h('span', { class: 'bar' }, h('i', { css: { width: (t - mins(x.start)) / (mins(x.end) - mins(x.start)) * 100 + '%' } })));
}
const pause = (a, b) => { const n = mins(b.start) - mins(a.end); return n >= 60 && h('p', { class: 'break' }, `Окно ${inMinutes(n)}`); };
const phase = (x, s) => { const t = mskMinutes(); return x.date < s.today || (x.date === s.today && t >= mins(x.end)) ? ' past' : x.date === s.today && t >= mins(x.start) ? ' now' : ''; };
/** Неделя сеткой, только на широком экране. */
function week(s, day, show, pickDay, meets) {
  const start = day => shift(day, -((parse(day).getDay() + 6) % 7));
  // пары этой недели закончились: сразу открываем следующую
  const over = day === s.today && !show.some(x => x.date < shift(start(day), 7) && !phase(x, s).includes('past'));
  const mon = start(over && show.some(x => x.date > day) ? show.find(x => x.date > day).date : day), days = [0, 1, 2, 3, 4, 5, 6].map(i => shift(mon, i)).filter((d, i) => i < 6 || show.some(x => x.date === d));
  const times = [...new Map((show.length ? show : meets).map(x => [x.start, x.end]))].sort();
  const row = x => (times.filter(t => t[0] <= x.start).at(-1) || times[0])[0]; // приём начинается не по звонку: ставим к паре, во время которой он идёт
  return [h('div', { class: 'row between' }, h('h2', {}, `${human(days[0])} – ${human(days.at(-1))}`), h('div', { class: 'row' },
    round('back', 'Прошлая неделя', () => pickDay(shift(mon, -7))), round('next', 'Следующая неделя', () => pickDay(shift(mon, 7))))),
  h('div', { class: 'week', css: { '--n': days.length } }, h('span'), days.map(d => h('div', { class: 'wd' + (d === s.today ? ' now' : '') }, WEEK[parse(d).getDay()], h('span', {}, human(d)))),
    times.map(([start, end]) => [h('div', { class: 'hour' }, start, h('small', {}, end)), days.map(d => h('div', { class: 'slot' }, show.filter(x => x.date === d && x.start === start).map(x =>
      h('button', { type: 'button', class: 'cell' + phase(x, s), css: tint(x.subject), onclick: act(() => lessonSheet(x, s.moodle)) },
        h('b', { lang: 'ru' }, x.subject), x.topic && h('span', { class: 'topic' }, x.topic.title), h('span', {}, [x.kind, everywhere() && x.groups.map(shortGroup).join(', '), x.sub && `${x.sub} подгр.`].filter(Boolean).join(', ')), h('span', { class: 'room' }, x.room))),
      meets.filter(x => x.date === d && row(x) === start).map(x => h('button', { type: 'button', class: 'cell meet', onclick: () => go('reception', { code: x.meet.code }) },
        h('b', { lang: 'ru' }, 'Приём: ', x.meet.subject), h('span', {}, `${x.start}–${x.end}, ${x.meet.joined ? 'вы в очереди' : `в очереди ${x.meet.waiting}`}`), h('span', { class: 'room' }, x.meet.room)))))]))];
}
function lesson(x, s) {
  return h('button', { type: 'button', class: 'lesson' + phase(x, s), css: tint(x.subject), onclick: act(() => lessonSheet(x, s.moodle)) },
    h('span', { class: 'time' }, h('span', {}, x.start), h('small', {}, x.end)),
    h('span', { class: 'grow' }, h('span', { class: 'name' }, x.subject), x.topic && h('span', { class: 'topic' }, x.topic.title),
      h('span', { class: 'soft small' }, [x.kind, everywhere() && x.groups.map(shortGroup).join(', '), x.sub && `подгруппа ${x.sub}`, !everywhere() && x.teacher].filter(Boolean).join(', '))),
    x.room && h('span', { class: 'room' }, x.room));
}
/** Открытый приём по предмету: последний шаг от пробела в знаниях к преподавателю. */
async function openReception(subject) {
  return me.role === 'teacher' ? null : (await get('/receptions')).find(r => r.subject === subject && ['signup', 'live'].includes(r.state));
}
/** Кнопка появляется, только если защита по предмету сейчас идёт. На саму лекцию записаться нельзя. */
function askTeacher(subject) {
  const place = h('div', { hidden: true });
  openReception(subject).then(r => {
    if (!r) return;
    place.append(btn(r.joined ? 'Моя очередь на защиту' : 'Защита практик и лабораторных', () => go('reception', { code: r.code }), 'wide'));
    place.hidden = false;
  }).catch(() => { /* без приёма экран работает как прежде */ });
  return place;
}
let dir;
const directory = async () => (dir ||= await get('/directory'));
/** Преподаватель ставит тему, в начале пары она появится на графе у всей группы. */
function topicForm(x, moodle, done) {
  const title = h('input', { value: x.topic?.title || '', maxlength: 120, placeholder: 'Впишите или выберите ниже' });
  const list = h('div'), filler = h('span', { hidden: true });
  get('/topics/choices?subject=' + encodeURIComponent(x.subject)).then(({ source, items }) => {
    if (!items.length) return;
    if (x.kind.toLowerCase().startsWith('лекц')) { filler.append(btn('Расставить темы по порядку', fill)); filler.hidden = false; }
    list.append(h('p', { class: 'small soft' }, source === 'demo' ? 'Темы курса в Moodle (пример)' : 'Темы курса в Moodle'),
      h('div', { class: 'list scroll choices' }, items.map(t => h('button', { type: 'button', class: 'item', onclick: () => { title.value = t.title; mark(); } },
        h('span', { class: 'grow' }, t.title), t.used && h('span', { class: 'soft small' }, 'уже стоит')))));
    mark();
  }).catch(e => list.replaceChildren(h('p', { class: 'small soft' }, e.message)));
  const mark = () => list.querySelectorAll('.item').forEach(b => b.setAttribute('aria-pressed', String(b.firstChild.textContent === title.value.trim())));
  title.addEventListener('input', mark);
  const save = at_once => act(async () => {
    if (at_once && !title.value.trim()) { title.focus(); throw new ApiError(400, 'Впишите тему'); }
    await post('/topics', { day: x.date, start: x.start, subject: x.subject, sub: x.sub, title: title.value, at_once, groups: x.groups });
    done(); await refresh();
    toast(!title.value.trim() ? 'Тема убрана' : at_once ? 'Тема на графе у группы' : 'Тема сохранена');
  });
  const open = x.topic && x.topic.start_at * 1000 <= Date.now();
  const file = h('input', { type: 'file', hidden: true, accept: '.pptx,.ppt,.pdf,.docx,.doc,.odt,.odp,.md,.txt', onchange: act(async () => {
    const f = new FormData(), chosen = file.files[0];
    file.value = '';
    if (!chosen) return;
    if (!/\.(pptx?|pdf|docx?|odt|odp|md|txt)$/i.test(chosen.name)) throw new ApiError(400, 'Подходят файлы pptx, ppt, pdf, docx, doc, odt, odp, md и txt');
    if (chosen.size > 20 * 1024 * 1024) throw new ApiError(400, 'Файл больше 20 МБ');
    for (const [k, v] of Object.entries({ file: chosen, day: x.date, start: x.start, subject: x.subject, sub: x.sub, title: title.value.trim() })) f.append(k, v);
    x.groups.forEach(g => f.append('groups', g));
    toast('Читаю файл');
    const { file: sent } = await api('POST', '/topics/file', f);
    done(); await refresh(); toast(`${open ? 'Лекция уже на графе у группы' : 'Лекция приложена, группа увидит её в начале пары'}${sent ? '' : '. Файл большой, поэтому придёт только текст'}`);
  }) });
  /** Остальные лекции курса: сначала показываем, что куда встанет. */
  const fill = act(async () => {
    const plan = await post('/topics/fill', { subject: x.subject });
    if (!plan.length) return toast('Расставлять нечего: свободных тем или будущих лекций нет');
    const d = sheet('Расставить темы по порядку', h('p', { class: 'soft' }, 'Закрепим темы курса за вашими будущими лекциями. Практики и лабораторные не меняются.'),
      h('div', { class: 'list scroll' }, plan.map(p => h('div', { class: 'item' }, h('span', { class: 'grow' }, p.title), h('span', { class: 'soft small' }, `${human(p.day)}, ${p.start}`)))),
      btn(`Поставить темы: ${plan.length}`, act(async () => { await post('/topics/fill', { subject: x.subject, save: true }); d.close(); done(); await refresh(); toast('Темы расставлены'); }), 'main'));
  });
  return h('form', { class: 'stack', onsubmit: save(false) }, h('label', {}, 'Тема занятия', title), list,
    h('p', { class: 'small soft' }, x.topic?.kind ? 'Тему видно в расписании.' : open ? 'Тема уже на графе у группы.' : `Появится на графе у группы ${human(x.date)} в ${x.start}.`,
      x.topic?.source === 'moodle' && ' Она встала сама, по порядку тем курса. Впишите другую, если тема не та.'),
    h('div', { class: 'row wrap' }, h('button', { class: 'btn main' }, 'Сохранить'), !open && btn('Показать сейчас', save(true))),
    h('p', { class: 'small soft' }, x.topic?.file ? 'К паре приложена лекция. Новый файл заменит её.' : 'Можно приложить свою презентацию или конспект: pptx, pdf, docx, md, txt.'),
    h('div', { class: 'row wrap' }, file, btn([icon('file'), x.topic?.file ? 'Заменить лекцию' : 'Приложить лекцию'], () => file.click()), filler));
}
const PAIRS = ['08:20', '10:00', '11:45', '14:00', '15:45', '17:20', '18:55']; // начало пар в ВятГУ
const canOpen = x => me.role === 'teacher' ? !x || x.mine : me.elder; // остальные только записываются, преподаватель открывает приём на своих парах
const defended = x => /^(лаб|практ)/i.test(x.kind); // на лекции защищать нечего, записи на них нет
async function lessonSheet(x, moodle) {
  const [d, g, live] = await Promise.all([directory(), studies() ? get('/graph') : { nodes: [] }, defended(x) && openReception(x.subject)]);
  const n = +x.room.split('-')[0], b = /^\d+-/.test(x.room) && d.buildings.find(v => v.n === n);
  const mine = g.nodes.filter(m => m.subject === x.subject), now = x.topic && mine.find(m => m.title === x.topic.title);
  mine.sort((a, b) => (b === now) - (a === now)); // тема этой пары первой
  const box = sheet(x.subject,
    h('p', {}, [x.kind, `${x.start}–${x.end}`, x.teacher].filter(Boolean).join(', ')),
    me.role === 'teacher' && x.groups.length > 0 && h('p', {}, x.groups.map(shortGroup).join(', ')),
    x.room && h('p', {}, h('strong', {}, `Аудитория ${x.room}`), b && h('span', { class: 'soft' }, `. Корпус ${b.n}, ${b.address}`)),
    split.note(x),
    x.own ? topicForm(x, moodle, () => box.close()) : x.topic && h('p', {}, h('span', { class: 'soft' }, 'Тема: '), x.topic.title),
    studies() && (mine.length ? [h('div', { class: 'list' }, mine.map(m => h('button', { type: 'button', class: 'item', onclick: () => { box.close(); go('material', { id: m.id }); } }, h('span', { class: 'grow' }, m.title), nodeTag(m)))),
      mine.some(m => !m.empty) && btn('Тест по предмету', act(async () => { box.close(); await startQuiz({ subject: x.subject }); }), 'main')]
      : h('p', { class: 'soft' }, 'По этому предмету пока нет материалов. Тему и лекцию добавляет преподаватель.')),
    x.own && defended(x) && btn('Поставить срок сдачи', () => { box.close(); go('deadlines', { subject: x.subject, title: x.topic?.title, groups: x.groups }); }, 'quiet'),
    x.teacher && (studies() || x.own) && pulse.block(x),
    now && btn('Показать на графе, с чем связана тема', () => { box.close(); scope = ''; go('graph', { id: now.id }); }),
    defended(x) && (live || canOpen(x)) && (live ? btn(live.joined ? 'Моя очередь на защиту' : `Записаться на защиту, в очереди ${live.waiting}`, () => { box.close(); go('reception', { code: live.code }); }, 'quiet')
      : btn(me.role === 'teacher' ? 'Начать приём' : 'Открыть очередь к преподавателю', act(async () => { box.close(); await startReception({ subject: x.subject, teacher: x.teacher, room: x.room, subgroup: x.sub, day: x.date, start: x.start }); }), 'quiet')));
}
function subjectSubs(sets) {
  const d = sheet('Подгруппы по предметам', h('p', { class: 'soft' }, 'На физкультуре и лабораторных деление бывает разным.'),
    Object.entries(sets).map(([subject, nums]) => h('label', {}, subject, h('select', { onchange: act(async e => {
      const v = e.target.value, subs = { ...me.subs };
      if (v === '') delete subs[subject]; else subs[subject] = +v;
      await api('PATCH', '/me', { subs }); me = await get('/me'); toast('Сохранено');
    }) }, [['', me.subgroup ? `Как обычно (${me.subgroup})` : 'Показывать все'], ...nums.map(n => [n, `Подгруппа ${n}`]), [0, 'Показывать все']].map(([v, t]) =>
      h('option', { value: v, selected: String(me.subs[subject] ?? '') === String(v) }, t))))));
  d.append(btn('Кто на какую лабораторную идёт', () => { d.close(); go('split'); }, 'quiet'));
  d.addEventListener('close', refresh);
}

// ---------- объявления ----------
const when = ts => new Date(ts * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' });
const size = n => n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} КБ` : `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} МБ`;
/** Свойства ссылки, которая сохраняет файл и в браузере, и внутри MAX. */
const saveAs = f => ({ href: max.safeUrl(f.url), download: f.name, onclick: e => { if (max.download(new URL(f.url, location.origin).href, f.name)) e.preventDefault(); } });
const attached = n => n.files.map(f => h('a', { class: 'file', ...saveAs(f) },
  icon('file'), h('span', {}, f.name), h('span', { class: 'soft small' }, size(f.size))));
const noticeRow = (n, note, button) => h('div', { class: 'item' }, h('div', { class: 'grow' }, h('p', { class: 'pre' }, n.text), attached(n), h('p', { class: 'soft small' }, note)), button);
const inbox = list => list.map(n => noticeRow(n, `${n.author}, ${when(n.created_at)}${n.to_name ? ', лично вам' : ''}`,
  !n.read && h('button', { type: 'button', class: 'icon yes', onclick: act(async () => { await post(`/notices/${n.id}/read`); await refresh(); }) }, 'Понятно')));
function writeToGroup() {
  if (me.groups.length < 2) return go('notices');
  const d = sheet('Какой группе написать?', h('div', { class: 'stack tight' }, me.groups.map(g => btn(shortGroup(g), () => { d.close(); return go('notices', { grp: g }); }, 'wide'))));
}
screens.notices = {
  async load({ grp = '' }) {
    const q = '?grp=' + encodeURIComponent(grp);
    return { people: me.role === 'teacher' ? await get('/notices/people' + q) : null, list: await get('/notices' + q), calls: await get('/alerts') };
  },
  view({ people, list, calls }, { grp = '' }) {
    const head = [backBtn(), h('h1', {}, 'Объявления'), h('p', { class: 'soft' }, grp || me.grp)];
    if (!people) return h('div', { class: 'stack' }, head, list.length ? h('div', { class: 'list' }, inbox(list)) : h('p', {}, 'Преподаватели пока ничего не писали.'), alerts.past(calls));
    const text = h('textarea', { maxlength: 500, minlength: 3, required: true, class: 'short' });
    const files = h('input', { type: 'file', multiple: true });
    const subs = [...new Set(people.map(p => p.subgroup).filter(Boolean))].sort();
    const to = h('select', {}, h('option', { value: '' }, 'Вся группа'), subs.map(n => h('option', { value: 'sub' + n }, `Подгруппа ${n}`)),
      people.length > 0 && h('optgroup', { label: 'Лично' }, people.map(p => h('option', { value: p.id }, p.name))));
    return h('div', { class: 'stack' }, head,
      h('form', { class: 'stack', onsubmit: act(async () => {
        const sub = /^sub(\d)$/.exec(to.value), f = new FormData();
        f.append('text', text.value); f.append('subgroup', sub ? sub[1] : 0); f.append('to', sub ? '' : to.value); f.append('grp', grp);
        for (const x of files.files) f.append('attached', x);
        if (files.files.length) toast('Загружаю файлы');
        await api('POST', '/notices', f);
        await refresh(); toast('Отправлено');
      }) }, h('label', {}, 'Кому', to), h('label', {}, 'Текст', text),
      h('label', {}, 'Файлы', files, h('small', {}, `До 5 файлов, каждый до ${me.demo ? 2 : 20} МБ. Скачать их смогут только получатели.`)),
      h('p', { class: 'small soft' }, 'Студенты увидят объявление на экране «Сегодня». Уведомление на телефон не приходит. В чат группы его можно отправить кнопкой «В чат MAX», она появится у отправленного.'), h('button', { class: 'btn main' }, 'Отправить')),
      list.length > 0 && [h('h2', {}, 'Отправленные'), h('div', { class: 'list' }, list.map(n => noticeRow(n,
        `${n.to_name || (n.subgroup ? `подгруппа ${n.subgroup}` : 'вся группа')}, ${n.created_at * 1000 > Date.now() ? `придёт группе ${when(n.created_at)}` : `${when(n.created_at)}, прочитали: ${n.seen}`}`,
        h('div', { class: 'acts' }, !n.to_name && toChat(`${n.text}\n${n.author}`), h('button', { type: 'button', class: 'icon', onclick: () => ask('Удалить объявление?', n.files.length ? 'Студенты перестанут видеть его и файлы.' : 'Студенты перестанут его видеть.', 'Удалить', async () => { await api('DELETE', '/notices/' + n.id); await refresh(); }) }, 'Удалить')))))], alerts.past(calls));
  },
};

// ---------- граф ----------
const nodeTag = n => n.empty ? h('span', { class: 'tag l-none' }, 'нет конспекта') : tag(n.level);
let picked = null, pickedFor, known = null, asList = false, scope = '', findTopic = '';
let withConcepts = store.get('concepts') === '1', webDown = false, seeking = false, webView = null;
screens.graph = {
  tab: 'graph', poll: 5000, // тема, которую поставили на паре, появляется сама
  load: () => get('/graph'),
  view(g, args) {
    const fresh = known && g.nodes.filter(n => n.kind === 'lecture' && !known.has(n.id));
    known = new Set(g.nodes.map(n => n.id));
    if (fresh?.length) toast(fresh.length > 1 ? `Добавлено тем: ${fresh.length}` : `Новая тема: ${fresh[0].title}`);
    const fromMoodle = g.moodle && g.moodle.state !== 'ok' && (g.moodle.state === 'loading' ? 'Загружаем темы ваших курсов из Moodle…' : g.moodle.state === 'old' ? g.moodle.text : `Темы из Moodle не загрузились. ${g.moodle.text}`);
    const pickedNew = pickedFor !== args;
    if (pickedNew) { pickedFor = args; picked = args.id ?? null; }
    if (!g.nodes.length) return h('div', { class: 'catalog' }, h('h1', {}, 'Граф'), h('div', { class: 'empty' }, icon('graph'),
      h('p', { class: 'big' }, 'Здесь появится карта ваших предметов'), fromMoodle && h('p', { class: 'lab' }, fromMoodle), h('p', { class: 'soft' }, 'Загрузите презентации и конспекты. Приложение само свяжет близкие темы и составит по ним тест.'),
      btn('Добавить материалы', () => go('add'), 'main')));
    // конспект по предмету семестра показываем вместе с лекциями этого семестра
    const termOf = new Map(g.nodes.filter(n => n.term).map(n => [n.subject, n.term]));
    for (const n of g.nodes) n.term ||= termOf.get(n.subject) || '';
    const many = g.nodes.length > 70, cap = t => t[0].toUpperCase() + t.slice(1);
    const terms = [...new Map([...g.nodes].sort((a, b) => !a.term - !b.term || b.ord - a.ord).map(n => [n.term, n.ord])).keys()].filter(Boolean), rest = terms.length > 0 && g.nodes.some(n => !n.term);
    // открываем текущий семестр: последний, который уже начался и в котором есть лекции
    const started = terms.filter(t => g.nodes.some(n => n.term === t && n.ord * 1000 <= Date.now()));
    const target = pickedNew && g.nodes.find(n => n.id === picked);
    if (target) asList = false;
    if (target && many) scope = 's:' + target.subject;
    const subjects = [...new Set(g.nodes.map(n => n.subject))].sort((a, b) => a.localeCompare(b, 'ru'));
    if (scope !== 'all' && !(scope === 't:' ? rest : (scope[0] === 's' ? subjects : terms).includes(scope.slice(2)))) scope = '';
    const at = scope || (many && started.length ? 't:' + started[0] : 'all'), kind = at === 'all' ? '' : at[0], value = at.slice(2);
    const onlySubject = kind === 's' ? value : '';
    const nodes = g.nodes.filter(n => !kind || (kind === 's' ? n.subject : n.term) === value), ids = new Set(nodes.map(n => n.id));
    const mode = kind === 's' ? (nodes.length > 6 ? 'course' : 'free') : nodes.length <= 70 && !(kind && many) ? 'free' : kind && subjects.filter(s => nodes.some(n => n.subject === s)).length <= 16 ? 'bubbles' : 'rows';
    const shown = { nodes, links: g.links.filter(l => ids.has(l.a) && ids.has(l.b)), concepts: withConcepts ? g.concepts : [], bridges: g.bridges };
    const web = cfg.graph !== 'map' && !webDown; // вид выбирает GRAPH_VIEW на сервере
    const canvas = web ? h('div', { class: 'web', role: 'img', 'aria-label': 'Граф: предметы и лекции лучами от центра. Список открывается кнопкой вверху' }) : h('canvas', { role: 'img', 'aria-label': `Граф: ${plural(nodes.length, 'материал', 'материала', 'материалов')}, ${plural(shown.links.length, 'связь', 'связи', 'связей')}. Список открывается кнопкой вверху` });
    const panel = h('div', { class: 'sheet panel' });
    const tools = web && webTools();
    const view = web ? drawWeb(canvas, shown, { key: me.person + at + nodes.length, subject: onlySubject, selected: picked, filter: findTopic, layout: 'rays',
      terms: at === 'all' && many && terms.length ? [...terms.map(t => [t, cap(t)]), ...(rest ? [['', 'Остальные предметы']] : [])] : [],
      inset: () => wide.matches ? { top: 176, bottom: 20, right: 380 } : { top: seeking ? 172 : 118, bottom: panel.offsetHeight || 150, right: 0 },
      onSelect: n => { picked = n?.id ?? null; details(n); if (n && !n.folder) view.select(n.id); }, onState: s => tools.show(s), onFold: names => toast(names.length > 1 ? `Свернули прежние ветки: ${names.length}, чтобы граф читался` : `Свернули «${names[0]}», чтобы граф читался`), onError: () => { webDown = true; toast('Новый вид графа не загрузился, показываем прежний'); refresh(); } }) : drawGraph(canvas, shown, { selected: picked, hue,
      inset: () => wide.matches ? { top: 70, bottom: 20, right: 380 } : { top: 60, bottom: panel.offsetHeight || 150, right: 50 },
      mode, onSubject: s => { scope = 's:' + s; picked = null; refresh(); },
      onSelect: n => { picked = n?.id ?? null; details(n); if (n) view.select(n.id); } });
    /** Панель над графом: раскладки, вид, действия с выбранным узлом, фильтр. */
    function webTools() {
      const tool = (name, label, onclick, props = {}) => h('button', { type: 'button', 'aria-label': label, title: label, onclick, ...props }, icon(name));
      const kinds = [['rays', 'Лучами от центра'], ['tree', 'Деревом'], ['grid', 'Сеткой']].map(([name, label]) => [name, tool(name, label, () => webView.layout(name))]);
      const act1 = { expand: tool('expand', 'Развернуть соседей', () => webView.expand()), collapse: tool('collapse', 'Свернуть', () => webView.collapse()), hide: tool('hide', 'Скрыть узел', () => webView.hide()), pin: tool('pin', 'Закрепить на месте', () => webView.pin()) };
      const again = h('button', { type: 'button', class: 'link', hidden: true, onclick: () => webView.unhide() });
      const all = h('button', { type: 'button', class: 'link', hidden: true, onclick: () => webView.collapseAll() }, 'Свернуть всё');
      const none = h('span', { class: 'soft small', role: 'status' });
      const find = h('input', { type: 'search', placeholder: 'Фильтр по лекциям', 'aria-label': 'Фильтр по лекциям', value: findTopic, oninput: e => { findTopic = e.target.value; const n = webView.filter(findTopic); none.textContent = findTopic.trim() && !n ? 'Ничего не нашлось' : ''; } });
      const line = h('div', { class: 'seek', hidden: !seeking && !wide.matches }, find, none);
      const seek = tool('find', 'Фильтр', () => { seeking = !seeking; line.hidden = !seeking; seek.setAttribute('aria-pressed', String(seeking)); if (seeking) find.focus(); else if (findTopic) { findTopic = find.value = none.textContent = ''; webView.filter(''); } }, { 'aria-pressed': String(seeking) });
      const fit = tool('fit', 'Вписать в экран', () => webView.reset());
      // на телефоне только нужное каждый раз, остальное с подписями в «Ещё»
      const more = () => {
        const item = (name, label, run, off = false, on = false) => h('button', { type: 'button', class: 'item row', disabled: off, 'aria-pressed': String(on), onclick: () => { d.close(); run(); } }, icon(name), h('span', { class: 'grow' }, label), on && icon('check'));
        const d = sheet('Граф', h('div', { class: 'list' }, kinds.map(([name, b]) => item(name, b.title, () => webView.layout(name), false, name === last.layout)),
          item('center', 'Выбранное в центр', () => webView.center()), item('expand', 'Развернуть соседей', () => webView.expand(), !last.can),
          item('hide', 'Скрыть узел', () => webView.hide(), !last.picked), item('pin', last.pinned ? 'Открепить' : 'Закрепить на месте', () => webView.pin(), !last.picked)));
      };
      let last = {};
      const el = h('div', { class: 'webtools' }, h('div', { class: 'groups' }, wide.matches
        ? [h('div', {}, kinds.map(k => k[1])), h('div', {}, fit, tool('center', 'В центр', () => webView.center())), h('div', {}, Object.values(act1))]
        : h('div', {}, fit, act1.collapse, seek, tool('more', 'Ещё', more)), all), line, again);
      return { el, show(s) {
        last = s;
        for (const [name, b] of kinds) b.setAttribute('aria-pressed', String(name === s.layout));
        act1.expand.disabled = !s.can; act1.collapse.disabled = !s.shut; act1.hide.disabled = act1.pin.disabled = !s.picked;
        act1.pin.setAttribute('aria-pressed', String(s.pinned));
        all.hidden = !s.many; again.hidden = !s.hidden; again.textContent = `Вернуть скрытое, ${s.hidden}`;
      } };
    }
    if (web) webView = view;
    const row = (n, open) => h('button', { type: 'button', class: 'item', onclick: () => open(n.id) }, h('span', { class: 'grow' }, n.title), nodeTag(n));
    const fold = (s, own, open) => h('details', { class: 'fold', css: tint(s) }, h('summary', {}, h('i', { class: 'swatch' }), h('span', { class: 'grow' }, s), h('span', { class: 'soft' }, String(own.length))), h('div', { class: 'list' }, own.map(n => row(n, open))));
    const bySubject = (list, view) => [...new Set(list.map(n => n.subject))].map(s => view(s, list.filter(n => n.subject === s)));
    // список тем: до 70 сразу все, больше свёрнуты по предметам и семестрам; поиск ищет по всем семестрам
    function catalog(open) {
      const out = h('div'), draw = () => {
        const words = findTopic.toLowerCase().split(/\s+/).filter(Boolean);
        const found = words.length && g.nodes.filter(n => words.every(w => (n.title + ' ' + n.subject).toLowerCase().includes(w)));
        out.replaceChildren(...(found ? [found.length ? h('div', { class: 'list' }, found.slice(0, 60).map(n => h('button', { type: 'button', class: 'item', onclick: () => open(n.id) }, h('span', { class: 'grow' }, n.title, h('span', { class: 'soft small block' }, n.subject)), nodeTag(n)))) : h('p', { class: 'soft gap' }, 'Такой темы нет')]
          : nodes.length > 70 && !kind ? [...terms, ...(nodes.some(n => !n.term) ? [''] : [])].map(t => h('section', {}, h('h2', {}, t ? cap(t) : terms.length ? 'Остальные предметы' : 'Все предметы'), bySubject(nodes.filter(n => n.term === t), (s, own) => fold(s, own, open))))
            : many && !onlySubject ? bySubject(nodes, (s, own) => fold(s, own, open))
              : bySubject(nodes, (s, own) => h('section', {}, h('h2', { class: 'sub', css: tint(s) }, s), h('div', { class: 'list' }, own.map(n => row(n, open)))))));
      };
      draw();
      return [many && h('input', { type: 'search', placeholder: 'Найти лекцию', 'aria-label': 'Найти лекцию', value: findTopic, oninput: e => { findTopic = e.target.value; draw(); } }), out];
    }
    const title = id => g.nodes.find(n => n.id === id)?.title;
    function details(n) {
      const close = round('close', 'Снять выделение', () => { picked = null; view.select(null); details(null); });
      if (!n || n.folder) {
        const about = n?.subject || onlySubject, brief = n?.folder && !wide.matches, // на телефоне граф важнее подробностей
           own = n?.folder && n.folder !== 'root' ? n.own : nodes;
        const intro = !n && store.get('graphHint') !== '1' && h('div', { class: 'hint' }, h('b', {}, 'Зачем нужен граф'),
          h('p', { class: 'small' }, 'Кольцо у предмета показывает, сколько тем вы уже знаете. Нажмите на предмет, потом на тему: откроются конспект, тест и связанные темы других предметов.'),
          h('button', { type: 'button', class: 'link', onclick: e => { store.set('graphHint', '1'); e.target.parentElement.remove(); } }, 'Понятно'));
        const gaps = own.filter(x => x.level === 'gap'), near = about && !(brief && n.folder === 'group') ? g.bridges.filter(b => b.a === about || b.b === about).slice(0, brief ? 2 : 3) : [];
        return panel.replaceChildren(...(n?.folder && n.folder !== 'root' ? [h('div', { class: 'row between' }, h('strong', { class: 'big' }, n.title), close), h('p', { class: 'soft small' }, n.folder === 'group' ? `${n.subject}, ` : '', plural(own.length, 'тема', 'темы', 'тем'))] : []),
          intro || '', h('div', { class: 'legend small' }, ['gap', 'ok', 'strong', ''].filter(l => own.some(n => !n.empty && n.level === l)).map(l => h('span', {}, h('i', { class: 'dot l-' + (l || (web ? 'dark' : 'none')) }), LEVEL[l])),
          own.some(n => n.empty) && h('span', {}, h('i', { class: web ? 'dot pale' : 'dot hollow' }), 'нет конспекта'), own.some(n => n.live) && h('span', {}, h('i', { class: 'dot live' }), 'идёт сейчас'), web && !onlySubject && !n?.subject && g.bridges.length > 0 && h('span', {}, h('i', { class: 'dash' }), 'связь предметов')),
        fromMoodle ? h('p', { class: 'small' }, fromMoodle) : '',
        !about && g.lectures?.length ? h('p', { class: 'small' }, h('b', {}, 'Конспекты по лекциям Moodle: '), g.lectures.map((x, i) => [i > 0 && ', ', h('button', { type: 'button', class: 'link inline', onclick: () => { scope = 's:' + x.subject; picked = null; refresh(); } }, `${x.subject}, ${x.n}`)])) : '',
        gaps.length ? h('p', {}, h('b', {}, 'Начните с пробелов: '), gaps.slice(0, 4).map((x, i) => [i > 0 && ', ', h('button', { type: 'button', class: 'link inline', onclick: () => choose(x.id) }, x.title)]), gaps.length > 4 && ` и ещё ${gaps.length - 4}`) : '',
        near.length ? h('p', { class: 'small' }, h('b', {}, 'Связан с предметами: '), near.map((b, i) => { const s = b.a === about ? b.b : b.a; return [i > 0 && ', ', h('button', { type: 'button', class: 'link inline', title: b.why.join(', '), onclick: () => { scope = 's:' + s; refresh(); } }, s), !brief && b.why.length > 0 && ` (${b.why.join(', ')})`]; })) : '',
        own.every(n => n.empty) ? btn('Добавить конспект для теста', () => go('add', about ? { subject: about } : {}), 'wide')
          : btn(about ? 'Тест по предмету' : 'Пройти тест', act(() => startQuiz(about ? { subject: about } : {})), 'main wide'),
        ...(!about ? [btn('Скачать весь граф', act(() => exportGraph()), 'quiet')] : []),
        ...(wide.matches ? catalog(choose) : []).filter(Boolean)); // на широком экране список тем виден рядом с картой
      }
      if (n.concept) {
        const c = g.concepts.find(x => 'c:' + x.name === n.id);
        return panel.replaceChildren(h('div', { class: 'row between' }, h('strong', { class: 'big' }, `«${c.name}»`), close), h('p', { class: 'soft small' }, 'Встречается в материалах'),
          h('div', { class: 'list' }, c.materials.map(id => h('button', { type: 'button', class: 'item', onclick: () => choose(id) }, title(id)))));
      }
      const subject = id => g.nodes.find(x => x.id === id)?.subject;
      const far = l => subject(l.a) !== subject(l.b); // связь с другим предметом важнее соседней лекции
      const near = g.links.filter(l => l.a === n.id || l.b === n.id).sort((a, b) => far(b) - far(a));
      panel.replaceChildren(h('div', { class: 'row between' }, h('strong', { class: 'big' }, n.title), close), h('p', { class: 'row small' }, h('span', { class: 'soft' }, n.subject), nodeTag(n)),
        h('div', { class: 'row wrap' }, btn('Открыть', () => go('material', { id: n.id }), 'main'), !n.empty && btn('Тест', act(() => startQuiz({ material_id: n.id })))),
        n.level === 'gap' ? askTeacher(n.subject) : '', // replaceChildren напечатал бы false
        near.length ? h('div', { class: 'list' }, near.map(l => linkRow(l, n.id, id => { const x = g.nodes.find(x => x.id === id); return !x ? '' : x.subject === n.subject ? x.title : `${x.title} (${x.subject})`; }, choose))) : h('p', { class: 'soft' }, 'Связей пока нет. Они появятся, когда добавите близкие темы.'));
    }
    function choose(id) {
      const far = !ids.has(id) && g.nodes.find(x => x.id === id);
      if (far) { scope = 's:' + far.subject; picked = id; return refresh(); }
      picked = id;
      details(nodes.find(x => x.id === id) || g.nodes.find(x => x.id === id)); view.select(id); panel.scrollTop = 0;
    }
    details(nodes.find(n => n.id === picked) || (withConcepts && g.concepts.some(c => 'c:' + c.name === picked) ? { id: picked, concept: true } : null));
    const bar = h('header', { class: 'maptop' }, h('h1', {}, 'Граф'),
      h('select', { 'aria-label': 'Что показать', onchange: e => { scope = e.target.value; picked = null; findTopic = ''; refresh(); } },
        [['all', terms.length ? 'Вся учёба' : 'Все предметы'], ...terms.map(t => ['t:' + t, cap(t)]), ...(rest ? [['t:', 'Остальные предметы']] : []), ...subjects.map(s => ['s:' + s, s])].map(([v, t]) => h('option', { value: v, selected: v === at }, t))),
      h('span', { class: 'grow' }), !wide.matches && round(asList ? 'graph' : 'list', asList ? 'Показать картой' : 'Показать списком', () => { asList = !asList; refresh(); }), round('plus', 'Добавить', () => go('add'), 'main'));
    if (kind === 's' && many) bar.firstChild.replaceWith(h('button', { type: 'button', class: 'round', 'aria-label': 'К предметам семестра', onclick: () => { scope = 't:' + nodes.at(-1).term; picked = null; refresh(); } }, icon('back')));
    if (asList && !wide.matches) return h('div', { class: 'map' }, h('div', { class: 'catalog' }, catalog(id => go('material', { id }))), bar);
    if (web) return h('div', { class: 'map lines' }, canvas, bar, tools.el, panel);
    return h('div', { class: 'map' }, canvas, bar, h('div', { class: 'tools' },
      h('button', { type: 'button', class: 'pc', 'aria-label': 'Крупнее', onclick: () => view.zoom(1.3) }, icon('plus')),
      h('button', { type: 'button', class: 'pc', 'aria-label': 'Мельче', onclick: () => view.zoom(1 / 1.3) }, icon('minus')),
      h('button', { type: 'button', 'aria-label': 'Показать весь граф', onclick: view.reset }, icon('fit')),
      mode === 'free' && h('button', { type: 'button', 'aria-label': 'Общие понятия', title: 'Общие понятия', 'aria-pressed': String(withConcepts), onclick: () => { withConcepts = !withConcepts; store.set('concepts', withConcepts ? '1' : '0'); refresh(); } }, icon('words'))),
    panel);
  },
};
/** Связь с другой темой. fix показывает кнопку, которой убирают ошибочную связь. */
function linkRow(l, from, title, onOpen, fix = false) {
  const to = l.a === from ? l.b : l.a;
  if (!title(to)) return null; // тему успели удалить
  return h('div', { class: 'item' }, h('div', { class: 'grow' },
    h('button', { type: 'button', class: 'link', onclick: () => onOpen(to) }, title(to)),
    h('div', { class: 'soft small' }, [{ manual: 'ссылка из конспекта', course: 'соседняя лекция' }[l.kind], l.why.length > 0 && `общее: ${l.why.join(', ')}`].filter(Boolean).join(', '))),
  fix && l.kind === 'auto' && h('button', { type: 'button', class: 'icon', 'aria-label': `Темы не связаны: ${title(to)}`, onclick: act(async () => { await post('/links', { a: l.a, b: l.b, mark: -1 }); toast('Больше не показываем эту связь'); await refresh(); }) }, 'Не связаны'));
}

// ---------- материалы ----------
async function subjectInput(value = '') {
  let names = [];
  try { names = (await get('/schedule')).lessons.map(x => x.subject); } catch { /* сайт ВятГУ недоступен: предмет можно вписать */ }
  try { names.push(...(await get('/graph')).nodes.map(n => n.subject)); } catch { /* список подсказок необязателен */ }
  const input = h('input', { list: 'subjects', required: true, maxlength: 120, value, placeholder: 'Например, Математика' });
  return { input, field: h('label', {}, 'Предмет', input, h('datalist', { id: 'subjects' }, [...new Set(names)].sort().map(n => h('option', { value: n })))) };
}
screens.add = {
  load: () => null,
  view(_, args) {
    const box = h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Новый материал'));
    subjectInput(args.subject).then(({ input, field }) => {
      const files = h('input', { type: 'file', multiple: true, required: true, accept: '.md,.txt,.pptx,.ppt,.pdf,.docx,.doc,.odt,.odp' });
      const title = h('input', { maxlength: 120, required: true }), body = h('textarea', { minlength: 40, required: true, placeholder: 'Матрица — это прямоугольная таблица чисел…' });
      const unsaved = draft('add', [title, body]);
      const check = () => { if (!input.value.trim()) { input.focus(); throw new ApiError(400, 'Укажите предмет'); } return input.value.trim(); };
      box.append(field,
        h('form', { class: 'stack', onsubmit: act(async () => {
          const f = new FormData(); f.append('subject', check());
          for (const x of files.files) f.append('files', x);
          toast('Загружаю и ищу связи');
          const r = await api('POST', '/materials/upload', f);
          if (r.errors.length) sheet('Не всё загрузилось', r.errors.map(e => h('p', {}, h('strong', {}, e.name), ': ' + e.error)));
          if (r.added.length) { scope = ''; await go('graph', { id: r.added[0] }, true); }
        }) }, h('h2', {}, 'Файлы'), h('p', { class: 'soft small' }, 'Презентации, документы и заметки Obsidian: pptx, pdf, docx, md, txt. Можно сразу несколько.'), files, h('button', { class: 'btn main' }, 'Загрузить')),
        h('form', { class: 'stack', onsubmit: act(async () => {
          const r = await post('/materials', { subject: check(), title: title.value, body: body.value });
          unsaved.clear(); scope = ''; await go('graph', { id: r.id }, true);
        }) }, h('h2', {}, 'Свой конспект'), unsaved.note, h('label', {}, 'Тема', title), h('label', {}, 'Текст', body, h('small', {}, 'Определения вида «Термин — это…» превращаются в вопросы теста. [[Тема]] создаёт ссылку.')), h('button', { class: 'btn' }, 'Сохранить')),
        h('p', { class: 'small soft' }, 'Материалы видите только вы, пока сами не поделитесь ссылкой. Чужие лекции добавляйте с согласия автора.', cfg.llm && me.ai === 'yes' && ` Написанный здесь текст уйдёт в ${cfg.llm}, чтобы составить вопросы. Файлы сами не отправляются.`));
    });
    return box;
  },
};
/** Простая разметка: заголовки, списки, жирный, код и [[ссылки]]. Всё собирается узлами, без innerHTML. */
function render(text, onWiki) {
  const inline = s => s.split(/(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\])/).map(x => {
    if (/^\*\*.+\*\*$/.test(x)) return h('strong', {}, x.slice(2, -2));
    if (/^`.+`$/.test(x)) return h('code', {}, x.slice(1, -1));
    const m = /^\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]$/.exec(x);
    return m ? h('button', { type: 'button', class: 'link', onclick: () => onWiki(m[1].trim()) }, m[2] || m[1]) : x;
  });
  return text.split(/\n{2,}|\n(?=#)|(?<=^#.*)\n/m).filter(b => b.trim()).map(b => {
    const head = /^#{1,6}\s+(.*)$/s.exec(b.trim());
    if (head) return h('h3', {}, inline(head[1]));
    const rows = b.trim().split('\n');
    if (rows.every(r => /^\s*([-*+•]|\d+[.)])\s/.test(r))) return h('ul', {}, rows.map(r => h('li', {}, inline(r.replace(/^\s*([-*+•]|\d+[.)])\s+/, '')))));
    return h('p', { class: 'pre' }, inline(b.trim()));
  });
}
/** Архив тем в формате Obsidian. MAX качает файл сам, поэтому сначала берём у сервера подписанную ссылку. */
async function exportGraph(query = '') {
  const f = await get('/export-link' + query);
  if (!max.download(new URL(f.url, location.origin).href, f.name)) { const a = h('a', { href: f.url, download: f.name }); document.body.append(a); a.click(); a.remove(); }
  toast(`Скачиваем: ${plural(f.count, 'тема', 'темы', 'тем')}`);
}
function exportTopic(m) {
  let depth = 1;
  const pick = h('div'), paint = () => pick.replaceChildren(seg('Сколько шагов по связям', [[1, '1 шаг'], [2, '2 шага'], [3, '3 шага']], depth, v => { depth = v; paint(); }));
  paint();
  const d = sheet('Скачать', h('a', { class: 'btn', ...saveAs(m.file) }, 'Только этот конспект, .md'),
    h('h2', {}, 'Вместе со связанными темами'), h('p', { class: 'soft small' }, 'Один шаг: темы, связанные напрямую. Архив открывается в Obsidian, связи сохраняются.'), pick,
    btn('Скачать архив', act(async () => { await exportGraph(`?material=${m.id}&depth=${depth}`); d.close(); }), 'main'));
}
let fixing = 0; // тема, у которой сейчас убирают лишние связи
let allLinks = 0; // тема, у которой раскрыли все связи, иначе они отодвигают конспект за край экрана
/** Название темы уже стоит над конспектом, второй раз подряд оно лишнее. */
/** Название темы над конспектом уже есть, такой же первый заголовок не повторяем. Точку в «XIII в.» не сравниваем. */
const untitled = m => {
  const [first, ...rest] = m.body.split('\n'), plain = t => t.replace(/^#+\s+/, '').trim().replace(/\.$/, '').toLowerCase();
  return /^#+\s/.test(first) && plain(first) === plain(m.title) ? rest.join('\n').trim() || m.body : m.body;
};
const AUTO = {
  lecture: 'Сделала нейросеть по лекции из Moodle. Полный текст лекции вернёт кнопка «Вернуть прежний текст».',
  demo: 'Сделала нейросеть по лекции из Moodle.',
  title: 'Черновик нейросети только по названию темы: файла лекции в Moodle не нашлось. Сверьте с учебником или своей лекцией.',
  edited: 'Начала нейросеть по названию темы, без лекции, потом текст правили. Сверьте с учебником.',
};
screens.material = {
  tab: 'graph',
  load: async ({ id }) => ({ m: await get('/materials/' + id), g: await get('/graph') }),
  view({ m, g }) {
    const node = g.nodes.find(n => n.id === m.id), near = g.links.filter(l => l.a === m.id || l.b === m.id);
    const title = id => g.nodes.find(n => n.id === id)?.title;
    const wiki = name => { const n = g.nodes.find(x => x.title.toLowerCase() === name.split('/').pop().toLowerCase()); n ? go('material', { id: n.id }) : toast('Такого материала пока нет'); };
    return [backBtn(), h('span', { class: 'sub', css: { ...tint(m.subject), margin: '12px 0 0' } }, m.subject), h('h1', {}, m.title), h('p', { class: 'row small' }, node ? nodeTag(node) : null, !m.mine && h('span', { class: 'soft' }, 'вам поделились')),
      h('div', { class: 'row wrap gap' }, m.body && btn('Тест по теме', act(() => startQuiz({ material_id: m.id })), 'main'), btn('На графе', () => { scope = ''; go('graph', { id: m.id }); }),
        m.body && btn('Поделиться', act(() => shareLink(`Материал «${m.title}», ${m.subject}`, m.link))),
        m.file && btn('Скачать', () => exportTopic(m))),
      near.length > 0 && [h('h2', {}, 'Связанные темы'), h('div', { class: 'list' }, (fixing === m.id || allLinks === m.id ? near : near.slice(0, 3)).map(l => linkRow(l, m.id, title, id => go('material', { id }), fixing === m.id))),
        near.length > 3 && ![fixing, allLinks].includes(m.id) && btn(`Все связанные темы: ${near.length}`, () => { allLinks = m.id; refresh(); }, 'quiet'),
        near.some(l => l.kind === 'auto') && btn(fixing === m.id ? 'Готово' : 'Есть лишняя связь?', () => { fixing = fixing === m.id ? 0 : m.id; refresh(); }, 'quiet')],
      h('h2', {}, 'Конспект'), AUTO[m.auto] && h('p', { class: 'small ' + (['lecture', 'demo'].includes(m.auto) ? 'soft' : 'late') }, AUTO[m.auto]), m.body ? h('article', { class: 'answer' }, render(untitled(m), wiki)) : h('p', {}, 'Пока пусто. Запишите главное или загрузите презентацию: по тексту найдутся связи и соберётся тест.'),
      ai.forMaterial(m),
      h('div', { class: 'row wrap gap' }, m.mine && [btn(m.body ? 'Изменить' : 'Написать', () => go('edit', { id: m.id }), m.body ? '' : 'main'), fileButton(m),
        m.versions > 0 && btn('Вернуть прежний текст', () => ask('Вернуть прежний текст?', 'Он заменит нынешний. Вернуть нынешний после этого не получится.', 'Вернуть', async () => { await post(`/ai/materials/${m.id}/restore`); await refresh(); toast('Прежний текст вернулся'); }), 'quiet')],
        btn(m.mine ? 'Удалить' : 'Убрать из графа', () => ask('Удалить материал?', m.mine ? 'У тех, кто его уже взял, он останется. По старой ссылке его больше не открыть.' : 'У автора он останется.', 'Удалить', async () => { await api('DELETE', '/materials/' + m.id); go('graph', {}, true); }), 'quiet danger'))];
  },
};
/** Дописывает текст файла в конец конспекта. */
function fileButton(m) {
  const files = h('input', { type: 'file', multiple: true, hidden: true, accept: '.md,.txt,.pptx,.ppt,.pdf,.docx,.doc,.odt,.odp', onchange: act(async () => {
    const f = new FormData(); f.append('subject', m.subject); f.append('material_id', m.id);
    for (const x of files.files) f.append('files', x);
    toast('Загружаю и ищу связи');
    const r = await api('POST', '/materials/upload', f);
    await refresh();
    if (r.errors.length) sheet('Не всё загрузилось', r.errors.map(e => h('p', {}, h('strong', {}, e.name), ': ' + e.error)));
    else toast('Добавлено');
  }) });
  return [files, btn('Добавить файл', () => files.click())];
}
screens.edit = {
  load: ({ id }) => get('/materials/' + id),
  view(m) {
    const subject = h('input', { value: m.subject, required: true, maxlength: 120 }), title = h('input', { value: m.title, required: true, maxlength: 120 });
    const body = h('textarea', { value: m.body, required: true, minlength: 40, class: 'tall' });
    const unsaved = draft('edit' + m.id, [subject, title, body], JSON.stringify([m.subject, m.title, m.body]));
    return h('form', { class: 'stack', onsubmit: act(async () => { await api('PATCH', '/materials/' + m.id, { subject: subject.value, title: title.value, body: body.value }); unsaved.clear(); toast(m.body && body.value !== m.body ? 'Сохранено, прежний текст можно вернуть' : 'Сохранено'); back(); }) },
      backBtn(), h('h1', {}, 'Изменить'), unsaved.note, h('label', {}, 'Предмет', subject), h('label', {}, 'Тема', title), h('label', {}, 'Текст', body), h('button', { class: 'btn main' }, 'Сохранить'));
  },
};
screens.shared = {
  load: ({ code }) => get('/shared/' + code),
  view(m, { code }) {
    return h('div', { class: 'stack' }, h('h1', {}, m.title), h('p', { class: 'soft' }, `${m.subject}. Поделился: ${m.owner}`), h('article', { class: 'answer' }, render(m.body, () => {}), h('p', { class: 'soft' }, '…')),
      studies() && btn('Добавить в мой граф', act(async () => { const r = await post('/shared/' + code); scope = ''; await go('graph', { id: r.id }, true); }), 'main'), btn('На главную', () => go('today', {}, true), 'quiet'));
  },
};

// ---------- тест ----------
let quiz;
/** Начатый тест переживает обновление страницы. Хранится до закрытия вкладки и только для того, кто его начал. */
const keepQuiz = () => tab.set('quiz', JSON.stringify({ who: me.id, quiz }));
function lostQuiz() {
  try {
    const old = JSON.parse(tab.get('quiz'));
    if (old?.who !== me.id) return;
    quiz = old.quiz;
    if (quiz.results[quiz.n]) quiz.n++; // на этот вопрос уже ответили
  } catch { /* испорченная запись: начнут заново */ }
}
async function startQuiz(what) {
  quiz = { ...await post('/quiz', what), who: me.id, n: 0, results: [], what };
  keepQuiz();
  return go('quiz');
}
screens.quiz = {
  view() {
    if (quiz?.who !== me.id) { quiz = null; lostQuiz(); }
    if (!quiz) return h('div', { class: 'stack' }, h('h1', {}, 'Тест не начат'), btn('К графу', () => go('graph', {}, true), 'main'));
    if (quiz.n >= quiz.items.length) return quizResult();
    const q = quiz.items[quiz.n], after = h('div', { class: 'stack', role: 'status' }), shownAt = Date.now();
    let sent = false;
    const options = q.options.map((text, i) => h('button', { type: 'button', class: 'option', onclick: act(async () => {
      if (sent || Date.now() - shownAt < 250) return; // второе касание «Дальше» не должно ответить за человека
      sent = true;
      options[i].classList.add('picked');
      const r = await post(`/quiz/${quiz.id}/answer`, { n: quiz.n, choice: i }).catch(e => { sent = false; options[i].classList.remove('picked'); throw e; });
      options.forEach((o, k) => { o.setAttribute('aria-disabled', 'true'); if (k === r.right) o.classList.add('right'); else if (k === i) o.classList.add('wrong'); });
      quiz.worth = r.worth; // цена следующих вопросов могла измениться
      max.buzz(r.ok ? 'success' : 'error');
      quiz.results[quiz.n] = { ok: r.ok, id: q.material_id, title: q.title, subject: q.subject, level: r.level, points: r.points };
      keepQuiz();
      after.append(h('strong', {}, r.ok ? r.points ? `Верно, +${rating.points(r.points)}` : 'Верно' : 'Неверно'), h('p', {}, r.quote),
        btn(quiz.n + 1 < quiz.items.length ? 'Дальше' : 'Итог', () => { quiz.n++; keepQuiz(); show(); }, 'main'));
      after.scrollIntoView({ block: 'nearest' });
    }) }, text));
    return h('div', { class: 'stack' }, h('div', { class: 'row between' }, backBtn('Выйти'), h('span', { class: 'soft' }, `${quiz.n + 1} из ${quiz.items.length}`)),
      h('div', { class: 'steps', 'aria-hidden': 'true' }, quiz.items.map((_, i) => h('i', { class: i === quiz.n ? 'cur' : quiz.results[i] ? (quiz.results[i].ok ? 'ok' : 'bad') : '' }))),
      h('div', { class: 'row between' }, h('span', { class: 'soft small' }, q.title), quiz.worth && rating.price(quiz.worth[quiz.n])), h('p', { class: 'question' }, q.q), h('div', { class: 'options' }, options), after);
  },
};
function quizResult() {
  const good = quiz.results.filter(r => r.ok).length;
  const earned = quiz.results.reduce((n, r) => n + (r.points || 0), 0);
  const topics = [...new Map(quiz.results.map(r => [r.id, r])).values()], gaps = topics.filter(t => t.level === 'gap');
  return h('div', { class: 'stack' }, h('h1', { class: 'score' }, String(good), h('small', {}, ` из ${quiz.items.length}`)), h('div', { class: 'steps', 'aria-hidden': 'true' }, quiz.results.map(r => h('i', { class: r.ok ? 'ok' : 'bad' }))), h('p', {}, gaps.length ? `Повторить: ${gaps.map(t => t.title).join(', ').replace(/\.$/, '')}.` : good < quiz.items.length ? 'Есть ошибки, но в целом тема идёт хорошо. Перечитайте конспект и попробуйте ещё раз.' : 'Всё верно, пробелов нет.'),
    me.role === 'student' && me.grp && h('div', { class: 'row between wrap' }, h('span', { class: 'lab' }, earned ? `В рейтинг: +${rating.points(earned)}` : 'В этот раз без новых баллов, набранное осталось'), btn('Рейтинг', () => go('rating'))),
    h('div', { class: 'list' }, topics.map(t => h('button', { type: 'button', class: 'item', onclick: () => go('material', { id: t.id }) }, h('span', { class: 'grow' }, t.title), tag(t.level)))),
    btn('Показать на графе', () => { scope = ''; go('graph', { id: (gaps[0] || topics[0])?.id }, true); }, 'main'), gaps.length > 0 && askTeacher(gaps[0].subject), btn('Ещё раз', act(() => startQuiz(quiz.what))));
}

// ---------- «Принимаю сейчас» ----------
screens.receptions = {
  tab: 'receptions', poll: 3000,
  load: () => get('/receptions'),
  view(list) {
    return [h('header', { class: 'top' }, h('h1', { class: 'grow' }, 'Кто принимает')),
      list.length ? h('div', {}, list.map(r => h('button', { type: 'button', class: 'alert', onclick: () => go('reception', { code: r.code }) },
        h('span', { class: 'grow' }, h('strong', {}, r.teacher), h('span', {}, r.subject), h('span', { class: 'small' }, [r.room, span(r), (r.groups.length > 1 || me.role === 'teacher') && r.groups.map(shortGroup).join(', '), r.subgroup && `подгруппа ${r.subgroup}`].filter(Boolean).join(', '))),
        h('span', { class: 'count' }, h('b', {}, String(r.waiting)), r.joined ? 'вы тоже' : 'в очереди'))))
        : h('div', { class: 'empty' }, icon('receptions'), h('p', { class: 'big' }, 'Сейчас никто не принимает'), h('p', { class: 'soft' }, 'Когда преподаватель откроет приём, он появится здесь и на экране «Сегодня».')),
      canOpen() ? btn(me.role === 'teacher' ? 'Начать приём' : 'Открыть очередь к преподавателю', act(() => startReception({})), 'main wide') : h('p', { class: 'soft' }, 'Приём открывает преподаватель или староста группы.'),
      h('h2', {}, 'Как определяется порядок'),
      h('p', {}, 'Записываются только на защиту практик и лабораторных. Время записи не влияет: когда список закрыт, порядок решает жребий. Первыми идут те, кого не успели принять в прошлый раз.')];
  },
};
const shortGroup = g => g.split('-').slice(0, 2).join('-');
/** Преподаватель сначала отмечает, для каких групп приём. */
async function startReception(a) {
  if (me.role !== 'teacher' || me.groups.length < 2) return go('newReception', a);
  const mine = (await get('/receptions/groups')).filter(g => !a.subject || !g.subjects || g.subjects.includes(a.subject)).map(g => g.grp);
  if (mine.length < 2) return go('newReception', { ...a, groups: mine });
  const boxes = mine.map(g => [g, h('input', { type: 'checkbox', checked: a.groups ? a.groups.includes(g) : g === me.grp, onchange: () => count() })]);
  const chosen = () => boxes.filter(([, x]) => x.checked).map(([g]) => g);
  const next = btn('Дальше', () => { const groups = chosen(); d.close(); return go('newReception', { ...a, groups, subgroup: groups.length > 1 || groups[0] !== me.grp ? 0 : a.subgroup }); }, 'main wide');
  const count = () => { const n = chosen().length; next.disabled = !n; next.textContent = n ? `Дальше, ${plural(n, 'группа', 'группы', 'групп')}` : 'Выберите группу'; };
  count();
  const d = sheet('Для кого приём?', a.subject && h('p', { class: 'soft' }, a.subject),
    h('div', { class: 'stack tight' }, boxes.map(([g, input]) => h('label', { class: 'check' }, input, shortGroup(g)))),
    next, h('p', { class: 'small soft' }, 'Если групп несколько, очередь будет одна и порядок решит общий жребий.'));
}
screens.newReception = {
  async load({ groups }) {
    if (!groups?.length) return get('/receptions/subjects');
    const mine = (await get('/receptions/groups')).filter(g => groups.includes(g.grp));
    if (mine.some(g => !g.subjects)) return null; // расписание недоступно, предмет вписывают сами
    return [...new Set(mine.flatMap(g => g.subjects))].sort().map(subject => ({ subject, groups: mine.filter(g => g.subjects.includes(subject)).map(g => g.grp) }));
  },
  view(subjects, a) {
    const elder = me.role !== 'teacher';
    const audience = subject => subjects?.find(s => s.subject === subject)?.groups || a.groups || [];
    const whom = h('p', {});
    if (subjects ? !subjects.length : elder) return h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Открыть приём'), h('p', {}, subjects ? elder ? 'В расписании группы нет практик и лабораторных.' : 'В расписании этой группы нет ваших практик и лабораторных.' : 'Расписание сейчас недоступно, поэтому приём может открыть только преподаватель.'));
    const f = { teacher: elder ? h('select', { required: true }) : h('input', { value: me.name, readonly: true }), room: h('input', { value: a.room || '', required: true, maxlength: 60, placeholder: '1-109 или онлайн', list: 'rooms', autocomplete: 'off' }) };
    let minutes = 90, subgroup = a.subgroup || 0;
    const today = new Date(Date.now() + 3 * 36e5).toISOString().slice(0, 10), later = a.day > today; // с карточки будущей пары сразу предлагаем её время
    const soon = new Date((Math.floor(Date.now() / 36e5) + 4) * 36e5).toISOString(); // ближайший полный час по Кирову
    const now = h('input', { type: 'checkbox', checked: !later });
    const day = h('input', { type: 'date', min: today, value: later ? a.day : soon.slice(0, 10) }), start = h('input', { type: 'time', step: 300, value: later ? a.start : soon.slice(11, 16) });
    // начало пар и ближайшие полчаса одним нажатием, другое время можно вписать
    const quick = h('div', { class: 'chips' }), chips = () => {
      const t = Math.ceil((mskMinutes() + 10) / 5) * 5, near = day.value === today && t < 1440 ? [[`${p2(Math.floor(t / 60))}:${p2(t % 60)}`, 'Скоро']] : [];
      quick.replaceChildren(...[...near, ...PAIRS.filter(p => day.value !== today || mins(p) > mskMinutes()).map(p => [p, ''])].map(([p, note]) =>
        h('button', { type: 'button', 'aria-pressed': String(start.value === p), onclick: () => { start.value = p; chips(); } }, note ? `${note}, ${p}` : p)));
    };
    chips(); day.addEventListener('change', chips); start.addEventListener('input', chips);
    const rooms = h('datalist', { id: 'rooms' }, h('option', { value: 'Онлайн' }));
    get(`/schedule?everywhere=${me.groups.length > 1}`).then(s => rooms.append(...[...new Set(s.lessons.filter(x => x.mine && x.room).map(x => x.room))].sort().map(v => h('option', { value: v })))).catch(() => { /* без расписания аудиторию вписывают сами */ });
    const plan = h('div', { class: 'stack' }, h('label', {}, 'Дата', day), h('label', {}, 'Время начала', start), quick), send = h('button', { class: 'btn main' });
    const mode = () => { plan.hidden = now.checked; day.required = start.required = !now.checked; send.textContent = now.checked ? 'Открыть запись' : 'Запланировать приём'; };
    now.addEventListener('change', mode); mode();
    const time = h('div'), sub = h('div');
    const paint = () => {
      time.replaceChildren(seg('Сколько принимаете', [[45, '45 мин'], [90, '1,5 часа'], [180, '3 часа']], minutes, v => { minutes = v; paint(); }));
      sub.replaceChildren(seg('Для кого', [[0, a.groups?.length > 1 ? 'Все' : 'Вся группа'], [1, '1'], [2, '2'], [3, '3']], subgroup, v => { subgroup = v; paint(); }));
    };
    paint();
    const box = h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Открыть приём'), h('p', { class: 'soft' }, 'Защита практик и лабораторных. На лекции записи нет.'), !elder && whom, elder && h('p', {}, 'Очередь увидит вся группа с пометкой, что её открыл староста.'));
    const choice = () => {
      const input = h('select', {}, subjects.map(s => h('option', { value: s.subject, selected: s.subject === a.subject }, s.subject)));
      const who = () => elder && f.teacher.replaceChildren(...subjects.find(s => s.subject === input.value).teachers.map(t => h('option', { value: t, selected: t === a.teacher }, t)));
      const tell = () => { const g = audience(input.value); whom.textContent = g.length ? `${g.length > 1 ? 'Группы' : 'Группа'}: ${g.map(shortGroup).join(', ')}` : ''; };
      input.addEventListener('change', () => { who(); tell(); }); who(); tell();
      return { input, field: h('label', {}, 'Предмет', input) };
    };
    (subjects?.length ? Promise.resolve(choice()) : subjectInput(a.subject)).then(({ input, field }) => box.append(h('form', { class: 'stack', onsubmit: act(async () => {
      const r = await post('/receptions', { teacher: f.teacher.value, subject: input.value, room: f.room.value, minutes, subgroup, groups: audience(input.value), ...(!now.checked && { day: day.value, start: start.value }) });
      await go('reception', { code: r.code }, true);
      if (r.existing) toast('По этому предмету приём уже открыт');
      if (!now.checked && !r.existing && !r.added) toast('Приём запланирован, студенты уже могут записаться');
      if (r.added) toast(`Приём уже шёл, добавили: ${r.added}`);
    }) }, field, h('label', {}, 'Кто принимает', f.teacher), h('label', {}, 'Аудитория', f.room, h('small', {}, 'Корпус и номер, как в расписании, или «онлайн».')), rooms,
    h('label', { class: 'check' }, now, 'Начать сейчас'), plan,
    h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Сколько'), time), h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Подгруппа'), sub), send)));
    return box;
  },
};
screens.reception = {
  tab: 'receptions', poll: 3000,
  load: async ({ code }) => ({ r: await get('/receptions/' + code), d: await directory() }),
  view({ r, d }) {
    const act1 = (name, seen) => act(async () => {
      try { await post(`/receptions/${r.code}/${name}`, seen && { entry: seen.id }); } catch (e) { if (e.status === 409) await refresh(); throw e; }
      await refresh();
    });
    const mine = r.entries.find(e => e.me), now = r.entries.find(e => e.state === 'now'), wait = r.entries.filter(e => e.state === 'waiting');
    const n = +r.room.split('-')[0], b = /^\d+-/.test(r.room) && d.buildings.find(v => v.n === n);
    const place = mine ? wait.indexOf(mine) + 1 : 0;
    const mineNow = mine?.state === 'now' && r.state === 'live';
    const big = (a, c) => h('div', { class: 'place', role: 'status' }, h('div', { class: 'num' + (/^\d+$/.test(a) ? ' huge' : '') }, a), h('p', {}, c));
    const status = r.state === 'done' ? big('Приём закончен', 'Он в архиве. Кого не успели принять, в следующий раз пойдут первыми.')
      : r.state === 'signup' ? big(String(r.entries.length), mine ? 'записались, вы тоже. Порядок решит жребий.' : 'записались. Порядок решит жребий, спешить не нужно.')
        : r.state === 'closed' ? big('Список закрыт', r.host ? 'Проведите жребий, он расставит всех по порядку.' : 'Сейчас жребий расставит всех по порядку.')
          : mine?.state === 'now' ? big('Ваша очередь', 'Заходите. Когда закончите, нажмите кнопку ниже.')
            : place ? place === 1 ? big('Вы следующий', now ? `Сейчас отвечает: ${now.name}` : '') : big(String(place - 1 + (now ? 1 : 0)), `перед вами. ${now ? `Сейчас отвечает: ${now.name}` : ''}`)
              : big(now ? now.name : 'Очередь пуста', now ? 'Сейчас отвечает' : r.refusal ? 'Сейчас никто не ждёт' : 'Можно записаться');
    const work = h('input', { maxlength: 80, placeholder: 'Лабораторная 3', 'aria-label': 'Что сдаёте' });
    const why = e => [e.grp && shortGroup(e.grp), e.unknown ? 'без учётки ВятГУ' : '', e.prio ? 'не успели в прошлый раз' : '', { 1: 'записался после жребия', 2: 'уступил место', 3: 'не подошёл' }[e.late], e.work].filter(Boolean).join(', ');
    return [h('section', { class: 'hero wait' + (mineNow ? ' go' : '') }, h('div', { class: 'top' }, h('span', { class: 'grow' }, backBtn()),
      r.state !== 'done' && round('share', 'Позвать группу', act(() => shareLink(`${r.teacher} принимает: ${r.subject}, ауд. ${r.room}, ${span(r)}`, r.link)))),
    h('h1', {}, r.teacher), h('p', { class: 'soft' }, [r.subject, span(r), r.subgroup && `подгруппа ${r.subgroup}`].filter(Boolean).join(', ')),
    (r.groups.length > 1 || me.role === 'teacher') && h('p', { class: 'soft small' }, r.groups.map(shortGroup).join(', ')),
    h('div', { class: 'row between gap' }, h('span', { class: 'soft small' }, b ? b.address : 'Где', !r.by_teacher && h('span', { class: 'block' }, 'Очередь открыл староста')), h('span', { class: 'plate' }, r.room)), status),
    h('div', { class: 'half' }, h('div', { class: 'stack' },
      // действия студента
      !mine && !r.refusal && h('form', { class: 'stack', onsubmit: act(async () => { await post(`/receptions/${r.code}/join`, { work: work.value }); work.blur(); await refresh(); }) },
        h('label', {}, 'Что сдаёте', work), h('button', { class: 'btn main' }, r.state === 'live' ? 'Встать в конец очереди' : 'Записаться')),
      !mine && !(r.host && r.by_teacher) && r.refusal && ['signup', 'live'].includes(r.state) && h('p', { class: 'soft' }, `${r.refusal}.`),
      !mine && !me.grp && !me.office && btn('Выбрать группу', () => go('profile'), 'main'),
      mine?.state === 'now' && btn('Я закончил', act1('finished', mine), 'main wide'),
      mine && r.state === 'live' && mine.state !== 'done' && btn('Уступить и уйти в конец', act1('yield'), 'wide'),
      mine && ['signup', 'live'].includes(r.state) && mine.state === 'waiting' && btn('Выйти из очереди', act1('leave'), 'quiet'),
      // действия того, кто открыл приём
      r.host && r.state !== 'done' && h('section', { class: 'stack' }, h('h2', {}, 'Управление'),
        over(r) && h('p', { class: 'late' }, `Время вышло. В ${clock(r.until_at + 3600)} приём закроется сам, если его не продлить.`),
        r.state === 'signup' && (r.entries.length ? btn('Закрыть запись', act1('close'), 'main') : h('p', { class: 'soft' }, 'Закрыть запись и провести жребий можно, когда кто-нибудь запишется.')),
        r.state === 'closed' && btn('Провести жребий', act1('draw'), 'main'),
        r.state === 'live' && now && [btn('Принято, следующий', act1('finished', now), 'main'), btn('Не подошёл, в конец', act1('skip', now))],
        btn('Продлить на 30 минут', act(async () => { await post(`/receptions/${r.code}/extend`); await refresh(); toast('Приём продлён'); })),
        btn('Завершить приём', () => ask('Завершить приём?', 'Кто не успел, в следующий раз пойдёт первым.', 'Завершить', async () => { await post(`/receptions/${r.code}/end`); await refresh(); }), 'quiet')),
      ), h('div', {}, h('h2', {}, r.drawn ? 'Очередь' : 'Записались, по алфавиту'),
      h('div', { class: 'list' }, r.entries.map(e => h('div', { class: 'item' + (e.state === 'done' ? ' isdone' : '') + (e.state === 'now' ? ' isnow' : '') },
        r.drawn && h('span', { class: 'n' }, e.state === 'done' ? '✓' : e.state === 'now' ? '' : String(wait.indexOf(e) + 1)),
        h('span', { class: 'grow' }, h('span', { class: 'title' }, e.name + (e.me ? ' (вы)' : '')), h('span', { class: 'soft small block' }, why(e))))))))];
  },
};

// ---------- сервисы и справочник ----------
/** Каталог сервисов на экране «Справка». Новый сервис добавляется одной строкой: who решает, кому он виден. */
const SERVICES = [
  { name: 'Свободные аудитории', about: 'На пару или на несколько подряд', icon: 'places', open: () => go('places', { tab: 'rooms' }) },
  { name: 'Пары преподавателя', about: 'Когда и в какой аудитории', icon: 'user', open: () => go('places', { tab: 'teachers' }) },
  { name: 'Приём и очередь', about: 'Защита лабораторных и практик', icon: 'receptions', who: () => !me.office, open: () => go('receptions') },
  { name: 'Сроки сдачи', about: 'Что и к какому дню сдать', icon: 'check', who: () => !me.office, open: () => go('deadlines') },
  { name: 'Темы курсовых', about: 'Выбор до срока, спорные темы решает жребий', icon: 'list', who: () => !me.office, open: () => go('coursework') },
  { name: 'Рейтинг по тестам', about: 'Баллы за проверку себя', icon: 'repeat', who: studies, open: () => go('rating') },
];
screens.directory = {
  tab: 'directory',
  load: directory,
  view(d) {
    const out = h('div', { class: 'dir' });
    const phone = p => h('a', { href: 'tel:+7' + tel(p), class: 'tel' }, p);
    const norm = s => s.toLowerCase().replaceAll('ё', 'е');
    const form = f => h('div', { class: 'item' }, ext(f.name, f.url, 'grow'));
    const building = n => d.buildings.find(b => b.n === n);
    const help = x => h('details', {}, h('summary', {}, x.q), h('div', { class: 'stack' },
      h('p', {}, h('b', {}, x.where)), h('p', {}, x.how), x.phones.length > 0 && h('p', { class: 'row wrap gap' }, x.phones.map(phone)),
      x.form && h('div', { class: 'list' }, d.forms.filter(f => f.name.includes(x.form)).map(form)),
      (x.form || x.where.includes('кабинет')) && ext('Открыть заявления в личном кабинете', d.cabinet, 'btn'), x.url && ext('Открыть', x.url, 'btn'),
      h('p', { class: 'small' }, ext('Источник на сайте ВятГУ', x.source))));
    const faculty = f => { const b = building(f.building); return h('details', {}, h('summary', {}, f.name, f.institute && h('span', { class: 'soft small block' }, f.institute)), h('div', { class: 'stack' },
      f.head && h('p', {}, `${f.post}: ${f.head}`), h('p', {}, `Корпус ${f.building}${b ? `, ${b.address}` : ''}${f.room ? `, каб. ${f.room}` : ''}`), h('p', { class: 'row wrap gap' }, f.phone.split(/,\s*/).map(phone)),
      h('p', {}, f.email.map((m, i) => [i ? ', ' : '', h('a', { href: 'mailto:' + m }, m)])))); };
    const nothing = () => h('div', { class: 'stack' }, h('p', {}, 'Такого в справочнике нет. Спросите в отделе координации работы со студентами:'), h('p', {}, phone(d.okr.phone), `, корпус ${d.okr.building}, ${d.okr.room}`));
    const chair = x => h('details', {}, h('summary', {}, x.name), h('div', { class: 'stack' }, x.head && h('p', {}, `${x.post}: ${x.head}`), h('p', {}, x.where),
      h('p', { class: 'row wrap gap' }, x.phone.split(/,\s*/).map(phone)), x.email.length > 0 && h('p', {}, x.email.map((m, i) => [i ? ', ' : '', h('a', { href: 'mailto:' + m }, m)]))));
    const fold = (title, items, view) => items.length > 0 && h('details', {}, h('summary', {}, `${title} (${items.length})`), h('div', { class: 'list' }, items.map(view)));
    let wait;
    const paint = q => {
      const words = norm(q).split(/\s+/).filter(Boolean).map(w => w.length > 5 ? w.slice(0, -2) : w), hit = (...s) => words.every(w => norm(s.join(' ')).includes(w));
      // «ФАВТ» и «ПГАС» это первые буквы названия, союз «и» в них то есть, то нет
      const short = words.length === 1 && /^[а-я]{3,}$/.test(words[0]) && norm(q).trim(), first = s => norm(s).match(/[а-я]+/g).map(w => w[0]).join('');
      const abbr = s => short && [first(s), first(s.replace(/ и /g, ' '))].some(x => x.includes(short)), number = +(/^(?:корп\S*\s*)?№?\s*(\d{1,2})$/.exec(norm(q).trim())?.[1] || 0);
      const H = number ? [] : d.help.filter(x => hit(x.q, x.where, x.how) || abbr(x.q) || (x.form && d.forms.some(f => f.name.includes(x.form) && abbr(f.name)))), F = d.faculties.filter(x => number ? x.building === number : hit(x.name, x.institute, x.head || '', 'деканат факультет') || abbr(x.name)), Z = number ? [] : d.forms.filter(x => hit(x.name) || abbr(x.name)), B = d.buildings.filter(x => number ? x.n === number : hit(`корпус ${x.n}`, x.address)),
        K = number ? [] : (d.chairs || []).filter(x => hit(x.name, x.head) || abbr(x.name)), O = (d.dorms || []).filter(x => number ? x.n === number && !/^корп/.test(norm(q).trim()) : hit(`общежитие общага ${x.n}`, x.address));
      const part = (title, items, view) => items.length > 0 && h('section', {}, h('h2', {}, title), items.map(view));
      const all = [part('Что нужно сделать', H, help), part('Факультеты и институты', F, faculty),
        q ? part('Кафедры', K, chair) : fold('Кафедры', K, chair), q ? part('Общежития', O, buildingRow) : fold('Общежития', O, buildingRow),
        q ? part('Бланки заявлений', Z, form) : h('section', {}, h('h2', {}, 'Заявления и корпуса'), h('p', {}, 'В личном кабинете откройте раздел «Документы»: там шаблоны, которые подают онлайн.'), ext('Открыть шаблоны в кабинете', d.cabinet, 'btn main wide'),
          h('details', {}, h('summary', {}, `Бланки на сайте ВятГУ (${Z.length})`), h('div', { class: 'list' }, Z.map(form)))),
        q ? part('Корпуса', B, buildingRow) : h('details', {}, h('summary', {}, `Адреса корпусов (${B.length})`), h('div', { class: 'list' }, B.map(buildingRow)))].filter(Boolean);
      out.replaceChildren(...all.flat(9).filter(Boolean));
      clearTimeout(wait);
      if (out.childElementCount) return;
      out.replaceChildren(nothing());
      if (q.length > 2) wait = setTimeout(() => more(q), 400);
    };
    // своих записей нет: правила, ректорат и вопросы словами знает бот, показываем его готовый ответ
    const more = async q => {
      const r = await get('/directory/answer?q=' + encodeURIComponent(q)).catch(() => null);
      if (!r?.text || search.value.trim() !== q) return;
      out.replaceChildren(h('div', { class: 'stack' }, r.text.split('\n\n').map(p => h('p', { class: 'lines' }, p.split(/(\(8332\) [\d-]+)/).map((s, i) => i % 2 ? phone(s) : s))), r.links.map(x => ext(x.text, x.url))));
    };
    const buildingRow = b => h('div', { class: 'item' }, h('span', { class: 'n' }, String(b.n)), h('span', { class: 'grow' }, b.address), phone(b.phone));
    paint('');
    const search = h('input', { type: 'search', class: 'find', placeholder: ai.on() ? 'Поиск или вопрос своими словами' : 'Поиск: справка, деканат, корпус 3', 'aria-label': 'Поиск по справочнику', maxlength: 300,
      oninput: () => { const q = search.value.trim(); smart.hidden = !ai.on() || q.length < 8 || !q.includes(' '); paint(q); } });
    // нейросеть выбирает записи, а телефоны, адреса и бланки берутся из справочника
    const smart = h('button', { class: 'btn main wide', hidden: true }, 'Спросить нейросеть');
    const askForm = h('form', { class: 'stack', onsubmit: act(async () => {
      if (smart.hidden) return;
      const r = await ai.ask(search.value.trim());
      if (!r) return;
      const pick = (title, items, view) => items.length > 0 && h('section', {}, h('h2', {}, title), items.map(view));
      const found = [pick('Что нужно сделать', r.help.map(i => d.help[i]), help), pick('Факультеты и институты', r.faculties.map(i => d.faculties[i]), faculty), pick('Бланки заявлений', r.forms.map(i => d.forms[i]), form)].filter(Boolean);
      out.replaceChildren(...(found.length ? [h('p', { class: 'small soft' }, 'Записи подобрала нейросеть, сами данные из справочника.'), ...found] : [nothing()]));
      out.querySelector('details')?.setAttribute('open', '');
    }) }, search, smart);
    return [h('h1', {}, 'Сервисы и справка'), h('div', { class: 'services' }, SERVICES.filter(x => !x.who || x.who()).map(x => h('button', { type: 'button', class: 'service', onclick: x.open }, icon(x.icon), h('b', {}, x.name), h('span', { class: 'small soft' }, x.about)))), askForm, out,
      h('p', { class: 'small soft' }, `Данные с сайта ВятГУ на ${human(d.checked)}: `, ext('контакты', d.sources.contacts), ', ', ext('бланки', d.sources.forms), '. Перед визитом позвоните: кабинеты меняются.')];
  },
};
/** «742-510» это внутренний вид номера 74-25-10 с кодом Кирова. */
const tel = p => { const n = p.replace(/\D/g, '').replace(/^8?8332/, ''); return '8332' + n; };

// ---------- запуск ----------
$('#nav').append(h('div', { class: 'brand' }, h('img', { src: '/static/icon.svg', alt: '' }), 'ВятГУру'), ...[['today', 'Сегодня'], ['graph', 'Граф'], ['receptions', 'Приём'], ['chats', 'Чаты'], ['broadcast', 'Всем'], ['directory', 'Справка'], ['profile', 'Профиль']].map(([tab, text]) =>
  h('button', { type: 'button', 'data-tab': tab, onclick: () => go(tab, {}, true) }, icon({ chats: 'receptions', broadcast: 'bell', profile: 'user' }[tab] || tab), text)),
h('button', { type: 'button', class: 'me', id: 'navme', onclick: () => go('profile') }));

(async () => {
  await max.boot();
  start = max.startParam();
  try {
    cfg = await get('/config');
    // на устройстве сменили профиль MAX: прежний вход чужой
    const saved = tab.get('token') || store.get('token');
    if (saved) await adopt(saved).catch(e => { if (e.status !== 401) throw e; signOut(); });
    let active = !!token || (await post('/session')).user;
    if (active && max.userId() && store.get('max') !== max.userId()) { await post('/logout'); signOut(); active = false; }
    if (active) me = await get('/me').catch(e => { if (e.status === 401) return null; throw e; });
    const room = /^demo_.{12}/.exec(start)?.[0];
    const code = new URLSearchParams(location.hash.slice(1)).get('demo');
    if (code) history.replaceState(history.state, '', location.pathname + location.search); // код не остаётся в адресе
    if (code && cfg.demo && !me?.demo) await signIn('demo', { code }).catch(e => toast(e.message, true));
    if (room && cfg.demo && (!me || (me.demo && me.room !== room))) await signIn('demo', { room, device: device() }).catch(e => toast(e.message, true));
    // ссылка с QR-кода на слайде: сразу в демо, без первого экрана
    if (start === 'demo' && cfg.guest && !me?.demo && !me?.grp && !me?.office) {
      if (!max.inMax) history.replaceState(history.state, '', location.pathname); // после выхода обновление страницы не вернёт в демо
      await signIn('guest', { role: 'student', init_data: max.initData(), device: device() }).catch(e => toast(e.message, true));
    }
    if (!me && max.inMax && cfg.max) await signIn('max', { init_data: max.initData() }).catch(e => toast(e.message, true));
  } catch (e) {
    root.dataset.screen = 'error';
    root.replaceChildren(h('div', { class: 'stack' }, h('h1', {}, 'Не получилось открыть'), h('p', {}, e.message), btn('Повторить', () => location.reload(), 'main'), h('p', { class: 'small soft' }, 'Или подождите: через 10 секунд попробуем сами.')));
    setTimeout(() => location.reload(), 10000);
    return;
  }
  ready = true;
  if (history.state?.sheet) history.replaceState({ ...history.state, sheet: false }, ''); // страницу обновили при открытом окне
  if (!me) return go('welcome', {}, true);
  if (max.inMax && cfg.account && !me.account && !me.demo && me.role === 'student' && store.get('asked') !== max.userId()) {
    store.set('asked', max.userId());
    return go('link', {}, true);
  }
  if (start || !history.state || ['welcome', 'link'].includes(history.state.name)) return enter();
  return show();
})();
