// Деление лабораторных по подгруппам: счётчик нагрузки для всех и правки старосты. Помощники приходят из app.js.
export function splitUi({ h, btn, act, get, post, sheet, ask, toast, refresh, backBtn, tint, human, week, when }) {
  const whose = x => x.sub ? `${x.sub} подгруппа` : 'Вместе';
  const send = async (path, body) => { await post(path, body); toast('Сохранено, видно всей группе'); await refresh(); };

  function edit(s, x) {
    const pick = sub => act(async () => { d.close(); await send('/split/unit', { subject: s.subject, day: x.day, start: x.start, sub }); });
    const d = sheet(s.subject, h('p', {}, `${week(x.day)}, ${human(x.day)}, ${x.start}–${x.end}`), h('p', { class: 'soft' }, 'Кто идёт на это занятие?'),
      s.subs.map(n => btn(`${n} подгруппа`, pick(n), x.sub === n ? 'main' : '')), btn('Все вместе', pick(0), x.sub ? '' : 'main'),
      x.fixed && btn('Отменить правку', pick(null), 'quiet'));
  }

  const row = (s, x, can) => h(can ? 'button' : 'div', { class: 'item', ...(can ? { type: 'button', onclick: () => edit(s, x) } : {}) },
    h('span', { class: 'grow' }, `${week(x.day)}, ${human(x.day)}`, h('span', { class: 'soft small block' }, `${x.start}–${x.end}`, x.fixed && `, поправил староста${x.by ? ` (${x.by})` : ''} ${when(x.at)}`)),
    h('span', { class: 'tag' }, whose(x)));

  function subject(s, today, can) {
    const next = s.units.filter(x => x.day >= today), past = s.units.filter(x => x.day < today), together = s.mode === 'together';
    const change = mode => async () => send('/split/subject', { subject: s.subject, mode });
    const lost = s.units.some(x => x.fixed) ? ' Правки отдельных занятий по этому предмету сбросятся.' : '';
    const last = s.units.find(x => x.at && !x.fixed), changed = last || lost;
    return h('section', {}, h('span', { class: 'sub', css: tint(s.subject) }, s.subject),
      h('p', { class: 'soft small' }, `${s.kind}. `, together ? 'Обе подгруппы ходят вместе, как поставил вуз.' : `За семестр: ${s.subs.map(n => `${s.counts[n]} у ${n}-й подгруппы`).join(', ')}.`,
        last && ` Изменил староста${last.by ? ` (${last.by})` : ''} ${when(last.at)}.`),
      h('div', { class: 'list' }, next.map(x => row(s, x, can))),
      past.length > 0 && h('details', {}, h('summary', {}, `Прошедшие, ${past.length}`), h('div', { class: 'list' }, past.map(x => row(s, x, can)))),
      can && h('div', { class: 'row wrap gap' },
        together ? btn('Ходить по очереди', () => ask('Делить по очереди?', 'Одно занятие одной подгруппе, следующее другой.' + lost, 'Делить', change('alternate')))
          : btn('Поменять подгруппы местами', () => ask('Поменять местами?', 'Подгруппы поменяются на всех занятиях предмета за семестр.' + lost, 'Поменять', change(s.mode === 'swap' ? 'alternate' : 'swap'))),
        changed && btn('Вернуть автоматическое', () => ask('Вернуть автоматическое деление?', 'Все правки старосты по этому предмету исчезнут.', 'Вернуть', change('auto')), 'quiet')));
  }

  function elders(list) {
    const login = h('input', { required: true, maxlength: 80, autocomplete: 'off', placeholder: 'stud000000' });
    return h('section', { class: 'stack' }, h('h2', {}, 'Старосты'), h('p', { class: 'soft small' }, 'Староста меняет деление только в группе из своей учётки.'),
      list.length > 0 && h('div', { class: 'list' }, list.map(v => h('div', { class: 'item' }, h('span', { class: 'grow' }, v),
        btn('Убрать', act(async () => { await post('/elders', { login: v, on: false }); await refresh(); }), 'quiet')))),
      h('form', { class: 'stack', onsubmit: act(async () => { await post('/elders', { login: login.value }); toast('Староста назначен'); await refresh(); }) },
        h('label', {}, 'Логин ВятГУ', login), h('button', { class: 'btn' }, 'Назначить старосту')));
  }

  const screen = {
    load: () => get('/split'),
    view(d) {
      const subs = Object.entries(d.load), odd = subs.length > 1 && new Set(subs.map(x => x[1])).size > 1;
      return h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Деление на подгруппы'), h('p', { class: 'soft' }, d.grp),
        subs.length > 0 && h('h2', {}, 'Пар лабораторных за семестр'),
        subs.length > 0 && h('div', { class: 'load' }, subs.map(([n, count]) => h('div', {}, h('b', {}, String(count)), h('span', { class: 'soft small' }, `${n} подгруппа`)))),
        odd && h('p', { class: 'soft small' }, 'Разница бывает, когда занятий по предмету нечётное число.'),
        d.subjects.length ? h('p', {}, 'Вуз ставит обе подгруппы на одно время. Приложение делит такие лабораторные по очереди: обе пары одной подгруппе, следующее занятие другой.',
          d.can ? ' Вы староста: нажмите на занятие, чтобы поправить.' : ' Ошибку может поправить староста.')
          : h('p', {}, 'В этом семестре вуз сам развёл подгруппы по разному времени, делить нечего.'),
        d.subjects.map(s => subject(s, d.today, d.can)), d.admin && elders(d.elders));
    },
  };
  /** Подпись в карточке пары. */
  const note = x => x.split && h('p', { class: 'soft small' }, x.split.manual ? `Подгруппу поставил староста ${when(x.split.at)}.` : 'Разделено приложением, староста может поправить.');
  return { screen, note };
}
