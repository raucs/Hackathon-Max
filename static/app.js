import * as max from './max.js';
import { drawGraph } from './graph.js';
import { chatsUi } from './chats.js';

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
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false && x !== ''));
  return el;
}
const btn = (text, onclick, cls = '', props = {}) => h('button', { type: 'button', class: 'btn ' + cls, onclick, ...props }, text);
const ext = (text, href, cls = '') => h('a', { href, target: '_blank', rel: 'noopener noreferrer', class: cls }, text);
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
let token = store.get('token');
let cfg = {}, me = null, start = '';

class ApiError extends Error { constructor(status, text) { super(text); this.status = status; } }
async function api(method, path, body) {
  const form = body instanceof FormData;
  let r;
  try {
    r = await fetch('/api' + path, {
      method, body: form ? body : method === 'GET' ? undefined : JSON.stringify(body || {}),
      headers: { ...(!form && method !== 'GET' && { 'Content-Type': 'application/json' }), ...(token && { Authorization: 'Bearer ' + token }) },
    });
  } catch { throw new ApiError(0, 'Нет связи с сервером. Проверьте интернет и повторите'); }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && token && !path.startsWith('/login')) {
    signOut();
    go('welcome', {}, true);
  }
  if (!r.ok) throw new ApiError(r.status, typeof data.detail === 'string' ? data.detail : 'Проверьте, что поля заполнены верно');
  return data;
}
const get = path => api('GET', path), post = (path, body) => api('POST', path, body);

function signOut() { token = null; me = null; store.set('token', null); }
async function signIn(path, body) {
  const r = await post('/login/' + path, body);
  token = r.token; store.set('token', token);
  store.set('max', max.userId());
  me = await get('/me');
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
  const d = h('dialog', { 'aria-label': title }, h('div', { class: 'stack' }, h('h2', {}, title), body,
    btn('Закрыть', () => d.close(), 'quiet')));
  d.addEventListener('close', () => d.remove());
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  document.body.append(d);
  d.showModal();
  return d;
}
function ask(title, text, yes, fn) {
  const d = sheet(title, h('p', {}, text), btn(yes, act(async () => { await fn(); d.close(); }), 'danger'));
}
async function shareLink(text, path) {
  const url = new URL(path, location.origin).href;
  const r = await max.share(text, url);
  if (r === 'copied') toast('Ссылка скопирована, вставьте её в чат');
  if (r === 'failed') sheet('Скопируйте ссылку', h('input', { value: url, readonly: true, 'aria-label': 'Ссылка', onfocus: e => e.target.select() }));
}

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
let current, last = '', timer;
function go(name, args = {}, replace = false) {
  const depth = replace ? (history.state?.depth || 0) : (history.state?.depth || 0) + 1;
  history[replace ? 'replaceState' : 'pushState']({ name, args, depth }, '');
  return show();
}
const back = () => history.state?.depth ? history.back() : go('today', {}, true);
window.addEventListener('popstate', () => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); show(); });

async function show() {
  const st = history.state || { name: 'today', args: {} };
  const screen = screens[st.name] || screens.today;
  const run = current = { screen, args: st.args };
  clearTimeout(timer);
  let data;
  try { data = screen.load ? await screen.load(st.args) : null; } catch (e) {
    if (run !== current || e.status === 401) return;
    chrome(run);
    root.replaceChildren(h('div', { class: 'stack' }, h('h1', {}, 'Не получилось открыть'), h('p', {}, e.message),
      btn('Повторить', show, 'main'), btn('Выбрать группу', () => go('profile')), btn('На главную', () => go('today', {}, true), 'quiet')));
    return;
  }
  if (run !== current) return;
  last = JSON.stringify(data);
  draw(run, data);
  scrollTo(0, 0);
  root.focus({ preventScroll: true });
  if (screen.poll) timer = setTimeout(() => poll(run), screen.poll);
}
function chrome(run) {
  const tab = run.screen.tab, nav = $('#nav'), demo = $('#demo');
  nav.hidden = !tab || !me;
  nav.querySelectorAll('button').forEach(b => b.dataset.tab === tab ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  max.backButton((history.state?.depth || 0) > 0, back);
  demo.hidden = !me?.demo;
  if (me?.demo) demo.replaceChildren(h('span', {}, `Демо: ${me.name}`),
    h('button', { type: 'button', onclick: act(pickPerson) }, 'Сменить'));
}
function draw(run, data) {
  root.replaceChildren(...[run.screen.view(data, run.args)].flat(9).filter(Boolean));
  chrome(run);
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
      if (s !== last) { last = s; const y = scrollY; draw(run, data); scrollTo(0, y); }
    } catch (e) {
      if (run !== current) return;
      if (e.status === 0) $('#offline').hidden = false; else return show();
    }
  }
  timer = setTimeout(() => poll(run), run.screen.poll);
}
const refresh = async () => { const y = scrollY; await show(); scrollTo(0, y); };
const backBtn = (text = 'Назад') => h('button', { type: 'button', class: 'back', onclick: back }, '← ' + text);

/** В демо можно стать любым человеком из тестовой базы, комната остаётся той же. */
async function pickPerson() {
  const { teachers, students, admins } = await get('/demo/people');
  const row = (p, note) => h('button', { type: 'button', class: 'item', 'aria-current': String(p.id === me.person), onclick: act(async () => {
    d.close(); picked = known = null;
    await signIn('demo', { person: p.id, room: me.room });
    await go('today', {}, true);
  }) }, h('span', { class: 'grow' }, p.name, h('span', { class: 'soft small block' }, note)));
  const d = sheet('За кого войти', h('p', { class: 'small soft' }, 'Тестовая база: люди вымышлены, группы и предметы настоящие.'),
    h('div', { class: 'scroll people' }, h('h2', {}, 'Администратор'), h('div', { class: 'list' }, admins.map(a => row(a, 'ведёт список чатов'))), h('h2', {}, 'Преподаватели'), h('div', { class: 'list' }, teachers.map(t => row(t, t.subjects.join(', ')))),
      [...new Set(students.map(x => x.grp))].map(g => [h('h2', {}, g), h('div', { class: 'list' }, students.filter(x => x.grp === g).map(x => row(x, `${x.subgroup} подгруппа`)))])));
}

