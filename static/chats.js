// Чаты групп: кнопка на «Сегодня» и экран администратора. Общие помощники приходят из app.js.
import { openChat, safeUrl } from './max.js';

/** Русский Excel сохраняет CSV в windows-1251, остальные в UTF-8. */
async function readTable(file) {
  const data = await file.arrayBuffer();
  try { return new TextDecoder('utf-8', { fatal: true }).decode(data); } catch { return new TextDecoder('windows-1251').decode(data); }
}

export function chatsUi({ h, btn, act, get, post, api, go, sheet, ask, toast, refresh, backBtn, me }) {
  const open = c => {
    if (!c.link) return sheet('Чат группы', h('p', {}, 'Здесь откроется чат группы в MAX. В демо люди вымышлены, поэтому настоящей ссылки нет.'));
    const url = safeUrl(c.link);
    if (!url) return toast('Ссылка на чат записана с ошибкой', true);
    if (!openChat(url)) window.open(url, '_blank', 'noopener');
  };
  const locked = () => sheet('Чат группы', me().role === 'teacher'
    ? h('p', {}, 'Ссылку видит преподаватель, у которого есть пары в этой группе.')
    : [h('p', {}, 'Ссылку видят только студенты этой группы. Чтобы подтвердить группу, привяжите учётку ВятГУ.'), btn('Открыть профиль', () => go('profile'), 'main')]);

  /** data: ответ /api/chat. Если чата нет, кнопки нет. */
  const button = data => {
    const own = data.items.filter(c => !c.common), wide = data.items.filter(c => c.common);
    return data.items.length ? h('div', { class: 'row wrap' }, own.map(c => btn(c.title, () => open(c), 'wide')),
      wide.length > 0 && h('button', { type: 'button', class: 'link', onclick: () => {
        const d = sheet('Общие чаты', h('div', { class: 'list' }, wide.map(c => h('button', { type: 'button', class: 'item', onclick: () => { d.close(); open(c); } }, h('span', { class: 'grow' }, c.title)))));
      } }, 'Чаты кафедры и факультета')) : locks(data);
  };
  const locks = data => data.locked && btn('Чат группы', locked, 'wide');

  /** Чат кафедры или факультета: его видят сразу много групп. */
  async function common(c = {}) {
    const names = await get('/chats/faculties').catch(() => []);
    const title = h('input', { value: c.title || '', required: true, minlength: 3, maxlength: 80, placeholder: 'Чат кафедры ЭВМ' });
    const link = h('input', { value: c.link || '', required: !me().demo, maxlength: 500, placeholder: 'https://max.ru/join/…', inputmode: 'url' });
    const wide = h('select', {}, [['dept', 'Кафедры'], ['faculty', 'Факультета']].map(([v, t]) => h('option', { value: v, selected: v === c.wide }, t)));
    const groups = h('input', { value: c.wide === 'dept' ? c.who : '', maxlength: 200, placeholder: 'ИВТб, ПИб' });
    const faculty = h('select', {}, names.map(n => h('option', { value: n, selected: n === c.who }, n)));
    const a = h('label', {}, 'Каким группам показать', groups, h('small', {}, 'Начала шифров через запятую. По «ИВТб» чат увидят все группы ИВТб.')), b = h('label', {}, 'Факультет', faculty);
    const pick = () => { a.hidden = wide.value !== 'dept'; b.hidden = !a.hidden; groups.required = !a.hidden; };
    wide.addEventListener('change', pick); pick();
    const d = sheet('Общий чат', h('form', { class: 'stack', onsubmit: act(async () => {
      await post('/chats/common?cid=' + (c.id || 0), { wide: wide.value, who: wide.value === 'dept' ? groups.value : faculty.value, title: title.value, link: link.value });
      d.close(); toast('Сохранено'); await refresh();
    }) }, h('label', {}, 'Чей чат', wide), a, b, h('label', {}, 'Название на кнопке', title), h('label', {}, 'Ссылка на чат', link), h('button', { class: 'btn main' }, 'Сохранить')),
    c.id && remove(c, () => d.close()));
  }
  const remove = (c, close) => btn('Удалить из списка', () => { close(); ask('Удалить чат из списка?', 'Сам чат в MAX останется, исчезнет только кнопка.', 'Удалить', async () => { await api('DELETE', '/chats/' + c.id); await refresh(); }); }, 'quiet danger');

  /** Чат одной группы. Без номера это новый чат. */
  function edit(c = {}) {
    if (c.wide) return act(() => common(c))();
    const grp = h('input', { value: c.grp || '', required: true, maxlength: 40, placeholder: 'ИВТб-1301-06-00' });
    const link = h('input', { value: c.link || '', required: !c.id, maxlength: 500, placeholder: 'https://max.ru/join/…', inputmode: 'url' });
    const title = h('input', { value: c.title || '', maxlength: 80, placeholder: 'Чат группы' });
    const sub = h('select', {}, ['Вся группа', '1 подгруппа', '2 подгруппа', '3 подгруппа'].map((t, i) => h('option', { value: i, selected: i === (c.subgroup || 0) }, t)));
    const d = sheet(c.id ? 'Чат' : 'Чат группы', h('form', { class: 'stack', onsubmit: act(async () => {
      if (c.id) await api('PATCH', '/chats/' + c.id, { grp: grp.value, link: link.value, title: title.value, subgroup: +sub.value });
      else {
        const { errors } = await post('/chats', { text: [grp.value, link.value, sub.value, title.value].map(v => v.replace(/[;\t\n"]/g, ' ').trim()).join(';') });
        if (errors.length) return toast(errors[0].replace(/^Строка 1: ./, m => m.at(-1).toUpperCase()), true);
      }
      d.close(); toast('Сохранено'); await refresh();
    }) }, h('label', {}, 'Группа', grp), h('label', {}, 'Ссылка на чат', link), h('label', {}, 'Название на кнопке', title), h('label', {}, 'Для кого', sub),
    h('button', { class: 'btn main' }, 'Сохранить')),
    c.id && !c.grp && btn('Это чат кафедры или факультета', act(async () => { d.close(); await common(c); }), 'wide'),
    c.id && remove(c, () => d.close()));
  }

  const row = c => h('button', { type: 'button', class: 'item', onclick: () => edit(c) },
    h('span', { class: 'grow' }, c.grp || c.title || 'Чат без названия',
      h('span', { class: 'soft small block' }, [c.grp && c.title, c.subgroup > 0 && `${c.subgroup} подгруппа`, !c.link && 'нет ссылки', c.wide && (c.wide === 'dept' ? `группы ${c.who}` : c.who), c.bot && 'бот в чате'].filter(Boolean).join(', '))));

  const screen = {
    get tab() { return me()?.office ? 'chats' : undefined; }, // администратору без группы это главный экран
    load: () => get('/chats'),
    view(list) {
      const text = h('textarea', { rows: 5, required: true, placeholder: 'ИВТб-1301-06-00; https://max.ru/join/…' });
      const file = h('input', { type: 'file', accept: '.csv,.txt', onchange: act(async () => { if (file.files[0]) text.value = await readTable(file.files[0]); }) });
      const fresh = list.filter(c => !c.grp && !c.wide), shared = list.filter(c => c.wide), ready = list.filter(c => c.grp);
      return h('div', { class: 'stack' }, !me().office && backBtn(), h('h1', {}, 'Чаты групп'),
        h('p', {}, 'Ссылку увидят студенты группы с учёткой ВятГУ и преподаватели, которые ведут у неё пары.'),
        btn('Добавить чат группы', () => edit(), 'main'),
        fresh.length > 0 && [h('h2', {}, 'Выберите группу'), h('p', { class: 'small soft' }, 'В эти чаты добавили бота.'), h('div', { class: 'list' }, fresh.map(row))],
        ready.length > 0 && [h('h2', {}, `Привязаны к группам: ${ready.length}`), h('div', { class: 'list' }, ready.map(row))],
        h('h2', {}, 'Кафедры и факультеты'), shared.length > 0 && h('div', { class: 'list' }, shared.map(row)), btn('Добавить общий чат', act(() => common())),
        h('details', {}, h('summary', {}, 'Добавить сразу много чатов групп'), h('form', { class: 'stack', onsubmit: act(async () => {
          const r = await post('/chats', { text: text.value });
          await refresh();
          r.errors.length ? sheet(`Сохранено: ${r.added}`, h('p', {}, 'Эти строки не подошли:'), r.errors.map(e => h('p', { class: 'small' }, e))) : toast(`Сохранено: ${r.added}`);
        }) }, h('label', {}, 'Каждый чат с новой строки: группа; ссылка; подгруппа; название. Последние два можно не писать.', text),
        h('label', {}, 'Или файл CSV', file), h('button', { class: 'btn' }, 'Сохранить список'))),
        !me().demo && btn('Код для старосты', () => {
          const grp = h('input', { required: true, maxlength: 40, placeholder: 'ИВТб-1301', value: me().grp });
          const out = h('p', {});
          sheet('Код для старосты', h('p', {}, 'Староста добавляет бота в чат, делает его администратором и пишет в чате команду с этим кодом. Код подходит только к одной группе.'),
            h('form', { class: 'stack', onsubmit: act(async () => { const r = await get('/chats/code?grp=' + encodeURIComponent(grp.value)); out.replaceChildren(`${r.grp}: `, h('b', {}, `/группа ${r.code}`)); }) },
              h('label', {}, 'Группа', grp), h('button', { class: 'btn main' }, 'Показать код')), out);
        }));
    },
  };
  return { button, screen };
}
