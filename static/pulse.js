// «Пульс пары»: анонимные вопросы преподавателю. Помощники приходят из app.js.
export function pulseUi({ h, btn, icon, act, get, post, go, toast, refresh, backBtn, human, me }) {
  const isTeacher = () => me().role === 'teacher';
  const place = q => `${q.subject}, ${human(q.day)} в ${q.start}`;

  /** Один вопрос. after: что перерисовать после ответа. */
  function item(q, after, where) {
    const text = h('textarea', { maxlength: 1000, required: true, class: 'short', 'aria-label': 'Ответ' }, q.answer);
    const send = body => act(async () => { await post('/pulse/' + q.id, body()); await after(); toast(body().hide ? 'Вопрос скрыт' : 'Ответ увидит вся группа'); });
    const form = isTeacher() && h('form', { class: 'stack tight', hidden: q.state === 'answered', onsubmit: send(() => ({ answer: text.value })) }, text,
      h('div', { class: 'row wrap' }, h('button', { class: 'btn main' }, 'Ответить'), btn('Скрыть', send(() => ({ hide: true })))));
    return h('div', { class: 'item' }, h('div', { class: 'grow stack tight' }, h('p', {}, q.text), where && h('p', { class: 'soft small' }, place(q)),
      q.answer ? h('p', { class: 'pre soft' }, 'Ответ: ' + q.answer) : q.mine && h('p', { class: 'soft small' }, 'Преподаватель ещё не ответил, пока вопрос видите только вы.'), form,
      form && q.answer && h('button', { type: 'button', class: 'link', onclick: e => { form.hidden = false; e.currentTarget.remove(); } }, 'Изменить ответ')));
  }

  /** Блок в карточке пары. */
  function block(x) {
    const box = h('section', { class: 'stack tight' });
    const where = { day: x.date, start: x.start, subject: x.subject, sub: x.sub };
    const paint = async () => {
      const { items, refusal } = await get('/pulse?' + new URLSearchParams(where));
      const text = h('input', { required: true, minlength: 5, maxlength: 300, placeholder: 'Что осталось непонятно?', 'aria-label': 'Вопрос' });
      box.replaceChildren(...[(items.length || !isTeacher()) && h('h3', {}, 'Вопросы по паре'),
        items.length && h('div', { class: 'list' }, items.map(q => item(q, paint))),
        !isTeacher() && (refusal ? h('p', { class: 'soft small' }, refusal + '.') : h('form', { class: 'stack tight', onsubmit: act(async () => {
          await post('/pulse', { ...where, text: text.value }); await paint(); toast('Вопрос отправлен без имени');
        }) }, text, h('button', { class: 'btn' }, 'Спросить анонимно'), h('p', { class: 'soft small' }, 'Преподаватель не увидит, кто спросил. Группа увидит вопрос вместе с ответом.')))].filter(Boolean));
    };
    paint().catch(() => { /* без вопросов карточка пары работает как прежде */ });
    return box;
  }

  /** Строка на «Сегодня»: преподавателю новые вопросы, студенту ответы. */
  const rail = list => !list.length ? null : isTeacher()
    ? h('button', { type: 'button', class: 'todo', onclick: () => go('questions') }, icon('bell'), h('span', { class: 'grow line' }, h('b', {}, `Вопросы с пар: ${list.length}`), h('span', { class: 'soft small' }, list[0].text)), icon('next'))
    : h('section', { class: 'list' }, list.map(q => h('div', { class: 'item' }, h('div', { class: 'grow' }, h('p', {}, q.text), h('p', { class: 'pre' }, 'Ответ: ' + q.answer), h('p', { class: 'soft small' }, place(q))),
      h('button', { type: 'button', class: 'icon yes', onclick: act(async () => { await post(`/pulse/${q.id}/seen`); await refresh(); }) }, 'Понятно'))));

  const screen = {
    load: () => get('/pulse/new'),
    view: list => h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Вопросы с пар'), h('p', { class: 'soft' }, 'Имён здесь нет. После ответа вопрос увидит вся группа, скрытый не увидит никто.'),
      list.length ? h('div', { class: 'list' }, list.map(q => item(q, refresh, true))) : h('p', {}, 'Новых вопросов нет. Прошлые остались в карточках пар.')),
  };
  return { block, rail, screen };
}