// ---------- вход ----------
const screens = {};
const accountForm = (button, cls = 'main wide') => {
  const login = h('input', { name: 'login', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', required: true, placeholder: 'stud000000' });
  const password = h('input', { name: 'password', type: 'password', autocomplete: 'current-password', required: true });
  return h('form', { class: 'stack', onsubmit: act(async () => {
    await signIn('account', { login: login.value, password: password.value, init_data: max.initData() });
    password.value = '';
    return enter();
  }) },
  h('label', {}, 'Логин цифрового аккаунта ВятГУ', login), h('label', {}, 'Пароль', password),
  h('button', { class: 'btn ' + cls }, button),
  h('p', { class: 'small soft' }, 'Пока подходят только учётки участников пилота. Пароль проверяет наш сервер, в ВятГУ он не отправляется.'));
};
const brand = () => h('div', { class: 'row' }, h('img', { src: '/static/icon.svg', alt: '', width: 48, height: 48 }), h('h1', {}, 'ВятГУру'));
screens.welcome = {
  view() {
    if (cfg.max) return h('div', { class: 'stack welcome' }, brand(), h('p', { class: 'big' }, 'Зайдите через MAX'),
      h('p', {}, 'Приложение узнаёт вас по профилю MAX, поэтому в браузере оно не открывается.'),
      cfg.bot && ext('Открыть в MAX', `https://max.ru/${encodeURIComponent(cfg.bot)}?startapp${/^[\w-]+$/.test(start) ? '=' + start : ''}`, 'btn main wide'),
      max.inMax && h('p', { class: 'small soft' }, 'Уже в MAX? Закройте мини-приложение и откройте снова.'),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
    return h('div', { class: 'stack welcome' }, brand(),
      h('p', {}, 'Расписание группы, конспекты и очередь к преподавателю.'),
      cfg.account ? accountForm('Войти') : h('p', {}, 'Вход по цифровому аккаунту ВятГУ скоро подключим. Пока всё можно попробовать в демо.'),
      cfg.demo && btn('Открыть демо', act(async () => { await signIn('demo', { room: '' }); return enter(); }), cfg.account ? 'wide' : 'main wide'),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
  },
};
/** Один раз после первого входа через MAX, потом из профиля. */
screens.link = {
  view: () => h('div', { class: 'stack welcome' }, brand(), h('p', { class: 'big' }, 'Привяжите учётку ВятГУ'),
    h('p', {}, 'Это нужно один раз. Имя и группа подставятся сами, а объявления преподавателей увидит только их получатель.'),
    accountForm('Привязать'), btn('Позже', () => enter(), 'quiet')),
};

/** После входа: выполняем то, зачем пришли по ссылке, иначе открываем главную. */
async function enter() {
  const p = start; start = '';
  if (me.demo && /^demo_/.test(p) && p.length === 17) toast('Вы в общей демо-комнате');
  const what = p.replace(/^demo_.{12}/, '');
  if (what.startsWith('g_')) {
    const [, hex, sub] = what.split('_');
    const grp = new TextDecoder().decode(new Uint8Array((hex.match(/../g) || []).map(x => parseInt(x, 16))));
    const set = async () => { await api('PATCH', '/me', { grp, subgroup: +sub || 0 }); me = await get('/me'); };
    if (!me.grp) await set().catch(e => toast(e.message, true));
    else if (me.grp !== grp || me.subgroup !== +sub) ask('Сменить группу?', `Вам прислали расписание: ${grp}${+sub ? `, подгруппа ${sub}` : ''}. Сейчас у вас ${me.grp}.`, 'Сменить', async () => { await set(); await refresh(); });
  }
  if (what.startsWith('m_')) return go('shared', { code: what.slice(2) }, true);
  if (what.startsWith('q_')) return go('reception', { code: what.slice(2) }, true);
  return go(me.grp ? 'today' : 'profile', {}, true);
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
  load: async () => (me = await get('/me')),
  view(u) {
    const save = async body => { await api('PATCH', '/me', body); await refresh(); };
    const name = h('input', { value: u.name, maxlength: 80, required: true });
    return h('div', { class: 'stack' }, u.grp && backBtn(), h('h1', {}, u.grp ? 'Профиль' : 'Выберите группу'),
      u.grp ? h('div', { class: 'stack' }, h('div', {}, h('span', { class: 'soft small' }, 'Группа'), h('div', { class: 'big' }, u.grp)),
        subPicker(u.subgroup, v => save({ subgroup: v })),
        !u.fixed.includes('group') && btn('Сменить группу', () => { const d = sheet('Группа', groupPicker(async g => { d.close(); await save({ grp: g }); })); }))
        : groupPicker(async g => { await api('PATCH', '/me', { grp: g }); me = await get('/me'); return go('today', {}, true); }),
      cfg.account && max.inMax && !u.account && !u.demo && btn('Привязать учётку ВятГУ', () => go('link')),
      u.fixed.includes('name') ? h('p', {}, h('span', { class: 'soft small block' }, 'Имя из учётки ВятГУ'), u.name) : h('form', { class: 'stack', onsubmit: act(() => save({ name: name.value }).then(() => toast('Сохранено'))) },
        h('label', {}, 'Как вас видят в очереди', name), h('button', { class: 'btn' }, 'Сохранить имя')),
      u.role === 'teacher' ? h('p', {}, u.demo ? 'Преподаватель' : `Преподаватель, в расписании: ${u.person}`) : cfg.teacher && !u.demo && btn('Я преподаватель', () => {
        const code = h('input', { type: 'password', autocomplete: 'off' }), who = h('input', { placeholder: 'Иванова А.И.', maxlength: 80 });
        const d = sheet('Я преподаватель', h('label', {}, 'Фамилия и инициалы, как в расписании', who), h('label', {}, 'Ваш личный код от команды', code), h('p', { class: 'small soft' }, 'Темы можно ставить только на свои пары.'), btn('Подтвердить', act(async () => { await post('/me/teacher', { code: code.value, name: who.value }); d.close(); await refresh(); }), 'main'));
      }),
      u.admin && btn('Чаты групп', () => go('chats')),
      u.admin && !u.demo && btn('Тестовые роли', act(async () => { await signIn('test'); return go('today', {}, true); })),
      u.demo && max.inMax && cfg.max && btn('Вернуться к себе', act(async () => { await signIn('max', { init_data: max.initData() }); return go('today', {}, true); })),
      u.demo && btn('Позвать в эту демо-комнату', act(() => shareLink('Демо ВятГУру, заходи в мою комнату', u.room_link))),
      btn('Выйти', act(async () => { await post('/logout'); signOut(); return go('welcome', {}, true); })),
      btn('Удалить мои данные', () => ask('Удалить всё?', 'Материалы, ответы и записи в очереди исчезнут. Вернуть их нельзя.', 'Удалить', async () => { await api('DELETE', '/me'); signOut(); go('welcome', {}, true); }), 'quiet danger'));
  },
};
const seg = (label, options, value, onPick) => h('div', { class: 'seg', role: 'group', 'aria-label': label },
  options.map(([v, text]) => h('button', { type: 'button', 'aria-pressed': String(v === value), onclick: act(() => onPick(v)) }, text)));
const tabs = (...a) => { const el = seg(...a); el.className = 'tabs'; return el; };
const subPicker = (value, onPick) => h('div', { class: 'stack tight' }, h('span', { class: 'soft small' }, 'Моя подгруппа'),
  seg('Моя подгруппа', [[1, '1'], [2, '2'], [3, '3'], [0, 'Не делимся']], value, onPick));

const chat = chatsUi({ h, btn, ext, act, get, post, api, go, sheet, ask, toast, refresh, backBtn, me: () => me });
screens.chats = chat.screen;

// ---------- расписание ----------
let wholeGroup = false;
screens.today = {
  tab: 'today', poll: 10000,
  async load({ day }) {
    if (!me.grp) { queueMicrotask(() => go('profile', {}, true)); return null; }
    const [s, live, g, notes, groupChat] = await Promise.all([get('/schedule' + (day ? '?day=' + day : '')), get('/receptions'), get('/graph'), get('/notices'), get('/chat')]);
    return { s, live, notes, groupChat, gaps: g.nodes.filter(n => n.level === 'gap') };
  },
  view(data, args) {
    if (!data) return h('p', {}, 'Выбираем группу');
    const { s, live, gaps, notes, groupChat } = data, teacher = me.role === 'teacher';
    const unread = notes.filter(n => !n.read && n.created_at * 1000 > Date.now() - 14 * 864e5);
    const inside = s.today >= s.from && s.today <= s.to;
    const day = args.day && args.day >= s.from && args.day <= s.to ? args.day : inside ? s.today : s.from;
    const show = s.lessons.filter(x => wholeGroup || x.mine);
    const days = []; for (let d = s.from; d <= s.to; d = shift(d, 1)) days.push(d);
    const pickDay = d => go('today', { day: d }, true);
    const strip = h('div', { class: 'days' },
      s.prev && h('button', { type: 'button', 'aria-label': 'Предыдущие две недели', onclick: () => pickDay(s.prev) }, '‹'),
      days.map(d => h('button', { type: 'button', 'aria-pressed': String(d === day), class: (d === s.today ? 'now ' : '') + (show.some(x => x.date === d) ? '' : 'free'), onclick: () => pickDay(d), 'aria-label': human(d) },
        h('small', {}, WEEK[parse(d).getDay()]), h('b', {}, String(parse(d).getDate())))),
      s.next && h('button', { type: 'button', 'aria-label': 'Следующие две недели', onclick: () => pickDay(s.next) }, '›'));
    requestAnimationFrame(() => { const b = strip.querySelector('[aria-pressed=true]'); if (b) strip.scrollLeft = b.offsetLeft - strip.clientWidth / 2 + 22; });
    // Выбранный день и дальше подряд до конца периода: завтрашние пары видны без лишних нажатий.
    const list = days.filter(d => d === day || (d > day && show.some(x => x.date === d))).map(d => {
      const lessons = show.filter(x => x.date === d), name = DAY[parse(d).getDay()];
      return [h('h2', { class: 'date' }, h('b', {}, d === s.today ? 'Сегодня' : d === shift(s.today, 1) ? 'Завтра' : name[0].toUpperCase() + name.slice(1)), `, ${human(d)}`),
        lessons.length ? h('div', { class: 'lessons' }, lessons.map(x => lesson(x, d === s.today, s.moodle))) : h('p', {}, 'Пар нет')];
    });
    return [
      h('header', { class: 'top' }, me.groups.length > 1
        ? h('h1', { class: 'grow' }, h('select', { class: 'pick', 'aria-label': 'Группа', onchange: act(async e => { await api('PATCH', '/me', { grp: e.target.value }); me = await get('/me'); await refresh(); }) },
          me.groups.map(g => h('option', { value: g, selected: g === s.group }, g.split('-').slice(0, 2).join('-')))))
        : h('h1', { class: 'grow' }, s.group.split('-').slice(0, 2).join('-')),
        btn('Поделиться', act(() => shareLink(`Расписание ${s.group}${me.subgroup ? `, подгруппа ${me.subgroup}` : ''}`, me.group_link)), 'quiet'),
        btn('Профиль', () => go('profile'), 'quiet')),
      chat.button(groupChat),
      live.length > 0 && h('section', {}, live.map(r => h('button', { type: 'button', class: 'alert', onclick: () => go('reception', { code: r.code }) },
        h('span', { class: 'grow' }, h('strong', {}, `${r.teacher} принимает до ${clock(r.until_at)}`), h('span', { class: 'small' }, `${r.subject}, ${r.room}`)),
        h('span', { class: 'small' }, r.joined ? 'вы записаны' : `в очереди ${r.waiting}`)))),
      !teacher && unread.length > 0 && h('section', { class: 'list' }, inbox(unread)),
      !teacher && notes.length > unread.length && h('button', { type: 'button', class: 'link', onclick: () => go('notices') }, 'Прошлые объявления'),
      teacher && btn('Написать группе', () => go('notices'), 'wide'),
      gaps.length > 0 && h('button', { type: 'button', class: 'todo', onclick: () => go('graph') }, h('span', {}, 'Повторить: '), gaps.map(g => g.title).join(', ')),
      strip,
      h('div', { class: 'row between' }, tabs('Чьё расписание', [[false, !teacher && me.subgroup ? `${me.subgroup} подгруппа` : 'Мои пары'], [true, 'Вся группа']], wholeGroup, v => { wholeGroup = v; return refresh(); }),
        !teacher && Object.keys(s.subgroups).length > 0 && btn('Настроить', () => subjectSubs(s.subgroups), 'quiet', { 'aria-label': 'Подгруппы по предметам' })),
      list,
      h('p', { class: 'small soft gap' }, ext('Расписание на сайте ВятГУ', s.source), `, обновлено ${new Date(s.updated_at * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' })}`),
    ];
  },
};
function lesson(x, today, moodle) {
  const t = mskMinutes(), now = today && t >= mins(x.start) && t < mins(x.end);
  return h('button', { type: 'button', class: 'lesson' + (now ? ' now' : ''), onclick: act(() => lessonSheet(x, moodle)) },
    h('span', { class: 'time' }, h('span', {}, x.start), h('small', {}, x.end)),
    h('span', { class: 'grow' }, h('span', {}, x.subject), x.topic && h('span', { class: 'topic' }, x.topic.title),
      h('span', { class: 'soft small' }, [x.kind, x.sub && `подгруппа ${x.sub}`, x.teacher].filter(Boolean).join(', '))),
    h('span', { class: 'room' }, x.room));
}
let dir;
const directory = async () => (dir ||= await get('/directory'));
/** Преподаватель ставит тему, в начале пары она появится на графе у всей группы. */
function topicForm(x, moodle, done) {
  const title = h('input', { value: x.topic?.title || '', maxlength: 120, placeholder: 'Впишите или выберите ниже' });
  const list = h('div');
  get('/topics/choices?subject=' + encodeURIComponent(x.subject)).then(({ source, items }) => {
    if (!items.length) return;
    list.append(h('p', { class: 'small soft' }, source === 'demo' ? 'Темы курса в Moodle (пример)' : 'Темы курса в Moodle'),
      h('div', { class: 'list scroll choices' }, items.map(t => h('button', { type: 'button', class: 'item', onclick: () => { title.value = t.title; mark(); } },
        h('span', { class: 'grow' }, t.title), t.used && h('span', { class: 'soft small' }, 'уже стоит')))));
    mark();
  }).catch(e => list.replaceChildren(h('p', { class: 'small soft' }, e.message)));
  const mark = () => list.querySelectorAll('.item').forEach(b => b.setAttribute('aria-pressed', String(b.firstChild.textContent === title.value.trim())));
  title.addEventListener('input', mark);
  const save = at_once => act(async () => {
    if (at_once && !title.value.trim()) { title.focus(); throw new ApiError(400, 'Впишите тему'); }
    await post('/topics', { day: x.date, start: x.start, subject: x.subject, sub: x.sub, title: title.value, at_once });
    done(); await refresh();
    toast(!title.value.trim() ? 'Тема убрана' : at_once ? 'Тема на графе у группы' : 'Тема сохранена');
  });
  const open = x.topic && x.topic.start_at * 1000 <= Date.now();
  return h('form', { class: 'stack', onsubmit: save(false) }, h('label', {}, 'Тема занятия', title), list,
    h('p', { class: 'small soft' }, open ? 'Тема уже на графе у группы.' : `Появится на графе у группы ${human(x.date)} в ${x.start}.`,
      moodle && !x.topic && x.kind.toLowerCase() === 'лекция' && ' Если оставить пустой, возьмём из Moodle.'),
    h('div', { class: 'row wrap' }, h('button', { class: 'btn main' }, 'Сохранить'), !open && btn('Показать сейчас', save(true))));
}
async function lessonSheet(x, moodle) {
  const [d, g] = await Promise.all([directory(), get('/graph')]);
  const n = +x.room.split('-')[0], b = /^\d+-/.test(x.room) && d.buildings.find(v => v.n === n);
  const mine = g.nodes.filter(m => m.subject === x.subject);
  const box = sheet(x.subject,
    h('p', {}, [x.kind, `${x.start}–${x.end}`, x.teacher].filter(Boolean).join(', ')),
    x.room && h('p', {}, h('strong', {}, `Аудитория ${x.room}`), b && h('span', { class: 'soft' }, `. Корпус ${b.n}, ${b.address}`)),
    x.own ? topicForm(x, moodle, () => box.close()) : x.topic && h('p', {}, h('span', { class: 'soft' }, 'Тема: '), x.topic.title),
    mine.length ? [h('div', { class: 'list' }, mine.map(m => h('button', { type: 'button', class: 'item', onclick: () => { box.close(); go('material', { id: m.id }); } }, h('span', { class: 'grow' }, m.title), nodeTag(m)))),
      mine.some(m => !m.empty) && btn('Тест по предмету', act(async () => { box.close(); await startQuiz({ subject: x.subject }); }), 'main')]
      : h('p', { class: 'soft' }, 'По этому предмету пока нет материалов.'),
    btn('Добавить материал', () => { box.close(); go('add', { subject: x.subject }); }),
    btn(me.role === 'teacher' ? 'Начать приём' : 'Открыть очередь к преподавателю', () => { box.close(); go('newReception', { subject: x.subject, teacher: x.teacher, room: x.room, subgroup: x.sub }); }, 'quiet'));
}
function subjectSubs(sets) {
  const d = sheet('Подгруппы по предметам', h('p', { class: 'soft' }, 'На физкультуре и лабораторных деление бывает разным.'),
    Object.entries(sets).map(([subject, nums]) => h('label', {}, subject, h('select', { onchange: act(async e => {
      const v = e.target.value, subs = { ...me.subs };
      if (v === '') delete subs[subject]; else subs[subject] = +v;
      await api('PATCH', '/me', { subs }); me = await get('/me'); toast('Сохранено');
    }) }, [['', me.subgroup ? `Как обычно (${me.subgroup})` : 'Показывать все'], ...nums.map(n => [n, `Подгруппа ${n}`]), [0, 'Показывать все']].map(([v, t]) =>
      h('option', { value: v, selected: String(me.subs[subject] ?? '') === String(v) }, t))))));
  d.addEventListener('close', refresh);
}

// ---------- объявления ----------
const when = ts => new Date(ts * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' });
const size = n => n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} КБ` : `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} МБ`;
const attached = n => n.files.map(f => h('a', { class: 'file', href: f.url, download: f.name, onclick: e => { if (max.download(new URL(f.url, location.origin).href, f.name)) e.preventDefault(); } },
  h('span', {}, f.name), h('span', { class: 'soft small' }, size(f.size))));
const noticeRow = (n, note, button) => h('div', { class: 'item' }, h('div', { class: 'grow' }, h('p', { class: 'pre' }, n.text), attached(n), h('p', { class: 'soft small' }, note)), button);
const inbox = list => list.map(n => noticeRow(n, `${n.author}, ${when(n.created_at)}${n.to_name ? ', лично вам' : ''}`,
  !n.read && h('button', { type: 'button', class: 'icon yes', onclick: act(async () => { await post(`/notices/${n.id}/read`); await refresh(); }) }, 'Понятно')));
screens.notices = {
  load: async () => ({ people: me.role === 'teacher' ? await get('/notices/people') : null, list: await get('/notices') }),
  view({ people, list }) {
    const head = [backBtn(), h('h1', {}, 'Объявления'), h('p', { class: 'soft' }, me.grp)];
    if (!people) return h('div', { class: 'stack' }, head, list.length ? h('div', { class: 'list' }, inbox(list)) : h('p', {}, 'Пока ничего не писали.'));
    const text = h('textarea', { maxlength: 500, minlength: 3, required: true, class: 'short' });
    const files = h('input', { type: 'file', multiple: true });
    const subs = [...new Set(people.map(p => p.subgroup).filter(Boolean))].sort();
    const to = h('select', {}, h('option', { value: '' }, 'Вся группа'), subs.map(n => h('option', { value: 'sub' + n }, `Подгруппа ${n}`)),
      people.length > 0 && h('optgroup', { label: 'Лично' }, people.map(p => h('option', { value: p.id }, p.name))));
    return h('div', { class: 'stack' }, head,
      h('form', { class: 'stack', onsubmit: act(async () => {
        const sub = /^sub(\d)$/.exec(to.value), f = new FormData();
        f.append('text', text.value); f.append('subgroup', sub ? sub[1] : 0); f.append('to', sub ? '' : to.value);
        for (const x of files.files) f.append('attached', x);
        if (files.files.length) toast('Загружаю файлы');
        await api('POST', '/notices', f);
        await refresh(); toast('Отправлено');
      }) }, h('label', {}, 'Кому', to), h('label', {}, 'Текст', text),
      h('label', {}, 'Файлы', files, h('small', {}, `До 5 файлов, каждый до ${me.demo ? 2 : 20} МБ. Скачать их смогут только получатели.`)),
      h('p', { class: 'small soft' }, 'Студенты увидят объявление на экране «Сегодня». Уведомление на телефон не приходит.'), h('button', { class: 'btn main' }, 'Отправить')),
      list.length > 0 && [h('h2', {}, 'Отправленные'), h('div', { class: 'list' }, list.map(n => noticeRow(n,
        `${n.to_name || (n.subgroup ? `подгруппа ${n.subgroup}` : 'вся группа')}, ${when(n.created_at)}, прочитали: ${n.seen}`,
        h('button', { type: 'button', class: 'icon', onclick: () => ask('Удалить объявление?', n.files.length ? 'Студенты перестанут видеть его и файлы.' : 'Студенты перестанут его видеть.', 'Удалить', async () => { await api('DELETE', '/notices/' + n.id); await refresh(); }) }, 'Удалить'))))]);
  },
};

// ---------- граф ----------
const nodeTag = n => n.empty ? h('span', { class: 'tag l-none' }, 'нет конспекта') : tag(n.level);
let picked = null, pickedFor, known = null;
let withConcepts = store.get('concepts') === '1', onlySubject = '';
screens.graph = {
  tab: 'graph', poll: 5000, // тема, которую поставили на паре, появляется сама
  load: () => get('/graph'),
  view(g, args) {
    const fresh = known && g.nodes.filter(n => n.kind === 'lecture' && !known.has(n.id));
    known = new Set(g.nodes.map(n => n.id));
    if (fresh?.length) toast(`Новая тема: ${fresh.at(-1).title}`);
    if (pickedFor !== args) { pickedFor = args; picked = args.id ?? null; }
    if (!g.nodes.length) return h('div', { class: 'stack' }, h('h1', {}, 'Граф'),
      h('p', {}, 'Загрузите презентации и конспекты. Приложение само свяжет близкие темы и составит по ним тест.'),
      btn('Добавить материалы', () => go('add'), 'main'));
    const subjects = [...new Set(g.nodes.map(n => n.subject))];
    if (!subjects.includes(onlySubject)) onlySubject = '';
    const nodes = g.nodes.filter(n => !onlySubject || n.subject === onlySubject), ids = new Set(nodes.map(n => n.id));
    const shown = { nodes, links: g.links.filter(l => ids.has(l.a) && ids.has(l.b)), concepts: withConcepts ? g.concepts : [] };
    const canvas = h('canvas', { role: 'img', 'aria-label': `Граф: ${plural(nodes.length, 'материал', 'материала', 'материалов')}, ${plural(shown.links.length, 'связь', 'связи', 'связей')}. Список ниже` });
    const panel = h('div', { class: 'panel' });
    const view = drawGraph(canvas, shown, { selected: picked, onSelect: n => { picked = n?.id ?? null; details(n); if (n) panel.scrollIntoView({ block: 'nearest' }); } });
    const title = id => g.nodes.find(n => n.id === id)?.title;
    function details(n) {
      if (!n) {
        return panel.replaceChildren();
      }
      if (n.concept) {
        const c = g.concepts.find(x => 'c:' + x.name === n.id);
        return panel.replaceChildren(h('strong', { class: 'big' }, `«${c.name}»`), h('p', { class: 'soft small' }, 'Встречается в материалах'),
          h('div', { class: 'list' }, c.materials.map(id => h('button', { type: 'button', class: 'item', onclick: () => choose(id) }, title(id)))));
      }
      const near = g.links.filter(l => l.a === n.id || l.b === n.id);
      panel.replaceChildren(h('div', { class: 'row between' }, h('strong', { class: 'big' }, n.title), nodeTag(n)), h('p', { class: 'soft small' }, n.subject),
        h('div', { class: 'row wrap' }, btn('Открыть', () => go('material', { id: n.id }), 'main'), !n.empty && btn('Тест', act(() => startQuiz({ material_id: n.id })))),
        near.length ? h('div', { class: 'list' }, near.map(l => linkRow(l, n.id, title, choose))) : h('p', { class: 'soft' }, 'Связей пока нет. Они появятся, когда добавите близкие темы.'));
    }
    function choose(id) { picked = id; view.select(id); details(nodes.find(x => x.id === id) || g.nodes.find(x => x.id === id)); }
    details(nodes.find(n => n.id === picked) || (withConcepts && g.concepts.some(c => 'c:' + c.name === picked) ? { id: picked, concept: true } : null));
    return [
      h('header', { class: 'top' }, h('h1', {}, 'Граф'),
        h('select', { class: 'pick', 'aria-label': 'Предмет', onchange: e => { onlySubject = e.target.value; refresh(); } },
          [['', 'все предметы'], ...subjects.map(s => [s, s])].map(([v, t]) => h('option', { value: v, selected: v === onlySubject }, t))),
        h('span', { class: 'grow' }), btn('Добавить', () => go('add'), 'quiet')),
      h('div', { class: 'graph' }, canvas, h('div', { class: 'tools' },
        h('button', { type: 'button', 'aria-label': 'Крупнее', onclick: () => view.zoom(1.3) }, '+'),
        h('button', { type: 'button', 'aria-label': 'Мельче', onclick: () => view.zoom(1 / 1.3) }, '−'),
        h('button', { type: 'button', 'aria-label': 'Показать весь граф', onclick: view.reset }, '⤢'))),
      h('div', { class: 'legend small' }, ['gap', 'ok', 'strong', ''].map(l => h('span', {}, h('i', { class: 'dot l-' + (l || 'none') }), LEVEL[l])),
        nodes.some(n => n.empty) && h('span', {}, h('i', { class: 'dot hollow' }), 'нет конспекта'), nodes.some(n => n.live) && h('span', {}, h('i', { class: 'dot live' }), 'идёт сейчас')),
      panel,
      btn(onlySubject ? 'Тест по предмету' : 'Пройти тест', act(() => startQuiz(onlySubject ? { subject: onlySubject } : {})), 'main wide'),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: withConcepts, onchange: e => { withConcepts = e.target.checked; store.set('concepts', withConcepts ? '1' : '0'); refresh(); } }), 'Показать общие понятия'),
      subjects.filter(s => !onlySubject || s === onlySubject).map(s => [h('h2', {}, s),
        h('div', { class: 'list' }, nodes.filter(n => n.subject === s).map(n => h('button', { type: 'button', class: 'item', onclick: () => go('material', { id: n.id }) }, h('span', { class: 'grow' }, n.title), nodeTag(n))))]),
    ];
  },
};
function linkRow(l, from, title, onOpen) {
  const to = l.a === from ? l.b : l.a;
  const mark = v => act(async () => { await post('/links', { a: l.a, b: l.b, mark: v }); toast(v > 0 ? 'Связь подтверждена' : 'Связь скрыта'); await refresh(); });
  return h('div', { class: 'item' }, h('div', { class: 'grow' },
    h('button', { type: 'button', class: 'link', onclick: () => onOpen(to) }, title(to)),
    h('div', { class: 'soft small' }, [{ manual: 'ссылка из конспекта', confirmed: 'подтверждено вами', course: 'соседняя лекция' }[l.kind], l.why.length > 0 && `общее: ${l.why.join(', ')}`].filter(Boolean).join(', '))),
  l.kind === 'auto' && [h('button', { type: 'button', class: 'icon yes', 'aria-label': 'Связь верная', onclick: mark(1) }, 'Верно'),
    h('button', { type: 'button', class: 'icon', 'aria-label': 'Скрыть связь', onclick: mark(-1) }, 'Скрыть')]);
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
      const files = h('input', { type: 'file', multiple: true, required: true, accept: '.md,.txt,.pptx,.pdf,.docx' });
      const title = h('input', { maxlength: 120, required: true }), body = h('textarea', { minlength: 40, required: true, placeholder: 'Матрица — это прямоугольная таблица чисел…' });
      const check = () => { if (!input.value.trim()) { input.focus(); throw new ApiError(400, 'Укажите предмет'); } return input.value.trim(); };
      box.append(field,
        h('form', { class: 'stack', onsubmit: act(async () => {
          const f = new FormData(); f.append('subject', check());
          for (const x of files.files) f.append('files', x);
          toast('Загружаю и ищу связи');
          const r = await api('POST', '/materials/upload', f);
          if (r.errors.length) sheet('Не всё загрузилось', r.errors.map(e => h('p', {}, h('strong', {}, e.name), ': ' + e.error)));
          if (r.added.length) { onlySubject = ''; await go('graph', { id: r.added[0] }, true); }
        }) }, h('h2', {}, 'Файлы'), h('p', { class: 'soft small' }, 'Презентации, документы и заметки Obsidian: pptx, pdf, docx, md, txt. Можно сразу несколько.'), files, h('button', { class: 'btn main' }, 'Загрузить')),
        h('form', { class: 'stack', onsubmit: act(async () => {
          const r = await post('/materials', { subject: check(), title: title.value, body: body.value });
          onlySubject = ''; await go('graph', { id: r.id }, true);
        }) }, h('h2', {}, 'Свой конспект'), h('label', {}, 'Тема', title), h('label', {}, 'Текст', body, h('small', {}, 'Определения вида «Термин — это…» превращаются в вопросы теста. [[Тема]] создаёт ссылку.')), h('button', { class: 'btn' }, 'Сохранить')),
        h('p', { class: 'small soft' }, 'Материалы видите только вы, пока сами не поделитесь ссылкой. Чужие лекции добавляйте с согласия автора.', cfg.llm && ' Вопросы по тексту составляет подключённая нейросеть.'));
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
screens.material = {
  tab: 'graph',
  load: async ({ id }) => ({ m: await get('/materials/' + id), g: await get('/graph') }),
  view({ m, g }) {
    const node = g.nodes.find(n => n.id === m.id), near = g.links.filter(l => l.a === m.id || l.b === m.id);
    const title = id => g.nodes.find(n => n.id === id)?.title;
    const wiki = name => { const n = g.nodes.find(x => x.title.toLowerCase() === name.split('/').pop().toLowerCase()); n ? go('material', { id: n.id }) : toast('Такого материала пока нет'); };
    return [backBtn(), h('div', { class: 'row between' }, h('h1', {}, m.title), node ? nodeTag(node) : null), h('p', { class: 'soft' }, m.subject + (m.mine ? '' : ', вам поделились')),
      h('div', { class: 'row wrap gap' }, m.body && btn('Тест по теме', act(() => startQuiz({ material_id: m.id })), 'main'), btn('На графе', () => { onlySubject = ''; go('graph', { id: m.id }); }),
        m.body && btn('Поделиться', act(() => shareLink(`Материал «${m.title}», ${m.subject}`, m.link)))),
      near.length > 0 && [h('h2', {}, 'Связанные темы'), h('div', { class: 'list' }, near.map(l => linkRow(l, m.id, title, id => go('material', { id }))))],
      h('h2', {}, 'Конспект'), m.body ? h('article', { class: 'answer' }, render(m.body, wiki)) : h('p', {}, 'Пока пусто. Запишите главное или загрузите презентацию: по тексту найдутся связи и соберётся тест.'),
      h('div', { class: 'row wrap gap' }, m.mine && [btn(m.body ? 'Изменить' : 'Написать', () => go('edit', { id: m.id }), m.body ? '' : 'main'), fileButton(m)],
        btn(m.mine ? 'Удалить' : 'Убрать из графа', () => ask('Удалить материал?', m.mine ? 'Он исчезнет и у тех, с кем вы поделились.' : 'У автора он останется.', 'Удалить', async () => { await api('DELETE', '/materials/' + m.id); go('graph', {}, true); }), 'quiet danger'))];
  },
};
/** Дописывает текст файла в конец конспекта. */
function fileButton(m) {
  const files = h('input', { type: 'file', multiple: true, hidden: true, accept: '.md,.txt,.pptx,.pdf,.docx', onchange: act(async () => {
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
    return h('form', { class: 'stack', onsubmit: act(async () => { await api('PATCH', '/materials/' + m.id, { subject: subject.value, title: title.value, body: body.value }); toast('Сохранено'); back(); }) },
      backBtn(), h('h1', {}, 'Изменить'), h('label', {}, 'Предмет', subject), h('label', {}, 'Тема', title), h('label', {}, 'Текст', body), h('button', { class: 'btn main' }, 'Сохранить'));
  },
};
screens.shared = {
  load: ({ code }) => get('/shared/' + code),
  view(m, { code }) {
    return h('div', { class: 'stack' }, h('h1', {}, m.title), h('p', { class: 'soft' }, `${m.subject}. Поделился: ${m.owner}`), h('article', { class: 'answer' }, render(m.body, () => {}), h('p', { class: 'soft' }, '…')),
      btn('Добавить в мой граф', act(async () => { const r = await post('/shared/' + code); onlySubject = ''; await go('graph', { id: r.id }, true); }), 'main'), btn('На главную', () => go('today', {}, true), 'quiet'));
  },
};

// ---------- тест ----------
let quiz;
async function startQuiz(what) {
  quiz = { ...await post('/quiz', what), n: 0, results: [], what };
  return go('quiz');
}
screens.quiz = {
  view() {
    if (!quiz) return h('div', { class: 'stack' }, h('h1', {}, 'Тест не начат'), btn('К графу', () => go('graph', {}, true), 'main'));
    if (quiz.n >= quiz.items.length) return quizResult();
    const q = quiz.items[quiz.n], after = h('div', { class: 'stack', role: 'status' });
    const options = q.options.map((text, i) => h('button', { type: 'button', class: 'option', onclick: act(async () => {
      if (after.childElementCount) return;
      const r = await post(`/quiz/${quiz.id}/answer`, { n: quiz.n, choice: i });
      options.forEach((o, k) => { o.setAttribute('aria-disabled', 'true'); if (k === r.right) o.classList.add('right'); else if (k === i) o.classList.add('wrong'); });
      max.buzz(r.ok ? 'success' : 'error');
      quiz.results[quiz.n] = { ok: r.ok, id: q.material_id, title: q.title, level: r.level };
      after.append(h('strong', {}, r.ok ? 'Верно' : 'Неверно'), h('p', {}, r.quote),
        btn(quiz.n + 1 < quiz.items.length ? 'Дальше' : 'Итог', () => { quiz.n++; show(); }, 'main'));
      after.scrollIntoView({ block: 'nearest' });
    }) }, text));
    return h('div', { class: 'stack' }, h('div', { class: 'row between' }, backBtn('Выйти'), h('span', { class: 'soft' }, `${quiz.n + 1} из ${quiz.items.length}`)),
      h('p', { class: 'soft small' }, q.title), h('p', { class: 'question' }, q.q), h('div', { class: 'options' }, options), after);
  },
};
function quizResult() {
  const good = quiz.results.filter(r => r.ok).length;
  const topics = [...new Map(quiz.results.map(r => [r.id, r])).values()], gaps = topics.filter(t => t.level === 'gap');
  return h('div', { class: 'stack' }, h('h1', { class: 'score' }, `${good} из ${quiz.items.length}`), h('p', {}, gaps.length ? `Повторить: ${gaps.map(t => t.title).join(', ')}.` : 'Пробелов не нашлось.'),
    h('div', { class: 'list' }, topics.map(t => h('button', { type: 'button', class: 'item', onclick: () => go('material', { id: t.id }) }, h('span', { class: 'grow' }, t.title), tag(t.level)))),
    btn('Показать на графе', () => { onlySubject = ''; go('graph', { id: gaps[0]?.id }, true); }, 'main'), btn('Ещё раз', act(() => startQuiz(quiz.what))));
}

// ---------- «Принимаю сейчас» ----------
screens.receptions = {
  tab: 'receptions', poll: 3000,
  load: () => get('/receptions'),
  view(list) {
    return [h('header', { class: 'top' }, h('h1', { class: 'grow' }, 'Кто принимает')),
      list.length ? h('div', { class: 'list' }, list.map(r => h('button', { type: 'button', class: 'item', onclick: () => go('reception', { code: r.code }) },
        h('span', { class: 'grow' }, h('strong', { class: 'block' }, r.teacher), h('span', { class: 'block' }, r.subject), h('span', { class: 'soft small' }, [r.room, `до ${clock(r.until_at)}`, r.subgroup && `подгруппа ${r.subgroup}`].filter(Boolean).join(', '))),
        h('span', { class: 'soft small' }, r.joined ? 'вы записаны' : `в очереди ${r.waiting}`))))
        : h('p', {}, 'Сейчас никто не принимает.'),
      btn(me.role === 'teacher' ? 'Начать приём' : 'Открыть очередь к преподавателю', () => go('newReception'), 'main wide'),
      h('h2', {}, 'Как определяется порядок'),
      h('p', {}, 'Время записи не влияет: когда список закрыт, порядок решает жребий. Первыми идут те, кого не успели принять в прошлый раз. Результат можно пересчитать на своём телефоне.')];
  },
};
screens.newReception = {
  load: directory,
  view(_, a) {
    const f = { teacher: h('input', { value: a.teacher || (me.role === 'teacher' ? me.name : ''), required: true, maxlength: 80 }), room: h('input', { value: a.room || '', required: true, maxlength: 60, placeholder: '1-109' }) };
    let minutes = 90, subgroup = a.subgroup || 0;
    const time = h('div'), sub = h('div');
    const paint = () => {
      time.replaceChildren(seg('Сколько принимаете', [[45, '45 мин'], [90, '1,5 часа'], [180, '3 часа']], minutes, v => { minutes = v; paint(); }));
      sub.replaceChildren(seg('Для кого', [[0, 'Вся группа'], [1, '1'], [2, '2'], [3, '3']], subgroup, v => { subgroup = v; paint(); }));
    };
    paint();
    const box = h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Открыть приём'), me.role !== 'teacher' && h('p', {}, 'Очередь увидит вся группа с пометкой, что её открыл студент со слов преподавателя.'));
    subjectInput(a.subject).then(({ input, field }) => box.append(h('form', { class: 'stack', onsubmit: act(async () => {
      const r = await post('/receptions', { teacher: f.teacher.value, subject: input.value, room: f.room.value, minutes, subgroup });
      await go('reception', { code: r.code }, true);
    }) }, h('label', {}, 'Кто принимает', f.teacher), field, h('label', {}, 'Аудитория', f.room),
    h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Сколько'), time), h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Подгруппа'), sub), h('button', { class: 'btn main' }, 'Открыть запись'))));
    return box;
  },
};
screens.reception = {
  tab: 'receptions', poll: 3000,
  load: async ({ code }) => ({ r: await get('/receptions/' + code), d: await directory() }),
  view({ r, d }) {
    const act1 = name => act(async () => { await post(`/receptions/${r.code}/${name}`); await refresh(); });
    const mine = r.entries.find(e => e.me), now = r.entries.find(e => e.state === 'now'), wait = r.entries.filter(e => e.state === 'waiting');
    const n = +r.room.split('-')[0], b = /^\d+-/.test(r.room) && d.buildings.find(v => v.n === n);
    const place = mine ? wait.indexOf(mine) + 1 : 0;
    const big = (a, c) => h('div', { class: 'place' + (mine?.state === 'now' && r.state === 'live' ? ' go' : ''), role: 'status' }, h('div', { class: 'num' }, a), h('div', {}, c));
    const status = r.state === 'done' ? big('Приём закончен', 'Кого не успели принять, в следующий раз пойдут первыми.')
      : r.state === 'signup' ? big(plural(r.entries.length, 'человек', 'человека', 'человек'), mine ? 'Записались, вы тоже. Порядок решит жребий.' : 'Записались. Порядок решит жребий, спешить не нужно.')
        : r.state === 'closed' ? big('Список закрыт', 'Преподаватель проводит жребий.')
          : mine?.state === 'now' ? big('Ваша очередь', 'Заходите. Когда закончите, нажмите кнопку ниже.')
            : place ? big(place === 1 ? 'Вы следующий' : `Перед вами ${place - 1 + (now ? 1 : 0)}`, now ? `Сейчас отвечает: ${now.name}` : '')
              : big(now ? now.name : 'Очередь пуста', now ? 'Сейчас отвечает' : 'Можно записаться');
    const work = h('input', { maxlength: 80, placeholder: 'Лабораторная 3', 'aria-label': 'Что сдаёте' });
    const number = h('input', { inputmode: 'numeric', pattern: '[0-9]{1,18}', required: true, placeholder: 'Например, 2612', 'aria-label': 'Число' });
    const why = e => [e.unknown ? 'без учётки ВятГУ' : '', e.prio ? 'не успели в прошлый раз' : '', { 1: 'записался после жребия', 2: 'уступил место', 3: 'не подошёл' }[e.late], e.work].filter(Boolean).join(', ');
    return [backBtn(), h('h1', {}, r.teacher), h('p', {}, r.subject), h('p', { class: 'soft' }, `Аудитория ${r.room}${b ? `, ${b.address}` : ''}. До ${clock(r.until_at)}. ${r.grp}${r.subgroup ? `, подгруппа ${r.subgroup}` : ''}`),
      !r.by_teacher && h('p', { class: 'small soft' }, 'Очередь открыл студент со слов преподавателя.'), status,
      // действия студента
      !mine && !(r.host && r.by_teacher) && ['signup', 'live'].includes(r.state) && h('form', { class: 'stack', onsubmit: act(async () => { await post(`/receptions/${r.code}/join`, { work: work.value }); work.blur(); await refresh(); }) },
        h('label', {}, 'Что сдаёте', work), h('button', { class: 'btn main' }, r.state === 'live' ? 'Встать в конец очереди' : 'Записаться')),
      mine?.state === 'now' && btn('Я закончил', act1('finished'), 'main wide'),
      mine && r.state === 'live' && mine.state !== 'done' && btn('Уступить и уйти в конец', act1('yield'), 'wide'),
      mine && ['signup', 'live'].includes(r.state) && mine.state === 'waiting' && btn('Выйти из очереди', act1('leave'), 'quiet'),
      // действия того, кто открыл приём
      r.host && r.state !== 'done' && h('section', { class: 'stack' }, h('h2', {}, 'Управление'),
        r.state === 'signup' && btn('Закрыть запись', act1('close'), 'main'),
        r.state === 'closed' && h('form', { class: 'stack', onsubmit: act(async () => { await post(`/receptions/${r.code}/draw/number`, { number: number.value }); number.blur(); await refresh(); }) },
          h('label', {}, 'Попросите кого-нибудь назвать число', number), h('button', { class: 'btn main' }, 'Провести жребий')),
        r.state === 'live' && now && [btn('Принято, следующий', act1('finished'), 'main'), btn('Не подошёл, в конец', act1('skip'))],
        btn('Завершить приём', () => ask('Завершить приём?', 'Кто не успел, в следующий раз пойдёт первым.', 'Завершить', async () => { await post(`/receptions/${r.code}/end`); await refresh(); }), 'quiet')),
      r.state !== 'done' && btn('Позвать группу', act(() => shareLink(`${r.teacher} принимает: ${r.subject}, ауд. ${r.room}, до ${clock(r.until_at)}`, r.link)), 'wide'),
      h('h2', {}, r.number ? 'Очередь' : 'Записались, по алфавиту'),
      h('div', { class: 'list' }, r.entries.map(e => h('div', { class: 'item' + (e.state === 'done' ? ' isdone' : '') + (e.state === 'now' ? ' isnow' : '') },
        r.number && h('span', { class: 'n' }, e.state === 'done' ? '✓' : e.state === 'now' ? '' : String(wait.indexOf(e) + 1)),
        h('span', { class: 'grow' }, h('span', { class: 'title' }, e.name + (e.me ? ' (вы)' : '')), h('span', { class: 'soft small block' }, why(e)))))),
      h('details', { class: 'folds gap' }, h('summary', {}, 'Проверить жребий'), h('div', { class: 'stack small' },
        h('p', {}, 'Секрет загадан до записи. Его отпечаток виден с самого начала:'), h('code', { class: 'hash' }, r.commitment),
        r.number ? [h('p', {}, `Названное число: ${r.number}. Раскрытый секрет:`), h('code', { class: 'hash' }, r.secret), btn('Пересчитать порядок', act(() => verify(r)))]
          : h('p', { class: 'soft' }, 'После жребия секрет раскроется, и порядок можно будет пересчитать.')))];
  },
};
const sha = async s => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))].map(b => p2(b.toString(16))).join('');
async function verify(r) {
  if (!crypto.subtle) throw new ApiError(0, 'Проверка работает только по HTTPS');
  const list = await Promise.all(r.entries.filter(e => e.drawn_pos).map(async e => ({ ...e, hash: await sha(`${r.secret}|${r.number}|${e.ticket}`) })));
  const sorted = [...list].sort((a, b) => b.prio - a.prio || (a.hash < b.hash ? -1 : 1));
  const ok = await sha(r.secret) === r.commitment && sorted.every((e, i) => e.drawn_pos === i + 1);
  sheet(ok ? 'Порядок верный' : 'Порядок не сошёлся', h('p', {}, 'SHA-256 от «секрет|число|номер записи», по возрастанию. Сначала те, кого не приняли в прошлый раз.'),
    h('ol', { class: 'small' }, sorted.map(e => h('li', {}, e.name, h('code', { class: 'hash' }, `${e.ticket} → ${e.hash.slice(0, 16)}…`)))));
}

// ---------- справочник ----------
screens.directory = {
  tab: 'directory',
  load: directory,
  view(d) {
    const out = h('div');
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
      h('p', {}, `Корпус ${f.building}${b ? `, ${b.address}` : ''}${f.room ? `, каб. ${f.room}` : ''}`), h('p', { class: 'row wrap gap' }, f.phone.split(/,\s*/).map(phone)),
      h('p', {}, f.email.map((m, i) => [i ? ', ' : '', h('a', { href: 'mailto:' + m }, m)])))); };
    const paint = q => {
      const words = norm(q).split(/\s+/).filter(Boolean).map(w => w.length > 5 ? w.slice(0, -2) : w), hit = (...s) => words.every(w => norm(s.join(' ')).includes(w));
      const H = d.help.filter(x => hit(x.q, x.where, x.how)), F = d.faculties.filter(x => hit(x.name, x.institute, 'деканат факультет')), Z = d.forms.filter(x => hit(x.name)), B = d.buildings.filter(x => hit(`корпус ${x.n}`, x.address));
      const part = (title, items, view) => items.length > 0 && [h('h2', {}, title), h('div', { class: 'folds' }, items.map(view))];
      const all = [part('Что нужно сделать', H, help), part('Факультеты и институты', F, faculty),
        q ? part('Бланки заявлений', Z, form) : [h('h2', {}, 'Заявления'), h('p', {}, 'В личном кабинете откройте раздел «Документы»: там шаблоны, которые подают онлайн.'), ext('Открыть шаблоны в кабинете', d.cabinet, 'btn main wide'),
          h('details', {}, h('summary', {}, `Бланки на сайте ВятГУ (${Z.length})`), h('div', { class: 'list' }, Z.map(form)))],
        q ? part('Корпуса', B, buildingRow) : h('details', {}, h('summary', {}, `Адреса корпусов (${B.length})`), h('div', { class: 'list' }, B.map(buildingRow)))].filter(Boolean);
      out.replaceChildren(...all.flat(9).filter(Boolean));
      if (!out.childElementCount) out.replaceChildren(h('div', { class: 'stack' }, h('p', {}, 'Такого в справочнике нет. Спросите в отделе координации работы со студентами:'), h('p', {}, phone(d.okr.phone), `, корпус ${d.okr.building}, ${d.okr.room}`)));
    };
    const buildingRow = b => h('div', { class: 'item' }, h('span', { class: 'n' }, String(b.n)), h('span', { class: 'grow' }, b.address), phone(b.phone));
    paint('');
    return [h('h1', {}, 'Справка'), h('input', { type: 'search', class: 'find', placeholder: 'Поиск: справка, деканат, корпус 3', 'aria-label': 'Поиск по справочнику', oninput: e => paint(e.target.value.trim()) }), out,
      h('p', { class: 'small soft' }, `Данные с сайта ВятГУ на ${human(d.checked)}: `, ext('контакты', d.sources.contacts), ', ', ext('бланки', d.sources.forms), '. Перед визитом позвоните: кабинеты меняются.')];
  },
};
/** «742-510» это внутренний вид номера 74-25-10 с кодом Кирова. */
const tel = p => { const n = p.replace(/\D/g, '').replace(/^8?8332/, ''); return '8332' + n; };

// ---------- запуск ----------
const ICON = {
  today: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4', graph: 'M6 7a2 2 0 1 0 0-.1M18 9a2 2 0 1 0 0-.1M10 18a2 2 0 1 0 0-.1M8 7.500l8 1M7 9l2 7M17 11l-5 6',
  receptions: 'M8 8a3 3 0 1 0 0-.1M2.500 20c0-4 2-6 5.500-6s5.500 2 5.500 6M17 7v6l3 2', directory: 'M5 4h12l2 2v14H5zM9 9h6M9 13h6M9 17h3',
};
$('#nav').append(...[['today', 'Сегодня'], ['graph', 'Граф'], ['receptions', 'Приём'], ['directory', 'Справка']].map(([tab, text]) => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); path.setAttribute('d', ICON[tab]); svg.append(path);
  return h('button', { type: 'button', 'data-tab': tab, onclick: () => go(tab, {}, true) }, svg, text);
}));

(async () => {
  await max.boot();
  start = max.startParam();
  try {
    cfg = await get('/config');
    // на устройстве сменили профиль MAX: прежний вход чужой
    if (token && max.userId() && store.get('max') !== max.userId()) signOut();
    if (token) me = await get('/me').catch(e => { if (e.status === 401) return null; throw e; });
    const room = /^demo_.{12}/.exec(start)?.[0];
    const code = new URLSearchParams(location.hash.slice(1)).get('demo');
    if (code) history.replaceState(history.state, '', location.pathname + location.search); // код не остаётся в адресе
    if (code && cfg.demo && !me?.demo) await signIn('demo', { code }).catch(e => toast(e.message, true));
    if (room && cfg.demo && (!me || (me.demo && me.room !== room))) await signIn('demo', { room }).catch(e => toast(e.message, true));
    if (!me && max.inMax && cfg.max) await signIn('max', { init_data: max.initData() }).catch(e => toast(e.message, true));
  } catch (e) {
    root.replaceChildren(h('div', { class: 'stack' }, h('h1', {}, 'Не получилось открыть'), h('p', {}, e.message), btn('Повторить', () => location.reload(), 'main')));
    return;
  }
  if (!me) return go('welcome', {}, true);
  if (max.inMax && cfg.account && !me.account && !me.demo && me.role === 'student' && store.get('asked') !== max.userId()) {
    store.set('asked', max.userId());
    return go('link', {}, true);
  }
  if (start || !history.state || ['welcome', 'link'].includes(history.state.name)) return enter();
  return show();
})();
