// Сроки сдачи: ближайший на «Сегодня», весь список отдельным экраном. Помощники приходят из app.js.
export function deadlinesUi({ h, btn, icon, act, api, get, post, go, ask, toast, refresh, backBtn, plural, when, shortGroup, me }) {
  const isTeacher = () => me().role === 'teacher';
  const left = d => {
    const days = Math.floor((d.until_at * 1000 - Date.now()) / 864e5);
    return d.late ? 'срок прошёл' : days < 1 ? 'меньше суток' : plural(days, 'день', 'дня', 'дней');
  };

  /** Строка на «Сегодня»: ближайшее несданное. */
  const rail = list => {
    const open = list.filter(d => !d.done);
    return !isTeacher() && open.length > 0 && h('button', { type: 'button', class: 'todo', onclick: () => go('deadlines') }, icon('check'),
      h('span', { class: 'grow line' }, h('b', {}, open[0].late ? 'Срок сдачи прошёл' : left(open[0]) === 'меньше суток' ? 'Сдать: осталось меньше суток' : `Сдать через ${left(open[0])}`), h('span', { class: 'soft small' }, open.length > 1 ? `${open[0].title} и ещё ${open.length - 1}` : open[0].title)), icon('next'));
  };

  const row = d => h('div', { class: 'item' + (d.done ? ' isdone' : '') }, h('div', { class: 'grow' }, h('p', {}, d.title),
    h('p', { class: 'soft small' }, `${d.subject}, ${d.host ? d.groups.map(shortGroup).join(', ') : d.teacher}`),
    h('p', { class: 'small' + (d.late && !d.done ? ' late' : '') }, `До ${when(d.until_at)}${d.done ? ', сдано' : `, ${left(d)}`}${d.host ? `. Отметили сдачу: ${d.count}` : ''}`)),
  d.host ? h('button', { type: 'button', class: 'icon', onclick: () => ask('Удалить срок?', d.title, 'Удалить', async () => { await api('DELETE', '/deadlines/' + d.id); await refresh(); }) }, 'Удалить')
    : h('button', { type: 'button', class: 'icon yes', onclick: act(async () => { await post('/deadlines/' + d.id, { done: !d.done }); await refresh(); }) }, d.done ? 'Вернуть' : 'Сдал'));

  const screen = {
    load: async () => ({ list: await get('/deadlines'), groups: isTeacher() ? await get('/coursework/groups') : [] }),
    view({ list, groups }, a) {
      const subject = h('input', { required: true, minlength: 2, maxlength: 120, value: a.subject || '', placeholder: 'Например, Программирование', list: 'dlsubjects' }), known = h('datalist', { id: 'dlsubjects' });
      if (isTeacher()) get('/receptions/groups').then(rows => known.append(...[...new Set(rows.flatMap(g => g.subjects || []))].sort().map(s => h('option', { value: s })))).catch(() => { /* предмет вписывают сами */ });
      const title = h('input', { required: true, minlength: 3, maxlength: 200, value: a.title || '', placeholder: 'Например, отчёт по лабораторной 3' });
      const iso = n => new Date(Date.now() + 3 * 36e5 + n * 864e5).toISOString().slice(0, 10);
      const day = h('input', { type: 'date', required: true, min: iso(0), value: iso(7) }), start = h('input', { type: 'time', required: true, value: '23:59' });
      const boxes = groups.map(g => [g, h('input', { type: 'checkbox', checked: a.groups ? a.groups.includes(g) : true })]);
      return h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Сроки сдачи'),
        list.length ? h('div', { class: 'list' }, [...list].sort((x, y) => x.done - y.done).map(row)) : h('p', {}, isTeacher() ? 'Вы ещё не ставили сроков.' : 'Преподаватели пока не поставили сроков.'),
        !isTeacher() && list.length > 0 && h('p', { class: 'soft small' }, 'Отметка «Сдал» для вас. Работу принимает преподаватель.'),
        groups.length > 0 && h('form', { class: 'stack', onsubmit: act(async () => {
          const chosen = boxes.filter(([, x]) => x.checked).map(([g]) => g);
          if (!chosen.length) { toast('Отметьте хотя бы одну группу'); return; }
          await post('/deadlines', { subject: subject.value, title: title.value, groups: chosen, day: day.value, start: start.value });
          await go('deadlines', {}, true); toast('Срок поставлен, группа видит его на «Сегодня»');
        }) }, h('h2', {}, 'Поставить срок'), h('label', {}, 'Предмет', subject, known), h('label', {}, 'Что сдать', title),
        h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Группы'), boxes.map(([g, x]) => h('label', { class: 'check' }, x, shortGroup(g)))),
        h('label', {}, 'Дата', day), h('label', {}, 'Время', start), h('button', { class: 'btn main' }, 'Поставить срок')));
    },
  };
  return { screen, rail };
}
