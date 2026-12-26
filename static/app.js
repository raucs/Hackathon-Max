import * as max from './max.js';
import { drawGraph } from './graph.js';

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
const LEVEL = { gap: 'Пробел', ok: 'Почти', strong: 'Знаю', '': 'Не проверено' };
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

function signOut() { token = null; me = null; store.set('token', null); store.set('other', null); }
async function signIn(path, body) {
  const r = await post('/login/' + path, body);
  token = r.token; store.set('token', token);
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
  if (screen.poll) timer = setTimeout(() => poll(run), 3000);
}
function chrome(run) {
  const tab = run.screen.tab, nav = $('#nav'), demo = $('#demo');
  nav.hidden = !tab || !me;
  nav.querySelectorAll('button').forEach(b => b.dataset.tab === tab ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  max.backButton((history.state?.depth || 0) > 0, back);
  demo.hidden = !me?.demo;
  if (me?.demo) demo.replaceChildren('Демо: люди и заметки вымышлены. ',
    h('button', { type: 'button', onclick: act(switchRole) }, me.role === 'teacher' ? 'Стать студентом' : 'Стать преподавателем'));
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
  timer = setTimeout(() => poll(run), 3000);
}
const refresh = async () => { const y = scrollY; await show(); scrollTo(0, y); };
const backBtn = (text = 'Назад') => h('button', { type: 'button', class: 'back', onclick: back }, '← ' + text);

async function switchRole() {
  const role = me.role === 'teacher' ? 'student' : 'teacher', other = store.get('other'), was = token;
  if (other) { token = other; store.set('token', token); me = await get('/me'); } else {
    await signIn('demo', { role, room: me.room });
  }
  store.set('other', was);
  return refresh();
}

// ---------- вход ----------
const screens = {};
screens.welcome = {
  view() {
    const login = h('input', { name: 'login', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', required: true, placeholder: 'stud000000' });
    const password = h('input', { name: 'password', type: 'password', autocomplete: 'current-password', required: true });
    return h('div', { class: 'stack welcome' },
      h('img', { src: '/static/icon.svg', alt: '', width: 88, height: 88 }),
      h('h1', {}, 'ВятГУру'),
      h('p', { class: 'lead' }, 'Видно, как связаны твои темы, где пробелы и кто из преподавателей принимает прямо сейчас.'),
      cfg.account && h('form', { class: 'stack card', onsubmit: act(async () => {
        await signIn('account', { login: login.value, password: password.value, init_data: max.initData() });
        password.value = '';
        return enter();
      }) },
      h('h2', {}, 'Цифровой аккаунт ВятГУ'),
      h('label', {}, 'Логин', login), h('label', {}, 'Пароль', password),
      h('button', { class: 'btn main wide' }, 'Войти'),
      h('p', { class: 'small soft' }, 'Пилотный вход: работает для аккаунтов, которые подключила команда. Пароль сверяется на нашем сервере и никуда не передаётся.')),
      !cfg.account && h('p', { class: 'card' }, 'Вход по цифровому аккаунту ВятГУ скоро подключим. Пока всё можно попробовать в демо.'),
      cfg.demo && btn('Попробовать демо', act(async () => { await signIn('demo', { room: '' }); return enter(); }), cfg.account ? 'wide' : 'main wide'),
      h('p', { class: 'small soft' }, 'Студенческий проект, не официальный сервис ВятГУ.'));
  },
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
      u.grp ? h('div', { class: 'card stack' }, h('div', {}, h('span', { class: 'soft small' }, 'Группа'), h('div', { class: 'big' }, u.grp)),
        subPicker(u.subgroup, v => save({ subgroup: v })),
        btn('Сменить группу', () => { const d = sheet('Группа', groupPicker(async g => { d.close(); await save({ grp: g }); })); }))
        : groupPicker(async g => { await api('PATCH', '/me', { grp: g }); me = await get('/me'); return go('today', {}, true); }),
      h('form', { class: 'card stack', onsubmit: act(() => save({ name: name.value }).then(() => toast('Сохранено'))) },
        h('label', {}, 'Как вас видят в очереди', name), h('button', { class: 'btn' }, 'Сохранить имя')),
      u.role === 'teacher' ? h('p', { class: 'card' }, 'Роль: преподаватель') : cfg.teacher && btn('Я преподаватель', () => {
        const code = h('input', { type: 'password', autocomplete: 'off', 'aria-label': 'Код преподавателя' });
        const d = sheet('Код преподавателя', code, btn('Подтвердить', act(async () => { await post('/me/teacher', { code: code.value }); d.close(); await refresh(); }), 'main'));
      }),
      u.demo && btn('Позвать в эту демо-комнату', act(() => shareLink('Демо ВятГУру, заходи в мою комнату', u.room_link))),
      btn('Выйти', act(async () => { await post('/logout'); signOut(); return go('welcome', {}, true); })),
      btn('Удалить мои данные', () => ask('Удалить всё?', 'Материалы, ответы и записи в очереди исчезнут. Вернуть их нельзя.', 'Удалить', async () => { await api('DELETE', '/me'); signOut(); go('welcome', {}, true); }), 'quiet danger'));
  },
};
const seg = (label, options, value, onPick) => h('div', { class: 'seg', role: 'group', 'aria-label': label },
  options.map(([v, text]) => h('button', { type: 'button', 'aria-pressed': String(v === value), onclick: act(() => onPick(v)) }, text)));
const subPicker = (value, onPick) => h('div', { class: 'stack tight' }, h('span', { class: 'soft small' }, 'Моя подгруппа'),
  seg('Моя подгруппа', [[1, '1'], [2, '2'], [3, '3'], [0, 'Не делимся']], value, onPick));

// ---------- расписание ----------
let wholeGroup = false;
screens.today = {
  tab: 'today',
  async load({ day }) {
    if (!me.grp) { queueMicrotask(() => go('profile', {}, true)); return null; }
    const [s, live, g] = await Promise.all([get('/schedule' + (day ? '?day=' + day : '')), get('/receptions'), get('/graph')]);
    return { s, live, gaps: g.nodes.filter(n => n.level === 'gap') };
  },
  view(data, args) {
    if (!data) return h('p', {}, 'Выбираем группу');
    const { s, live, gaps } = data;
    const inside = s.today >= s.from && s.today <= s.to;
    const day = args.day && args.day >= s.from && args.day <= s.to ? args.day : inside ? s.today : s.from;
    const show = s.lessons.filter(x => wholeGroup || x.mine);
    const days = []; for (let d = s.from; d <= s.to; d = shift(d, 1)) days.push(d);
    const list = show.filter(x => x.date === day);
    const next = show.find(x => x.date > day);
    const pickDay = d => go('today', { day: d }, true);
    const strip = h('div', { class: 'days' },
      s.prev && h('button', { type: 'button', 'aria-label': 'Предыдущие две недели', onclick: () => pickDay(s.prev) }, '‹'),
      days.map(d => h('button', { type: 'button', 'aria-pressed': String(d === day), class: (d === s.today ? 'now ' : '') + (show.some(x => x.date === d) ? '' : 'free'), onclick: () => pickDay(d), 'aria-label': human(d) },
        h('small', {}, WEEK[parse(d).getDay()]), h('b', {}, String(parse(d).getDate())))),
      s.next && h('button', { type: 'button', 'aria-label': 'Следующие две недели', onclick: () => pickDay(s.next) }, '›'));
    requestAnimationFrame(() => { const b = strip.querySelector('[aria-pressed=true]'); if (b) strip.scrollLeft = b.offsetLeft - strip.clientWidth / 2 + 22; });
    return [
      h('header', { class: 'top' }, h('div', { class: 'grow' }, h('h1', {}, day === s.today ? 'Сегодня' : human(day)),
        h('div', { class: 'soft' }, day === s.today ? `${human(day)}, ${DAY[parse(day).getDay()]}` : DAY[parse(day).getDay()])),
      btn(s.group.split('-').slice(0, 2).join('-') + (me.subgroup ? ` / ${me.subgroup}` : ''), () => go('profile'), 'chip', { 'aria-label': 'Группа и профиль' })),
      live.length > 0 && h('section', { class: 'live' }, live.map(r => h('button', { type: 'button', class: 'hero', onclick: () => go('reception', { code: r.code }) },
        h('span', { class: 'pulse' }, 'Принимает сейчас'), h('strong', {}, r.teacher), h('span', {}, `${r.subject}, ${r.room}, до ${clock(r.until_at)}`),
        h('span', { class: 'small' }, r.joined ? 'Вы в очереди' : `В очереди ${plural(r.waiting, 'человек', 'человека', 'человек')}`)))),
      gaps.length > 0 && h('button', { type: 'button', class: 'card gaps', onclick: () => go('graph') },
        h('strong', {}, plural(gaps.length, 'пробел', 'пробела', 'пробелов') + ' на графе'), h('span', { class: 'soft small' }, gaps.map(g => g.title).join(', '))),
      strip,
      h('div', { class: 'row between' }, seg('Чьё расписание', [[false, me.subgroup ? `Подгруппа ${me.subgroup}` : 'Мои пары'], [true, 'Вся группа']], wholeGroup, v => { wholeGroup = v; return refresh(); }),
        btn('Поделиться', act(() => shareLink(`Расписание ${s.group}${me.subgroup ? `, подгруппа ${me.subgroup}` : ''}`, me.group_link)), 'quiet')),
      list.length ? h('div', { class: 'lessons' }, list.map(x => lesson(x, day === s.today)))
        : h('div', { class: 'card stack' }, h('p', {}, 'Пар нет.'), next && btn(`Ближайшая: ${human(next.date)}, ${next.start}`, () => pickDay(next.date))),
      Object.keys(s.subgroups).length > 0 && btn('Подгруппы по предметам', () => subjectSubs(s.subgroups), 'quiet'),
      h('p', { class: 'small soft' }, ext('Официальное расписание ВятГУ (PDF)', s.source), `, проверено ${new Date(s.updated_at * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' })}`),
    ];
  },
};
function lesson(x, today) {
  const t = mskMinutes(), now = today && t >= mins(x.start) && t < mins(x.end);
  return h('button', { type: 'button', class: 'lesson' + (now ? ' now' : ''), onclick: act(() => lessonSheet(x)) },
    h('span', { class: 'time' }, h('b', {}, x.start), h('small', {}, x.end)),
    h('span', { class: 'grow' }, h('strong', {}, x.subject),
      h('span', { class: 'soft small' }, [x.kind, x.sub && `подгруппа ${x.sub}`, x.teacher].filter(Boolean).join(', '))),
    h('span', { class: 'room' }, x.room));
}
let dir;
const directory = async () => (dir ||= await get('/directory'));
async function lessonSheet(x) {
  const [d, g] = await Promise.all([directory(), get('/graph')]);
  const n = +x.room.split('-')[0], b = /^\d+-/.test(x.room) && d.buildings.find(v => v.n === n);
  const mine = g.nodes.filter(m => m.subject === x.subject);
  const box = sheet(x.subject,
    h('p', {}, [x.kind, `${x.start}–${x.end}`, x.teacher].filter(Boolean).join(', ')),
    x.room && h('p', {}, h('strong', {}, `Аудитория ${x.room}`), b && h('span', { class: 'soft' }, `. Корпус ${b.n}, ${b.address}`)),
    mine.length ? [h('div', { class: 'list' }, mine.map(m => h('button', { type: 'button', class: 'item', onclick: () => { box.close(); go('material', { id: m.id }); } }, h('span', { class: 'grow' }, m.title), tag(m.level)))),
      btn('Проверить себя', act(async () => { box.close(); await startQuiz({ subject: x.subject }); }), 'main')]
      : h('p', { class: 'soft' }, 'По этому предмету пока нет материалов.'),
    btn('Добавить конспект или презентацию', () => { box.close(); go('add', { subject: x.subject }); }),
    btn(me.role === 'teacher' ? 'Принимаю сейчас' : 'Преподаватель принимает: открыть очередь', () => { box.close(); go('newReception', { subject: x.subject, teacher: x.teacher, room: x.room, subgroup: x.sub }); }, 'quiet'));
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

// ---------- граф ----------
let withConcepts = store.get('concepts') === '1', onlySubject = '';
screens.graph = {
  tab: 'graph',
  load: () => get('/graph'),
  view(g, args) {
    if (!g.nodes.length) return h('div', { class: 'stack' }, h('h1', {}, 'Граф знаний'),
      h('p', {}, 'Загрузите презентации и свои конспекты. Связи между темами найдутся сами, а тест покажет пробелы.'),
      btn('Добавить материалы', () => go('add'), 'main'));
    const subjects = [...new Set(g.nodes.map(n => n.subject))];
    if (!subjects.includes(onlySubject)) onlySubject = '';
    const nodes = g.nodes.filter(n => !onlySubject || n.subject === onlySubject), ids = new Set(nodes.map(n => n.id));
    const shown = { nodes, links: g.links.filter(l => ids.has(l.a) && ids.has(l.b)), concepts: withConcepts ? g.concepts : [] };
    const canvas = h('canvas', { role: 'img', 'aria-label': `Граф: ${plural(nodes.length, 'материал', 'материала', 'материалов')}, ${plural(shown.links.length, 'связь', 'связи', 'связей')}. Список ниже` });
    const panel = h('div', { class: 'panel' });
    const view = drawGraph(canvas, shown, { selected: args.id ?? null, onSelect: n => { details(n); if (n) panel.scrollIntoView({ block: 'nearest' }); } });
    const title = id => g.nodes.find(n => n.id === id)?.title;
    function details(n) {
      if (!n) {
        const gaps = nodes.filter(x => x.level === 'gap').length;
        return panel.replaceChildren(h('p', {}, h('b', {}, plural(shown.links.length, 'связь', 'связи', 'связей')), ` между ${plural(nodes.length, 'материалом', 'материалами', 'материалами')}`, gaps ? `, ${plural(gaps, 'пробел', 'пробела', 'пробелов')}.` : '.', ' Нажмите на тему.'));
      }
      if (n.concept) {
        const c = g.concepts.find(x => 'c:' + x.name === n.id);
        return panel.replaceChildren(h('strong', { class: 'big' }, `«${c.name}»`), h('p', { class: 'soft small' }, 'Общее понятие в материалах:'),
          h('div', { class: 'chipset' }, c.materials.map(id => h('button', { type: 'button', class: 'pill', onclick: () => choose(id) }, title(id)))));
      }
      const near = g.links.filter(l => l.a === n.id || l.b === n.id);
      panel.replaceChildren(h('div', { class: 'row between' }, h('strong', { class: 'big' }, n.title), tag(n.level)), h('p', { class: 'soft small' }, n.subject),
        h('div', { class: 'row wrap' }, btn('Открыть', () => go('material', { id: n.id }), 'main'), btn('Проверить себя', act(() => startQuiz({ material_id: n.id })))),
        near.length ? h('div', { class: 'list' }, near.map(l => linkRow(l, n.id, title, choose))) : h('p', { class: 'soft' }, 'Связей пока нет. Они появятся, когда добавите близкие темы.'));
    }
    function choose(id) { view.select(id); details(nodes.find(x => x.id === id) || g.nodes.find(x => x.id === id)); }
    details(nodes.find(n => n.id === args.id));
    const gaps = nodes.some(n => n.level === 'gap');
    return [
      h('header', { class: 'top' }, h('h1', { class: 'grow' }, 'Граф знаний'), btn('Добавить', () => go('add'), 'chip main')),
      h('div', { class: 'chips' }, [['', 'Все предметы'], ...subjects.map(s => [s, s])].map(([v, t]) =>
        h('button', { type: 'button', 'aria-pressed': String(onlySubject === v), onclick: () => { onlySubject = v; refresh(); } }, t))),
      h('div', { class: 'graph' }, canvas, h('div', { class: 'tools' },
        h('button', { type: 'button', 'aria-label': 'Крупнее', onclick: () => view.zoom(1.3) }, '+'),
        h('button', { type: 'button', 'aria-label': 'Мельче', onclick: () => view.zoom(1 / 1.3) }, '−'),
        h('button', { type: 'button', 'aria-label': 'Показать весь граф', onclick: view.reset }, '⤢'))),
      panel,
      h('div', { class: 'legend small' }, ['gap', 'ok', 'strong', ''].map(l => h('span', {}, h('i', { class: 'dot l-' + (l || 'none') }), LEVEL[l]))),
      h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: withConcepts, onchange: e => { withConcepts = e.target.checked; store.set('concepts', withConcepts ? '1' : '0'); refresh(); } }), 'Показывать общие понятия'),
      btn(gaps ? 'Закрыть пробелы: тест' : 'Проверить себя', act(() => startQuiz(onlySubject ? { subject: onlySubject } : {})), 'main wide'),
      h('h2', {}, 'Все материалы'),
      h('div', { class: 'list' }, nodes.map(n => h('button', { type: 'button', class: 'item', onclick: () => go('material', { id: n.id }) },
        h('span', { class: 'grow' }, n.title, h('span', { class: 'soft small block' }, n.subject)), tag(n.level)))),
    ];
  },
};
function linkRow(l, from, title, onOpen) {
  const to = l.a === from ? l.b : l.a;
  const mark = v => act(async () => { await post('/links', { a: l.a, b: l.b, mark: v }); toast(v > 0 ? 'Связь подтверждена' : 'Связь скрыта'); await refresh(); });
  return h('div', { class: 'item' }, h('div', { class: 'grow' },
    h('button', { type: 'button', class: 'link', onclick: () => onOpen(to) }, title(to)),
    h('div', { class: 'soft small' }, l.kind === 'manual' ? 'Ссылка из конспекта' : l.kind === 'confirmed' ? 'Вы подтвердили связь' : 'Найдено автоматически',
      l.why.length > 0 && `. Общее: ${l.why.join(', ')}`)),
  l.kind === 'auto' && [h('button', { type: 'button', class: 'icon', 'aria-label': 'Связь верная', onclick: mark(1) }, '✓'),
    h('button', { type: 'button', class: 'icon', 'aria-label': 'Скрыть связь', onclick: mark(-1) }, '✕')]);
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
    const box = h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Добавить в граф'));
    subjectInput(args.subject).then(({ input, field }) => {
      const files = h('input', { type: 'file', multiple: true, required: true, accept: '.md,.txt,.pptx,.pdf,.docx' });
      const title = h('input', { maxlength: 120, required: true }), body = h('textarea', { minlength: 40, required: true, placeholder: 'Матрица — это прямоугольная таблица чисел…' });
      const check = () => { if (!input.value.trim()) { input.focus(); throw new ApiError(400, 'Укажите предмет'); } return input.value.trim(); };
      box.append(field,
        h('form', { class: 'card stack', onsubmit: act(async () => {
          const f = new FormData(); f.append('subject', check());
          for (const x of files.files) f.append('files', x);
          toast('Загружаю и ищу связи');
          const r = await api('POST', '/materials/upload', f);
          if (r.errors.length) sheet('Не всё загрузилось', r.errors.map(e => h('p', {}, h('strong', {}, e.name), ': ' + e.error)));
          if (r.added.length) { onlySubject = ''; await go('graph', { id: r.added[0] }, true); }
        }) }, h('h2', {}, 'Файлы'), h('p', { class: 'soft small' }, 'Презентации, документы и заметки Obsidian: pptx, pdf, docx, md, txt. Можно сразу несколько.'), files, h('button', { class: 'btn main' }, 'Загрузить')),
        h('form', { class: 'card stack', onsubmit: act(async () => {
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
    return [backBtn(), h('div', { class: 'row between' }, h('h1', {}, m.title), tag(node?.level || '')), h('p', { class: 'soft' }, m.subject + (m.mine ? '' : ', вам поделились')),
      h('div', { class: 'row wrap gap' }, btn('Проверить себя', act(() => startQuiz({ material_id: m.id })), 'main'), btn('На графе', () => { onlySubject = ''; go('graph', { id: m.id }); }),
        btn('Поделиться', act(() => shareLink(`Материал «${m.title}», ${m.subject}`, m.link)))),
      near.length > 0 && [h('h2', {}, 'Связано с'), h('div', { class: 'list' }, near.map(l => linkRow(l, m.id, title, id => go('material', { id }))))],
      h('h2', {}, 'Текст'), h('article', { class: 'answer' }, render(m.body, wiki)),
      h('div', { class: 'row wrap gap' }, m.mine && btn('Изменить', () => go('edit', { id: m.id })),
        btn(m.mine ? 'Удалить' : 'Убрать из графа', () => ask('Удалить материал?', m.mine ? 'Он исчезнет и у тех, с кем вы поделились.' : 'У автора он останется.', 'Удалить', async () => { await api('DELETE', '/materials/' + m.id); go('graph', {}, true); }), 'quiet danger'))];
  },
};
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
      after.append(h('strong', {}, r.ok ? 'Верно' : 'Неверно'), h('p', { class: 'note' }, `В материале «${q.title}»: ${r.quote}`),
        btn(quiz.n + 1 < quiz.items.length ? 'Дальше' : 'Итог', () => { quiz.n++; show(); }, 'main'));
      after.scrollIntoView({ block: 'nearest' });
    }) }, text));
    return h('div', { class: 'stack' }, h('div', { class: 'row between' }, backBtn('Выйти'), h('span', { class: 'soft' }, `${quiz.n + 1} из ${quiz.items.length}`)),
      h('progress', { max: quiz.items.length, value: quiz.n, 'aria-label': 'Прошли вопросов' }), h('p', { class: 'soft small' }, q.title), h('p', { class: 'question' }, q.q), options, after);
  },
};
function quizResult() {
  const good = quiz.results.filter(r => r.ok).length;
  const topics = [...new Map(quiz.results.map(r => [r.id, r])).values()], gaps = topics.filter(t => t.level === 'gap');
  return h('div', { class: 'stack' }, h('h1', {}, `${good} из ${quiz.items.length}`), h('p', {}, gaps.length ? 'Темы с пробелами отмечены на графе. Начните с них.' : 'Пробелов в этих темах не видно.'),
    h('div', { class: 'list' }, topics.map(t => h('button', { type: 'button', class: 'item', onclick: () => go('material', { id: t.id }) }, h('span', { class: 'grow' }, t.title), tag(t.level)))),
    btn('Посмотреть на графе', () => { onlySubject = ''; go('graph', { id: gaps[0]?.id }, true); }, 'main'), btn('Ещё раз', act(() => startQuiz(quiz.what))));
}

