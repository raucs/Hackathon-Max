// Сообщения администратора всем группам: плашка на «Сегодня» и экран отправки. Помощники приходят из app.js.
const SYSTEMS = [['moodle', 'Moodle'], ['cabinet', 'Личный кабинет'], ['site', 'Сайт ВятГУ']];
const STATE = { down: 'не работает', up: 'снова работает' };
/** Готовые варианты: о чём, состояние, надпись на кнопке, текст сообщения. */
const READY = [
  ['drone', 'down', 'Беспилотная опасность', 'Беспилотная опасность. Следуйте указаниям сотрудников университета.'],
  ['drone', 'up', 'Отбой опасности', 'Отбой беспилотной опасности.'],
  ...SYSTEMS.flatMap(([about, name]) => Object.entries(STATE).map(([state, words]) => [about, state, `${name} ${words}`, `${name} ${words}`]))];

export function alertsUi({ h, btn, icon, act, get, post, api, ask, toast, refresh, backBtn, when, toChat, me }) {
  const row = (a, button) => h('div', { class: `alert call ${a.state}` }, icon('bell'),
    h('div', { class: 'grow' }, h('strong', { class: 'pre' }, a.text), h('span', { class: 'small' }, `Администратор, ${when(a.created_at)}`)), button);
  /** На «Сегодня»: непрочитанное, а о каждой системе только последнее. */
  const fresh = list => list.filter(a => a.actual && !a.read).map(a => row(a,
    h('button', { type: 'button', class: 'icon yes', onclick: act(async () => { await post(`/alerts/${a.id}/read`); await refresh(); }) }, 'Понятно')));
  const past = list => list.length > 0 && h('section', {}, h('h2', {}, 'От администратора'), h('div', { class: 'list' }, list.map(a =>
    h('div', { class: 'item' }, h('div', { class: 'grow' }, h('p', { class: 'pre' }, a.text), h('p', { class: 'soft small' }, when(a.created_at)))))));

  const screen = {
    get tab() { return me()?.office ? 'broadcast' : undefined; },
    load: async () => { const [list, groups] = await Promise.all([get('/alerts'), get('/alerts/groups')]); return { list, groups }; },
    view({ list, groups }) {
      const names = groups.map(g => g.split('-').slice(0, 2).join('-'));
      let chosen = null; // готовый вариант: по нему новое сообщение сменит прежнее о той же системе
      const text = h('textarea', { maxlength: 300, minlength: 3, required: true, class: 'short', placeholder: 'Например: завтра занятия в дистанционном формате' });
      const ready = READY.map(([about, state, label, words]) => {
        const b = h('button', { type: 'button', class: 'ready ' + state, 'aria-pressed': 'false', onclick: () => {
          chosen = chosen?.b === b ? null : { b, about, state };
          if (chosen) text.value = words;
          ready.forEach(x => x.setAttribute('aria-pressed', String(x === chosen?.b)));
        } }, label);
        return b;
      });
      text.addEventListener('input', () => { // стёрли готовый текст и пишут своё: это уже не «Moodle не работает»
        if (text.value.trim()) return;
        chosen = null; ready.forEach(x => x.setAttribute('aria-pressed', 'false'));
      });
      const send = act(async () => {
        const body = { text: text.value.trim(), about: chosen?.about || '', state: chosen?.state || 'info' };
        ask('Отправить всем группам?', `«${body.text}» увидят все студенты и преподаватели${me().demo ? ' вашей демо-комнаты' : ''}.`, 'Отправить всем', async () => {
          await post('/alerts', body); await refresh(); toast('Отправлено всем группам');
        }, 'main');
      });
      return h('div', { class: 'stack' }, !me().office && backBtn(), h('h1', {}, 'Сообщение всем группам'),
        names.length > 0 && h('p', {}, names.length > 8 ? `Групп: ${names.length}` : names.join(', ')),
        h('form', { class: 'stack', onsubmit: send }, h('span', { class: 'lab' }, 'Готовые варианты'), h('div', { class: 'readies' }, ready),
          h('label', {}, 'Текст', text),
          h('p', { class: 'small soft' }, 'Появится у всех на экране «Сегодня». Уведомление на телефон не приходит, поэтому срочное отправьте ещё и в чат MAX: кнопка будет у отправленного сообщения.'),
          h('button', { class: 'btn main' }, 'Отправить всем')),
        list.length > 0 && [h('h2', {}, 'Отправленные'), h('div', { class: 'list' }, list.map(a => h('div', { class: 'item' },
          h('div', { class: 'grow' }, h('p', { class: 'pre' }, a.text), h('p', { class: 'soft small' }, `${when(a.created_at)}, прочитали: ${a.seen}${a.actual ? '' : ', на «Сегодня» уже не видно'}`)),
          a.actual && toChat(a.text),
          h('button', { type: 'button', class: 'icon', onclick: () => ask('Удалить сообщение?', 'Оно исчезнет у всех.', 'Удалить', async () => { await api('DELETE', '/alerts/' + a.id); await refresh(); }) }, 'Удалить'))))]);
    },
  };
  return { fresh, past, screen };
}
