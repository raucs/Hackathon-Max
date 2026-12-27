// Свободные аудитории и занятость преподавателей. Помощники приходят из app.js.
export function placesUi({ h, btn, ext, get, go, backBtn, tabs, shift, human, week, mins, mskMinutes, when }) {
  const last = { building: '' }; // корпус помним, пока приложение открыто
  const days = d => { const from = d.day < d.today || d.day > shift(d.today, 13) ? d.day : d.today; return Array.from({ length: 14 }, (_, i) => shift(from, i)); };
  const strip = (d, pick) => {
    const el = h('div', { class: 'days' }, days(d).map(x => h('button', { type: 'button', 'aria-pressed': String(x === d.day), class: x === d.today ? 'now' : '', 'aria-label': human(x), onclick: () => pick(x) },
      h('small', {}, week(x)), h('b', {}, String(+x.slice(8))))));
    requestAnimationFrame(() => { const b = el.querySelector('[aria-pressed=true]'); if (b) el.scrollLeft = b.offsetLeft - el.clientWidth / 2 + 24; });
    return el;
  };
  const source = d => (d.sources || [d.source]).filter(Boolean).length > 0 && [h('p', { class: 'small soft' }, (d.sources || [d.source]).map((x, i) => [i > 0 && ', ', ext(i ? 'вторая кафедра' : 'Таблица на сайте ВятГУ', x)]), `, обновлено ${when(d.updated_at)}`),
    d.stale && h('p', { class: 'small late' }, 'Сайт ВятГУ сейчас не отвечает, это сохранённая копия.')];
  /** Пара, которая идёт или будет следующей. В другой день первая. */
  const nearest = d => { const i = d.day === d.today ? d.slots.findIndex(s => mins(s.end) > mskMinutes()) : 0; return i < 0 ? d.slots.length - 1 : i; };
  const taken = (r, from, to) => [...new Set(r.busy.slice(from, to + 1).filter(Boolean))].join('; ');
  const until = (r, i, slots) => { const n = r.busy.findIndex((x, j) => j > i && x); return n < 0 ? 'до конца дня' : `до ${slots[n].start}`; };

  function rooms(d, args) {
    const open = more => go('places', { ...args, building: d.building, day: d.day, ...more }, true);
    const at = Number.isInteger(args.slot) && args.slot >= 0 && args.slot < d.slots.length ? args.slot : nearest(d), slot = d.slots[at];
    const end = Number.isInteger(args.last) && args.last > at && args.last < d.slots.length ? args.last : at, several = end > at; // нужна на несколько пар подряд
    const free = slot ? d.rooms.filter(r => !taken(r, at, end)) : [], busy = slot ? d.rooms.filter(r => taken(r, at, end)) : [];
    return [
      h('label', {}, 'Корпус', h('select', { onchange: e => { last.building = e.target.value; open({ building: e.target.value }); } },
        d.buildings.map(b => h('option', { value: b, selected: b === d.building }, `Корпус ${b}${d.address[b] ? `, ${d.address[b]}` : ''}`)))),
      strip(d, day => open({ day, slot: undefined, last: undefined })),
      !slot ? h('p', {}, 'На этот день таблицы занятости нет, поэтому сказать, что свободно, нельзя.') : [
        h('div', { class: 'span' },
          h('label', {}, 'С пары', h('select', { onchange: e => open({ slot: +e.target.value, last: several ? Math.max(end, +e.target.value) : undefined }) }, d.slots.map((s, i) => h('option', { value: i, selected: i === at }, `${s.start}–${s.end}`)))),
          h('label', {}, 'По пару', h('select', { onchange: e => open({ slot: at, last: +e.target.value }) }, d.slots.slice(at).map((s, i) => h('option', { value: at + i, selected: at + i === end }, `${s.start}–${s.end}`))))),
        d.day === d.today && mins(d.slots[d.slots.length - 1].end) <= mskMinutes() && h('p', { class: 'soft' }, 'Пары на сегодня закончились. Чтобы узнать про другой день, выберите его выше.'),
        h('section', {}, h('h2', {}, `${several ? `Свободны ${slot.start}–${d.slots[end].end}` : 'Свободны'}: ${free.length}`),
          free.length ? h('div', { class: 'list' }, free.map(r => h('div', { class: 'item' }, h('b', { class: 'grow' }, r.name), h('span', { class: 'tag l-strong' }, until(r, end, d.slots))))) : h('p', {}, several ? 'На все эти пары подряд свободной аудитории в корпусе нет.' : 'На эту пару свободных аудиторий в корпусе нет.')),
        busy.length > 0 && h('details', {}, h('summary', {}, `Заняты: ${busy.length}`), h('div', { class: 'list' }, busy.map(r => h('div', { class: 'item' }, h('b', {}, r.name), h('span', { class: 'grow small soft' }, taken(r, at, end)))))),
        h('p', { class: 'small soft' }, 'Свободна значит, что в расписании ВятГУ на это время ничего не стоит. Собрания, ремонт и закрытую дверь расписание не показывает. Спортзалов и кабинетов, которых нет в таблице вуза, здесь тоже нет.')],
      source(d)];
  }

  function search() {
    const out = h('div', { class: 'list' }), note = h('p', { class: 'small soft', role: 'status' });
    let timer, turn = 0;
    const find = async () => {
      const q = input.value.trim(), mine = ++turn;
      if (q.length < 2) { out.replaceChildren(); note.textContent = 'Введите хотя бы две буквы фамилии.'; return; }
      try {
        const r = await get('/places/teachers?q=' + encodeURIComponent(q));
        if (mine !== turn) return;
        out.replaceChildren(...r.items.map(t => h('button', { type: 'button', class: 'item', onclick: () => go('places', { tab: 'teachers', name: t.name }) },
          h('span', { class: 'grow' }, t.name, h('span', { class: 'soft small block' }, t.departments.join('; '))))));
        const part = r.ready < r.total;
        note.textContent = [!r.items.length && (part ? 'Пока не нашли.' : 'Такого преподавателя нет в расписании на эти две недели.'), part && `Загружено кафедр: ${r.ready} из ${r.total}, остальные ещё загружаются.`].filter(Boolean).join(' ');
        const again = () => { if (input.isConnected) timer = setTimeout(() => document.hidden ? again() : find(), 5000); }; // свёрнутое приложение сеть не тратит
        if (part) again();
      } catch (e) { if (mine === turn) { out.replaceChildren(); note.textContent = e.message; } }
    };
    const input = h('input', { type: 'search', placeholder: 'Фамилия преподавателя', 'aria-label': 'Фамилия преподавателя', maxlength: 60, oninput: () => { clearTimeout(timer); timer = setTimeout(find, 250); } });
    note.textContent = 'Покажем, когда у преподавателя пары и в какой аудитории его найти.';
    return [input, note, out];
  }

  function teacher(d, args) {
    const now = d.day === d.today ? mskMinutes() : -1;
    return [
      h('div', {}, h('h2', {}, d.name), h('p', { class: 'soft small' }, d.departments.join('; '))),
      strip(d, day => go('places', { ...args, day }, true)),
      !d.slots.length ? h('p', {}, 'На этот день таблицы занятости нет.') : [
        !d.slots.some(s => s.lessons.length) ? h('p', {}, 'В этот день пар нет.') :
        h('div', { class: 'list' }, d.slots.map(s => h('div', { class: 'item' + (now >= mins(s.start) && now < mins(s.end) ? ' isnow' : '') },
          h('b', {}, s.start), s.lessons.length ? h('span', { class: 'grow' }, s.lessons.map(x => h('span', { class: 'block' }, x.room && h('b', {}, x.room + ' '), x.text))) : h('span', { class: 'grow soft' }, 'Пары нет'))))],
      h('p', { class: 'small soft' }, 'Нет пары не значит, что преподаватель на месте: расписание этого не показывает.'),
      source(d)];
  }

  const screen = {
    tab: 'directory',
    async load({ tab, building, day, name }) {
      const date = day ? '&day=' + day : '';
      try {
        if (name) return { teacher: await get(`/places/teacher?name=${encodeURIComponent(name)}${date}`) };
        if (tab === 'teachers') return {};
        const [rooms, dir] = await Promise.all([get(`/places/rooms?building=${encodeURIComponent(building || last.building)}${date}`), get('/directory')]);
        return { rooms: { ...rooms, address: Object.fromEntries(dir.buildings.map(b => [b.n, b.address])) } };
      } catch (e) {
        if (e.status !== 503) throw e;
        return { missing: e.message };
      }
    },
    view: (d, args) => h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Кто и что свободно'),
      !args.name && tabs('Что искать', [['rooms', 'Аудитории'], ['teachers', 'Преподаватели']], args.tab || 'rooms', tab => go('places', { tab }, true)),
      d.missing ? [h('p', {}, `${d.missing}. Сохранённой копии нет, поэтому свободное показать не можем.`), btn('Повторить', () => go('places', args, true), 'main')]
        : d.teacher ? teacher(d.teacher, args) : d.rooms ? rooms(d.rooms, args) : search()),
  };
  return { screen };
}