// ---------- «Принимаю сейчас» ----------
screens.receptions = {
  tab: 'receptions', poll: true,
  load: () => get('/receptions'),
  view(list) {
    return [h('header', { class: 'top' }, h('h1', { class: 'grow' }, 'Принимаю сейчас')),
      list.length ? h('div', { class: 'stack' }, list.map(r => h('button', { type: 'button', class: 'card', onclick: () => go('reception', { code: r.code }) },
        h('strong', { class: 'big' }, r.teacher), h('div', {}, r.subject), h('div', { class: 'soft small' }, [`ауд. ${r.room}`, `до ${clock(r.until_at)}`, r.subgroup && `подгруппа ${r.subgroup}`, r.joined ? 'вы в очереди' : `в очереди ${r.waiting}`].filter(Boolean).join(', ')))))
        : h('p', { class: 'card' }, 'Сейчас никто не принимает.'),
      btn(me.role === 'teacher' ? 'Принимаю сейчас' : 'Преподаватель принимает: открыть очередь', () => go('newReception'), 'main wide'),
      h('h2', {}, 'Как устроена честная очередь'),
      h('ol', { class: 'rules' }, ['Успей записаться до закрытия. Кто раньше, не важно.', 'Список закрывается, и любой человек называет число.', 'Число и заранее загаданный секрет дают порядок. Подогнать его нельзя, пересчитать может каждый.', 'Кого не успели принять в прошлый раз, идут первыми.'].map(t => h('li', {}, t)))];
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
    const box = h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Открыть приём'), me.role !== 'teacher' && h('p', { class: 'card' }, 'Очередь увидит вся группа с пометкой, что её открыл студент со слов преподавателя.'));
    subjectInput(a.subject).then(({ input, field }) => box.append(h('form', { class: 'stack', onsubmit: act(async () => {
      const r = await post('/receptions', { teacher: f.teacher.value, subject: input.value, room: f.room.value, minutes, subgroup });
      await go('reception', { code: r.code }, true);
    }) }, h('label', {}, 'Кто принимает', f.teacher), field, h('label', {}, 'Аудитория', f.room),
    h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Сколько'), time), h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Подгруппа'), sub), h('button', { class: 'btn main' }, 'Открыть запись'))));
    return box;
  },
};
screens.reception = {
  tab: 'receptions', poll: true,
  load: async ({ code }) => ({ r: await get('/receptions/' + code), d: await directory() }),
  view({ r, d }) {
    const act1 = name => act(async () => { await post(`/receptions/${r.code}/${name}`); await refresh(); });
    const mine = r.entries.find(e => e.me), now = r.entries.find(e => e.state === 'now'), wait = r.entries.filter(e => e.state === 'waiting');
    const n = +r.room.split('-')[0], b = /^\d+-/.test(r.room) && d.buildings.find(v => v.n === n);
    const place = mine ? wait.indexOf(mine) + 1 : 0;
    const big = (a, c) => h('div', { class: 'hero', role: 'status' }, h('div', { class: 'num' }, a), h('div', {}, c));
    const status = r.state === 'done' ? big('Приём закончен', 'Кого не успели принять, в следующий раз пойдут первыми.')
      : r.state === 'signup' ? big(plural(r.entries.length, 'человек', 'человека', 'человек'), mine ? 'Вы записаны. Порядок решит жребий.' : 'Идёт запись. Успеть первым не нужно.')
        : r.state === 'closed' ? big('Список закрыт', 'Осталось назвать число.')
          : mine?.state === 'now' ? big('Ваша очередь', 'Заходите. Когда закончите, нажмите кнопку ниже.')
            : place ? big(place === 1 ? 'Вы следующий' : `Перед вами ${place - 1 + (now ? 1 : 0)}`, now ? `Сейчас отвечает: ${now.name}` : '')
              : big(now ? now.name : 'Очередь пуста', now ? 'Сейчас отвечает' : 'Можно записаться');
    const work = h('input', { maxlength: 80, placeholder: 'Лабораторная 3', 'aria-label': 'Что сдаёте' });
    const number = h('input', { inputmode: 'numeric', pattern: '[0-9]{1,18}', required: true, placeholder: 'Например, 2612', 'aria-label': 'Число' });
    const why = e => [e.prio ? 'не успели в прошлый раз' : '', { 1: 'записался после жребия', 2: 'уступил место', 3: 'не подошёл' }[e.late], e.work].filter(Boolean).join(', ');
    return [backBtn(), h('h1', {}, r.teacher), h('p', {}, r.subject), h('p', { class: 'soft' }, `Аудитория ${r.room}${b ? `, ${b.address}` : ''}. До ${clock(r.until_at)}. ${r.grp}${r.subgroup ? `, подгруппа ${r.subgroup}` : ''}`),
      !r.by_teacher && h('p', { class: 'small soft' }, 'Очередь открыл студент со слов преподавателя.'), status,
      // действия студента
      !mine && !(r.host && r.by_teacher) && ['signup', 'live'].includes(r.state) && h('form', { class: 'card stack', onsubmit: act(async () => { await post(`/receptions/${r.code}/join`, { work: work.value }); work.blur(); await refresh(); }) },
        h('label', {}, 'Что сдаёте', work), h('button', { class: 'btn main' }, r.state === 'live' ? 'Встать в конец очереди' : 'Записаться')),
      mine?.state === 'now' && btn('Я закончил', act1('finished'), 'main wide'),
      mine && r.state === 'live' && mine.state !== 'done' && btn('Уступить и уйти в конец', act1('yield'), 'wide'),
      mine && ['signup', 'live'].includes(r.state) && mine.state === 'waiting' && btn('Выйти из очереди', act1('leave'), 'quiet'),
      // действия того, кто открыл приём
      r.host && r.state !== 'done' && h('section', { class: 'card stack' }, h('h2', {}, 'Управление'),
        r.state === 'signup' && btn('Закрыть запись', act1('close'), 'main'),
        r.state === 'closed' && h('form', { class: 'stack', onsubmit: act(async () => { await post(`/receptions/${r.code}/draw/number`, { number: number.value }); number.blur(); await refresh(); }) },
          h('label', {}, 'Попросите кого-нибудь назвать число', number), h('button', { class: 'btn main' }, 'Провести жребий')),
        r.state === 'live' && now && [btn('Принято, следующий', act1('finished'), 'main'), btn('Не подошёл, в конец', act1('skip'))],
        btn('Завершить приём', () => ask('Завершить приём?', 'Кто не успел, в следующий раз пойдёт первым.', 'Завершить', async () => { await post(`/receptions/${r.code}/end`); await refresh(); }), 'quiet')),
      r.state !== 'done' && btn('Позвать группу', act(() => shareLink(`${r.teacher} принимает: ${r.subject}, ауд. ${r.room}, до ${clock(r.until_at)}`, r.link)), 'wide'),
      h('h2', {}, r.number ? 'Очередь' : 'Записались (по алфавиту)'),
      h('div', { class: 'list' }, r.entries.map(e => h('div', { class: 'item' + (e.state === 'done' ? ' isdone' : '') + (e.state === 'now' ? ' isnow' : '') },
        r.number && h('span', { class: 'n' }, e.state === 'done' ? '✓' : e.state === 'now' ? '●' : String(wait.indexOf(e) + 1)),
        h('span', { class: 'grow' }, h('span', { class: 'title' }, e.name + (e.me ? ' (вы)' : '')), h('span', { class: 'soft small block' }, why(e)))))),
      h('details', {}, h('summary', {}, 'Почему это честно'), h('div', { class: 'stack small' },
        h('p', {}, 'Секрет загадан до записи. Его отпечаток виден с самого начала:'), h('code', { class: 'hash' }, r.commitment),
        r.number ? [h('p', {}, `Названное число: ${r.number}. Раскрытый секрет:`), h('code', { class: 'hash' }, r.secret), btn('Пересчитать порядок на моём устройстве', act(() => verify(r)))]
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
    const help = x => h('details', { class: 'card' }, h('summary', {}, h('strong', {}, x.q)), h('div', { class: 'stack' },
      h('p', {}, h('b', {}, 'Куда: '), x.where), h('p', {}, x.how), x.phones.length > 0 && h('p', { class: 'row wrap gap' }, x.phones.map(phone)),
      x.form && h('div', { class: 'list' }, d.forms.filter(f => f.name.includes(x.form)).map(form)),
      (x.form || x.where.includes('кабинет')) && ext('Открыть заявления в личном кабинете', d.cabinet, 'btn'), x.url && ext('Открыть', x.url, 'btn'),
      h('p', { class: 'small' }, ext('Источник на сайте ВятГУ', x.source))));
    const faculty = f => { const b = building(f.building); return h('details', { class: 'card' }, h('summary', {}, h('strong', {}, f.name), f.institute && h('span', { class: 'soft small block' }, f.institute)), h('div', { class: 'stack' },
      h('p', {}, `Корпус ${f.building}${b ? `, ${b.address}` : ''}${f.room ? `, каб. ${f.room}` : ''}`), h('p', { class: 'row wrap gap' }, f.phone.split(/,\s*/).map(phone)),
      h('p', {}, f.email.map((m, i) => [i ? ', ' : '', h('a', { href: 'mailto:' + m }, m)])))); };
    const paint = q => {
      const words = norm(q).split(/\s+/).filter(Boolean).map(w => w.length > 5 ? w.slice(0, -2) : w), hit = (...s) => words.every(w => norm(s.join(' ')).includes(w));
      const H = d.help.filter(x => hit(x.q, x.where, x.how)), F = d.faculties.filter(x => hit(x.name, x.institute, 'деканат факультет')), Z = d.forms.filter(x => hit(x.name)), B = d.buildings.filter(x => hit(`корпус ${x.n}`, x.address));
      const part = (title, items, view, extra) => items.length > 0 && [h('h2', {}, title), extra, h('div', { class: 'stack tight' }, items.map(view))];
      const all = [part('Частые вопросы', H, help), part('Факультеты и институты', F, faculty),
        q ? part('Бланки заявлений', Z, form) : [h('h2', {}, 'Заявления'), h('p', {}, 'В личном кабинете откройте раздел «Документы»: там шаблоны, которые подают онлайн.'), ext('Открыть шаблоны в кабинете', d.cabinet, 'btn main wide'),
          h('details', { class: 'card' }, h('summary', {}, h('strong', {}, `Официальные бланки: ${Z.length}`)), h('div', { class: 'list' }, Z.map(form)))],
        q ? part('Корпуса', B, buildingRow) : h('details', { class: 'card' }, h('summary', {}, h('strong', {}, `Адреса корпусов: ${B.length}`)), h('div', { class: 'list' }, B.map(buildingRow)))].filter(Boolean);
      out.replaceChildren(...all.flat(9).filter(Boolean));
      if (!out.childElementCount) out.replaceChildren(h('div', { class: 'card stack' }, h('p', {}, 'Такого в справочнике нет. Спросите в отделе координации работы со студентами:'), h('p', {}, phone(d.okr.phone), `, корпус ${d.okr.building}, ${d.okr.room}`)));
    };
    const buildingRow = b => h('div', { class: 'item' }, h('span', { class: 'n' }, String(b.n)), h('span', { class: 'grow' }, b.address), phone(b.phone));
    paint('');
    return [h('h1', {}, 'Справка'), h('input', { type: 'search', class: 'find', placeholder: 'Справка, отпуск, ФАВТ, корпус 3', 'aria-label': 'Поиск по справочнику', oninput: e => paint(e.target.value.trim()) }), out,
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
    if (token) me = await get('/me').catch(e => { if (e.status === 401) return null; throw e; });
    const room = /^demo_.{12}/.exec(start)?.[0];
    if (room && cfg.demo && (!me || (me.demo && me.room !== room))) await signIn('demo', { room });
    if (!me && max.inMax && cfg.max) await signIn('max', { init_data: max.initData() }).catch(e => toast(e.message, true));
  } catch (e) {
    root.replaceChildren(h('div', { class: 'stack' }, h('h1', {}, 'Не получилось открыть'), h('p', {}, e.message), btn('Повторить', () => location.reload(), 'main')));
    return;
  }
  if (!me) return go('welcome', {}, true);
  if (start || !history.state || history.state.name === 'welcome') return enter();
  return show();
})();
