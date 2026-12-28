// Темы курсовых: выбор до срока, своя тема, жребий. Помощники приходят из app.js.
export function courseworkUi({ h, btn, icon, act, api, get, post, go, back, sheet, ask, toast, refresh, backBtn, plural, when, shortGroup, verify, me }) {
  const WISHES = 3;
  const groups = w => w.groups.map(shortGroup).join(', ');
  const lines = t => t.split('\n').map(s => s.replace(/^\s*(?:\d+[.)]|[-–—•*])\s*/, '').trim()).filter(Boolean); // список копируют вместе с номерами
  const status = w => w.host
    ? w.state === 'open' ? `Выбрали: ${w.people_count}, срок до ${when(w.until_at)}` : w.state === 'closed' ? 'Срок вышел, проведите жребий' : 'Темы распределены'
    : w.mine ? `Ваша тема: ${w.mine_title}` : w.state === 'open' ? w.wishes.length ? `Вы отметили ${plural(w.wishes.length, 'тему', 'темы', 'тем')}, менять можно до ${when(w.until_at)}` : `Выберите до ${when(w.until_at)}`
      : w.state === 'closed' ? 'Выбор закрыт, скоро жребий' : 'Возьмите свободную тему';

  function list(rows) {
    const teacher = me().role === 'teacher';
    return [backBtn(), h('h1', {}, 'Темы курсовых'),
      rows.length ? h('div', { class: 'list' }, rows.map(w => h('button', { type: 'button', class: 'item', onclick: () => go('coursework', { code: w.code }) },
        h('span', { class: 'grow' }, h('span', { class: 'title' }, w.subject), h('span', { class: 'soft small block' }, teacher ? groups(w) : w.teacher), h('span', { class: 'small block' }, status(w))),
        w.waiting > 0 && h('span', { class: 'tag' }, `${w.waiting} на ответ`), icon('next'))))
        : h('p', {}, teacher ? 'Опубликуйте список тем: его увидят все выбранные группы.' : 'Преподаватель ещё не опубликовал темы.'),
      teacher && btn('Опубликовать темы', () => go('newCoursework'), 'main wide'),
      h('h2', {}, 'Как распределяются темы'),
      h('p', {}, 'До срока студент отмечает до трёх тем по желанию или предлагает свою. Время выбора не влияет. После срока жребий ставит всех по порядку, и каждый получает первую свободную тему из своего списка. Жребий можно пересчитать самому.')];
  }

  /** Студент отмечает темы по порядку: первая отмеченная самая желанная. */
  function choose(w) {
    let picked = w.wishes.filter(id => w.topics.some(t => t.id === id && !t.taken));
    const free = w.topics.filter(t => t.state === 'ok' && !t.taken), save = btn('', act(async () => {
      await post(`/coursework/${w.code}/wishes`, { topics: picked }); await refresh(); toast(picked.length ? 'Выбор сохранён' : 'Выбор снят');
    }), 'main wide');
    const rows = free.map(t => {
      const n = h('span', { class: 'n' });
      const b = h('button', { type: 'button', class: 'item', onclick: () => {
        if (picked.includes(t.id)) picked = picked.filter(x => x !== t.id);
        else if (picked.length < WISHES) picked.push(t.id);
        else { toast('Можно отметить до трёх тем. Снимите одну из них'); return; }
        paint();
      } }, n, h('span', { class: 'grow' }, t.title));
      return { t, n, b };
    });
    const paint = () => {
      for (const { t, n, b } of rows) { const at = picked.indexOf(t.id); n.textContent = at < 0 ? '' : String(at + 1); b.setAttribute('aria-pressed', String(at >= 0)); }
      save.disabled = String(picked) === String(w.wishes);
      save.textContent = !picked.length && w.wishes.length ? 'Снять выбор' : save.disabled && picked.length ? 'Выбор сохранён' : 'Сохранить выбор';
    };
    paint();
    return h('section', { class: 'stack tight' }, h('h2', {}, 'Отметьте до трёх тем'), h('p', { class: 'soft small' }, 'Первой нажмите ту, которую хотите больше всего.'),
      h('div', { class: 'list wishes' }, rows.map(r => r.b)), save);
  }

  const propose = w => {
    const input = h('input', { required: true, minlength: 3, maxlength: 200, placeholder: 'Название темы' });
    const wait = w.topics.find(t => t.own && t.state === 'wait'), no = w.topics.filter(t => t.own && t.state === 'no');
    return h('section', { class: 'stack tight' }, h('h2', {}, 'Своя тема'),
      no.map(t => h('p', { class: 'soft' }, `Преподаватель не одобрил: ${t.title}.`)),
      wait ? [h('p', {}, `${wait.title}. Ждёт ответа преподавателя.`), btn('Забрать предложение', act(async () => { await api('DELETE', `/coursework/${w.code}/topics/${wait.id}`); await refresh(); }), 'quiet')]
        : h('form', { class: 'stack', onsubmit: act(async () => { await post(`/coursework/${w.code}/propose`, { title: input.value }); await refresh(); toast('Тема отправлена преподавателю'); }) },
          h('label', {}, 'Название', input, h('small', {}, 'Если преподаватель одобрит, тема ваша без жребия.')), h('button', { class: 'btn' }, 'Предложить')));
  };

  const big = (a, c) => h('div', { role: 'status' }, h('h2', {}, a), h('p', { class: 'soft' }, c));
  const student = w => w.mine ? big(w.mine_title, 'Ваша тема, она закреплена за вами.')
    : w.state === 'open' ? [choose(w), propose(w)]
      : w.state === 'closed' ? big('Выбор закрыт', w.wishes.length ? 'Ваши темы записаны. Скоро преподаватель проведёт жребий.' : 'Вы не отметили темы. После жребия можно взять свободную.')
        : [h('section', { class: 'stack tight' }, h('h2', {}, 'Возьмите свободную тему'), h('p', { class: 'soft' }, w.wishes.length ? 'Темы, которые вы отметили, достались другим.' : 'Вы не отмечали темы до срока.'),
          h('div', { class: 'list' }, w.topics.filter(t => t.state === 'ok' && !t.taken).map(t => h('div', { class: 'item' }, h('span', { class: 'grow' }, t.title),
            btn('Взять', () => ask('Взять эту тему?', `${t.title}. Поменять её потом нельзя.`, 'Взять', async () => { await post(`/coursework/${w.code}/take`, { topic: t.id }); await refresh(); toast('Тема ваша'); }, 'main')))))), propose(w)];

  function teacher(w) {
    const number = h('input', { inputmode: 'numeric', pattern: '[0-9]{1,18}', required: true, placeholder: 'Например, 2612' });
    const more = h('textarea', { required: true, class: 'short', placeholder: 'Каждая с новой строки' });
    const reply = (t, ok) => act(async () => { await post(`/coursework/${w.code}/topics/${t.id}`, { ok }); await refresh(); toast(ok ? 'Тема закреплена за студентом' : 'Отказ отправлен'); });
    const asked = w.topics.filter(t => t.state === 'wait');
    return [asked.length > 0 && h('section', { class: 'stack tight' }, h('h2', {}, 'Студенты предлагают'), h('div', { class: 'list' }, asked.map(t => h('div', { class: 'item' },
      h('div', { class: 'grow' }, h('p', {}, t.title), h('p', { class: 'soft small' }, t.by), h('div', { class: 'row wrap' }, btn('Одобрить', reply(t, true), 'main'), btn('Отказать', reply(t, false))))))) ),
    w.state === 'open' && h('section', { class: 'stack tight' }, h('p', {}, `Выбрали: ${w.people_count}. Срок до ${when(w.until_at)}.`),
      btn('Закрыть выбор сейчас', () => ask('Закрыть выбор?', 'После этого студенты не смогут менять темы. Останется провести жребий.', 'Закрыть', async () => { await post(`/coursework/${w.code}/close`); await refresh(); }, 'main'), 'main')),
    w.state === 'closed' && h('section', { class: 'stack tight' }, h('h2', {}, 'Жребий'), h('form', { class: 'stack', onsubmit: act(async () => { await post(`/coursework/${w.code}/draw`, { number: number.value }); await refresh(); toast('Темы распределены'); }) },
      h('label', {}, 'Попросите кого-нибудь назвать число', number), h('button', { class: 'btn main' }, 'Распределить темы'))),
    w.state !== 'done' && btn('Продлить срок на сутки', act(async () => { await post(`/coursework/${w.code}/extend`); await refresh(); toast('Срок продлён'); })),
    h('details', {}, h('summary', {}, 'Добавить темы'), h('form', { class: 'stack', onsubmit: act(async () => { const r = await post(`/coursework/${w.code}/topics`, { topics: lines(more.value) }); await refresh(); toast(`Добавлено: ${r.added}`); }) },
      h('label', {}, 'Новые темы', more), h('button', { class: 'btn' }, 'Добавить')))];
  }

  const topicList = w => h('section', {}, h('h2', {}, 'Темы'), h('div', { class: 'list' }, w.topics.filter(t => t.state === 'ok').map(t => h('div', { class: 'item' + (t.me ? ' mine' : '') },
    h('div', { class: 'grow' }, h('p', {}, t.title), h('p', { class: 'soft small' }, t.who || (t.taken ? 'Занята' : w.state === 'done' ? 'Свободна' : t.first ? `Первой выбрали: ${t.first}` : 'Пока не выбрали'))),
    w.host && !t.taken && h('button', { type: 'button', class: 'icon', onclick: () => ask('Убрать тему?', t.title, 'Убрать', async () => { await api('DELETE', `/coursework/${w.code}/topics/${t.id}`); await refresh(); }) }, 'Убрать')))));

  const proof = w => {
    const name = id => w.topics.find(t => t.id === id)?.title || 'убранная тема', drawn = w.entries.filter(e => e.drawn_pos);
    return h('details', { class: 'gap' }, h('summary', {}, 'Проверить жребий'), h('div', { class: 'stack small' },
      h('p', {}, 'Секрет загадан, когда темы опубликовали. Его отпечаток виден с самого начала:'), h('code', { class: 'hash' }, w.commitment),
      w.state !== 'done' ? h('p', { class: 'soft' }, 'После жребия секрет раскроется, и порядок можно будет пересчитать.')
        : [h('p', {}, `Названное число: ${w.number}. Раскрытый секрет:`), h('code', { class: 'hash' }, w.secret),
          h('ol', {}, drawn.map(e => h('li', {}, `${e.name}${e.me ? ' (вы)' : ''}. Просил: ${e.wishes.map(name).join('; ')}. Тема: ${e.topic ? name(e.topic) : 'не досталась'}.`))),
          btn('Пересчитать порядок', act(() => verify(w, 'Каждый получает первую свободную тему из своего списка.')))]));
  };

  const screen = {
    tab: 'directory',
    load: ({ code }) => get('/coursework' + (code ? '/' + code : '')),
    view: w => h('div', { class: 'stack' }, Array.isArray(w) ? list(w) : [backBtn(), h('h1', {}, w.subject), h('p', { class: 'soft' }, `Темы курсовых, ${w.host ? groups(w) : w.teacher}`),
      w.host ? teacher(w) : student(w), (w.host || w.state !== 'open') && topicList(w), proof(w),
      w.host && btn('Удалить список', () => ask('Удалить список тем?', 'Темы и выбор студентов исчезнут у всех.', 'Удалить', async () => { await api('DELETE', '/coursework/' + w.code); back(); }), 'quiet')]),
  };

  const create = {
    tab: 'directory',
    load: () => get('/coursework/groups'),
    view(mine) {
      const subject = h('input', { list: 'cwsubjects', required: true, minlength: 2, maxlength: 120, placeholder: 'Например, Программирование' });
      const known = h('datalist', { id: 'cwsubjects' }); // подсказки берутся из расписания, форма их не ждёт
      get('/receptions/groups').then(rows => known.append(...[...new Set(rows.flatMap(g => g.subjects || []))].sort().map(s => h('option', { value: s })))).catch(() => { /* без расписания предмет вписывают сами */ });
      const boxes = mine.map(g => [g, h('input', { type: 'checkbox', checked: true })]);
      const text = h('textarea', { required: true, placeholder: 'Каждая тема с новой строки' });
      const iso = days => new Date(Date.now() + 3 * 36e5 + days * 864e5).toISOString().slice(0, 10);
      const day = h('input', { type: 'date', required: true, min: iso(0), value: iso(7) }), start = h('input', { type: 'time', required: true, value: '18:00' });
      return h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Опубликовать темы'), mine.length ? h('form', { class: 'stack', onsubmit: act(async () => {
        const chosen = boxes.filter(([, x]) => x.checked).map(([g]) => g);
        if (!chosen.length) { toast('Отметьте хотя бы одну группу'); return; }
        const r = await post('/coursework', { subject: subject.value, groups: chosen, topics: lines(text.value), day: day.value, start: start.value });
        await go('coursework', { code: r.code }, true); toast('Темы опубликованы, группам пришло объявление');
      }) }, h('label', {}, 'Предмет', subject, known),
      h('div', { class: 'stack tight' }, h('span', { class: 'lab' }, 'Группы'), boxes.map(([g, x]) => h('label', { class: 'check' }, x, shortGroup(g)))),
      h('label', {}, 'Темы', text, h('small', {}, 'Можно вставить готовый список, номера уберутся сами.')),
      h('label', {}, 'Выбирать до', day), h('label', {}, 'Время', start), h('button', { class: 'btn main' }, 'Опубликовать')) : h('p', {}, 'Сначала выберите свою группу в профиле.'));
    },
  };
  return { screen, create };
}
