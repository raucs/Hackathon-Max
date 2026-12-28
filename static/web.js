// Граф «от центра»: учёба, предметы, месяцы или общие темы, сами лекции. Ветки раскрываются по нажатию.
// Поведение повторяет Juggl, открытый плагин для Obsidian. Его код под GPL-3.0, поэтому здесь ни строки из него:
// всё написано заново на Cytoscape.js (лицензия MIT, файл cytoscape-LICENSE.txt).
const MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
const FONT = 'Onest, system-ui, sans-serif', PACK = 8, FOUND = 40;
const ROOM = 44, ROOM_WIDE = 110; // сколько узлов держим раскрытыми на телефоне и на широком экране
const GUESTS = 4, ROADS = 14; // сколько связанных тем показываем из свёрнутых предметов и сколько связей между предметами рисуем сразу
const calm = matchMedia('(prefers-reduced-motion: reduce)'), touch = matchMedia('(pointer: coarse)');
const PARTS = [['strong', '#16804A'], ['ok', '#F09A00'], ['gap', '#D3261B'], ['', '#CDD3DC']];
const LINE = '#D5D9DF', DOT = '#565C66', PALE = '#8D97A6', BLUE = '#0050B2';

/**
 * Делит лекции курса на группы по общей теме. Порядок курса сохраняется, граница проходит там, где она рвёт меньше связей.
 * Имя группы: понятие, общее для половины её лекций или больше, а если такого нет, первая лекция.
 */
function themes(row, links) {
  const at = new Map(row.map((n, i) => [n.id, i])), near = links.filter(l => at.has(l.a) && at.has(l.b) && l.kind !== 'course').map(l => ({ from: Math.min(at.get(l.a), at.get(l.b)), to: Math.max(at.get(l.a), at.get(l.b)), why: l.why }));
  const inside = (i, j) => near.filter(l => l.from >= i && l.to < j), want = Math.ceil(row.length / Math.ceil(row.length / PACK));
  const best = [{ score: 0, from: 0 }];
  for (let j = 1; j <= row.length; j++) for (let i = Math.max(0, j - PACK); i <= j - Math.min(3, row.length); i++) {
    if (!best[i]) continue;
    const score = best[i].score + inside(i, j).length - Math.abs(j - i - want) * 0.5;
    if (!best[j] || score > best[j].score) best[j] = { score, from: i };
  }
  const out = [], used = new Set();
  for (let j = row.length; j > 0; j = best[j].from) out.unshift([best[j].from, j]);
  return out.map(([i, j]) => {
    const count = new Map();
    for (const l of inside(i, j)) for (const w of l.why) count.set(w, (count.get(w) || new Set()).add(l.from).add(l.to));
    const [word, about] = [...count].filter(([w]) => !used.has(w)).sort((a, b) => b[1].size - a[1].size)[0] || [];
    const common = about?.size > 2 && about.size * 2 >= j - i; // понятие должно быть хотя бы у половины группы
    if (common) used.add(word);
    return { own: row.slice(i, j), title: common ? word[0].toUpperCase() + word.slice(1) : `${row[i].title} и ещё ${j - i - 1}` };
  });
}

/** Папки и лекции одним деревом. Месяцы только там, где дата известна, остальные лекции по общим темам. */
function grow(nodes, links, { terms, subject }) {
  const all = new Map(), order = [];
  const add = (id, parent, title, more = {}) => {
    const n = { id, parent, title, kids: [], ...more };
    all.set(id, n); order.push(n);
    if (parent) all.get(parent).kids.push(n);
    return n;
  };
  add('root', null, subject || 'Учёба', { folder: 'root', subject });
  const inOrder = (a, b) => (a.day || '').localeCompare(b.day || '') || a.ord - b.ord || a.id - b.id;
  const lectures = (s, own, parent) => {
    const dated = own.filter(n => n.day).sort(inOrder), rest = own.filter(n => !n.day).sort((a, b) => a.ord - b.ord || a.id - b.id);
    const leaf = (n, under) => add('m' + n.id, under, n.day ? `${n.day.slice(8)}.${n.day.slice(5, 7)} ${n.title}` : n.title, { lecture: n });
    if (own.length <= PACK) return [...dated, ...rest].forEach(n => leaf(n, parent)); // тем немного: месяцы только добавили бы лишнее нажатие
    for (const m of [...new Set(dated.map(n => n.day.slice(0, 7)))]) {
      const id = `g:${s}|${m}`;
      add(id, parent, `${MONTHS[m.slice(5) - 1]} ${m.slice(0, 4)}`, { folder: 'group', subject: s });
      dated.filter(n => n.day.startsWith(m)).forEach(n => leaf(n, id));
    }
    if (rest.length <= PACK) return rest.forEach(n => leaf(n, parent));
    for (const { own, title } of themes(rest, links)) {
      const id = `g:${s}|${own[0].id}`;
      add(id, parent, title, { folder: 'group', subject: s });
      own.forEach(n => leaf(n, id));
    }
  };
  if (subject) { lectures(subject, nodes, 'root'); return all; }
  const bySubject = (own, parent) => {
    const names = [...new Set(own.map(n => n.subject))];
    if (names.length > 14) names.sort((a, b) => a.localeCompare(b, 'ru')); // много предметов раскладываем по алфавиту на части
    const size = names.length > 14 ? Math.ceil(names.length / Math.ceil(names.length / PACK)) : names.length;
    for (let i = 0; i < names.length; i += size) {
      const part = names.slice(i, i + size), under = names.length > 14 ? `a:${parent}|${i}` : parent;
      const letters = s => s.slice(0, 3).replace(/[^а-яёa-z]+$/i, '');
      if (under !== parent) add(under, parent, `${letters(part[0])} – ${letters(part.at(-1))}`, { folder: 'part' });
      for (const s of part) {
        const id = `s:${s}` + (parent === 'root' ? '' : '|' + parent);
        add(id, under, s, { folder: 'subject', subject: s });
        lectures(s, own.filter(n => n.subject === s), id);
      }
    }
  };
  if (!terms.length) bySubject(nodes, 'root');
  for (const [term, title] of terms) {
    const own = nodes.filter(n => n.term === term);
    if (own.length) { add('t:' + term, 'root', title, { folder: 'term' }); bySubject(own, 't:' + term); }
  }
  return all;
}

const pen = document.createElement('canvas').getContext('2d');
/** Подпись в несколько строк и место, которое она займёт. Полностью название видно у темы под курсором. */
function caption(n) {
  const loud = n.folder, size = n.folder === 'root' ? 13 : loud ? 11 : 12, room = loud ? 124 : 116, max = loud ? 4 : 2;
  pen.font = `${loud ? 600 : 500} ${size}px ${FONT}`;
  const wide = t => pen.measureText(t).width, lines = [''];
  for (const w of (loud ? n.title.toUpperCase() : n.title).split(' ')) {
    if (lines.at(-1) && wide(lines.at(-1) + ' ' + w) > room) lines.push(w);
    else lines[lines.length - 1] = (lines.at(-1) + ' ' + w).trim();
  }
  n.full = lines.join('\n');
  if (lines.length > max) { lines.length = max; lines[max - 1] = lines[max - 1].replace(/[\s.,:;–-]+$/, '') + '…'; }
  n.r = { root: 13, term: 13, subject: 14, part: 11, group: 10 }[n.folder] || 7;
  n.size = size; n.text = lines.join('\n');
  n.w = Math.max(...lines.map(wide)) + 6; n.h = lines.length * size * 1.2 + 3;
}

const saved = new Map(); // состояние каждой карты: раскрытое, места, закреплённое. Обновление экрана его не сбрасывает
let slow = 0; // сколько раз подряд телефон не успел за анимацией: после двух ветки раскрываются без неё
function clock() {
  const from = performance.now();
  let frames = 0;
  const step = () => { frames++; if (performance.now() - from < 360) requestAnimationFrame(step); else slow = frames < 9 ? slow + 1 : 0; };
  requestAnimationFrame(step);
}
let engine = null, live = null;
export const loadEngine = () => (engine ||= import('./cytoscape.js').then(m => m.default).catch(e => { engine = null; throw e; }));

export function drawWeb(box, data, { key, terms = [], subject = '', selected = null, filter = '', layout = 'rays', onSelect, onState, onError, onFold = () => {}, inset }) {
  const all = grow(data.nodes, data.links, { terms, subject });
  for (const n of all.values()) caption(n);
  const small = data.nodes.length <= 26;
  const first = !saved.has(key);
  if (first) saved.set(key, { open: new Set(['root', ...(small ? [...all.values()].filter(n => n.folder).map(n => n.id) : [])]), extra: new Set(), hidden: new Set(), pins: new Map(), at: new Map(), layout });
  const st = saved.get(key);
  const lecture = id => (id == null ? null : 'm' + id);
  let pick = selected == null ? null : lecture(selected), cy = null, map = null, gone = false, over = null, leaving = 0, wheel = null, settle = 0, guests = new Set(), broken = false, wired = false, calling = null;
  if (pick && all.has(pick) && st.shown !== selected) for (let p = all.get(pick).parent; p; p = all.get(p).parent) st.open.add(p); // тема, к которой пришли, видна сразу

  const subjectOf = new Map(data.nodes.map(n => [n.id, n.subject]));
  /** Связи между темами разных предметов, сильные первыми. Соседство в курсе связью не считается. */
  const across = data.links.filter(l => l.kind !== 'course' && subjectOf.has(l.a) && subjectOf.has(l.b) && subjectOf.get(l.a) !== subjectOf.get(l.b)).sort((a, b) => b.score - a.score);
  /** Темы других предметов, которые выбранная тема показывает рядом с собой, даже если их ветки свёрнуты. */
  const guestsOf = id => {
    const m = id && all.get(id)?.lecture;
    return new Set(!m ? [] : across.filter(l => l.a === m.id || l.b === m.id).slice(0, GUESTS).map(l => 'm' + (l.a === m.id ? l.b : l.a)).filter(x => !st.hidden.has(x)));
  };
  guests = guestsOf(pick);

  /** Что сейчас на экране. Вместе с найденным показываем путь к нему. */
  function visible() {
    const out = new Set(), withPath = id => { for (let n = all.get(id); n; n = all.get(n.parent)) out.add(n.id); };
    const words = filter.toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length) {
      const fits = n => n.lecture && words.every(w => (n.title + ' ' + n.lecture.subject).toLowerCase().includes(w));
      [...all.values()].filter(fits).slice(0, FOUND).forEach(n => withPath(n.id));
      out.add('root');
    } else {
      const walk = n => { if (st.hidden.has(n.id)) return; out.add(n.id); if (st.open.has(n.id)) n.kids.forEach(walk); };
      walk(all.get('root'));
      for (const id of [...st.extra, ...guests, ...(pick && all.get(pick)?.lecture ? [pick] : [])]) if (all.has(id) && !st.hidden.has(id)) withPath(id);
    }
    return [...all.values()].filter(n => out.has(n.id));
  }
  /** Раскрытого больше, чем помещается: сворачиваем ветки, которые открыли раньше других. Ветка keep и путь к ней остаются. */
  function tidy(keep) {
    const room = W() < 700 ? ROOM : ROOM_WIDE, folded = [];
    while (visible().length > room) {
      if (st.extra.size) { st.extra.delete(st.extra.values().next().value); continue; }
      const old = [...st.open].map(id => all.get(id)).find(n => n && n.id !== 'root' && !(keep && (inside(keep, n.id) || inside(n.id, keep))) && !n.kids.some(k => st.open.has(k.id)));
      if (!old) break;
      st.open.delete(old.id); folded.push(old.title);
    }
    if (folded.length) onFold(folded);
  }

  // ---------- раскладки ----------
  const W = () => box.clientWidth, H = () => box.clientHeight;
  /**
   * Лучи от центра. У каждой ветки свой сектор: раскрытая получает больше места и отъезжает от центра, пока не перестанет
   * задевать соседей. Раскладка зависит только от раскрытого, поэтому картинка не запутывается со временем.
   */
  function rays(list, hold) {
    const shown = new Set(list.map(n => n.id)), kids = n => n.kids.filter(k => shown.has(k.id));
    const tall = Math.sqrt(Math.max(0.6, Math.min(1.5, (H() - inset().top - inset().bottom) / Math.max(1, W() - inset().right)))), kx = 1 / tall, ky = tall; // лучи тянутся по форме экрана
    let anchor = null;
    for (let n = all.get(hold); n; n = all.get(n.parent)) if (n.parent === 'root' && st.at.has(n.id) && st.at.has('root')) {
      const p = st.at.get(n.id), c = st.at.get('root');
      anchor = { n, a: Math.atan2((p.y - c.y) / ky, (p.x - c.x) / kx) };
    }
    const box = n => [-n.w / 2, -n.r, n.w / 2, n.r + n.h];
    const clash = (a, b, x, y, gap) => a.some(p => b.some(q => p[0] + x < q[2] + gap && p[2] + x > q[0] - gap && p[1] + y < q[3] + gap && p[3] + y > q[1] - gap));
    /** Ветка вокруг своего узла: места детей и занятые прямоугольники, всё относительно узла. */
    function branch(n, out) {
      const own = kids(n), at = new Map([[n.id, { x: 0, y: 0 }]]);
      let taken = [box(n)];
      if (!own.length) return { at, taken };
      const top = out == null, weight = k => { const c = kids(k).length; return c ? (top ? 1.6 + c * 0.32 : 1.6 + c * 0.2) : 1; };
      const total = own.reduce((sum, k) => sum + weight(k), 0), arc = top ? Math.PI * 2 : Math.min(Math.PI * 2 - 0.9, total * 0.62);
      let from = top ? 0 : out - arc / 2;
      const angles = own.map(k => { const w = arc * weight(k) / total, a = from + w / 2; from += w; return a; });
      if (top && anchor && own.includes(anchor.n)) { // ветка, на которую нажали, остаётся в своей стороне, остальные раздвигаются
        const turn = anchor.a - angles[own.indexOf(anchor.n)];
        angles.forEach((_, j) => { angles[j] += turn; });
      } else if (top) {
        const even = i => -Math.PI / 2 + (i + (own.length % 2 ? 0 : 0.5)) / own.length * Math.PI * 2, i = Math.max(0, own.findIndex(k => kids(k).length)), turn = even(i) - angles[i];
        angles.forEach((_, j) => { angles[j] += turn; });
      }
      const parts = own.map((k, i) => ({ k, a: angles[i], big: kids(k).length > 0, ...branch(k, angles[i]) }));
      const spot = (p, d) => [Math.cos(p.a) * d * kx, Math.sin(p.a) * d * ky];
      // сначала свёрнутые, все на одном расстоянии, самом близком, при котором подписи не задевают друг друга
      const plain = parts.filter(p => !p.big);
      let ring = top ? 96 : 62;
      for (; ring < 900; ring += 6) {
        const boxes = [...taken];
        if (plain.every(p => { const [x, y] = spot(p, ring); if (clash(p.taken, boxes, x, y, 5)) return false; boxes.push(...p.taken.map(b => [b[0] + x, b[1] + y, b[2] + x, b[3] + y])); return true; })) { taken = boxes; break; }
      }
      for (const p of plain) { const [x, y] = spot(p, ring); at.set(p.k.id, { x, y }); }
      for (const p of parts.filter(p => p.big)) {
        let d = ring, x, y;
        do { d += 10; [x, y] = spot(p, d); } while (d < 4000 && clash(p.taken, taken, x, y, 14));
        for (const [id, q] of p.at) at.set(id, { x: q.x + x, y: q.y + y });
        taken.push(...p.taken.map(b => [b[0] + x, b[1] + y, b[2] + x, b[3] + y]));
      }
      return { at, taken };
    }
    const pos = branch(all.get('root'), null).at;
    for (const [id, p] of st.pins) if (pos.has(id)) pos.set(id, { ...p });
    return pos;
  }
  /** Дерево слева направо: столбец на каждый уровень. */
  function tree(list) {
    const shown = new Set(list.map(n => n.id)), pos = new Map();
    let y = 0;
    const walk = (n, depth) => {
      const own = n.kids.filter(k => shown.has(k.id)), x = depth * 142;
      if (!own.length) { pos.set(n.id, { x, y }); y += n.h + n.r * 2 + 12; return; }
      const from = y;
      own.forEach(k => walk(k, depth + 1));
      pos.set(n.id, { x, y: (pos.get(own[0].id).y + pos.get(own.at(-1).id).y) / 2 });
      y = Math.max(y, from + n.h + n.r * 2 + 12);
    };
    walk(all.get('root'), 0);
    return pos;
  }
  function grid(list) {
    const room = Math.max(280, W() - inset().right), columns = Math.max(2, Math.min(Math.floor(room / 132), Math.ceil(Math.sqrt(list.length * 1.6)))), pos = new Map();
    let y = 0;
    for (let i = 0; i < list.length; i += columns) {
      const row = list.slice(i, i + columns);
      row.forEach((n, j) => pos.set(n.id, { x: j * 132, y }));
      y += Math.max(...row.map(n => n.h)) + 34;
    }
    return pos;
  }

  // ---------- камера ----------
  /** Вписывает узлы в часть экрана, свободную от кнопок и панели. */
  function frame(ids, pos, quick, least = 0, loud = false) {
    const area = k => ids.filter(id => pos.has(id)).map(id => { const n = all.get(id), p = pos.get(id); return [p.x - n.w * k / 2, p.y - n.r - 4, p.x + n.w * k / 2, p.y + n.r + n.h * k]; });
    if (!W() || !area(1).length) return;
    const i = inset(), w = W() - i.right - 20, h = Math.max(120, H() - i.top - i.bottom - 12);
    let zoom = 1, x0, y0, x1, y1;
    for (let i = 0; i < (loud ? 6 : 1); i++) { // издалека подписи крупнее, поэтому масштаб и место под них подбираем вместе
      const boxes = area(loud ? louder(zoom) : 1);
      x0 = Math.min(...boxes.map(b => b[0])); y0 = Math.min(...boxes.map(b => b[1])); x1 = Math.max(...boxes.map(b => b[2])); y1 = Math.max(...boxes.map(b => b[3]));
      zoom = Math.max(least, Math.min(W() < 700 ? 1.15 : 1.35, w / (x1 - x0), h / (y1 - y0)));
    }
    const pan = { x: 10 + w / 2 - (x0 + x1) / 2 * zoom, y: i.top + 6 + h / 2 - (y0 + y1) / 2 * zoom };
    cy.stop(); wheel = null;
    if (ids.length >= cy.nodes().length) cy.minZoom(Math.max(0.08, Math.min(zoom, 0.6) * 0.6)); // дальше отдалять незачем
    legible(zoom);
    if (quick || calm.matches) cy.viewport({ zoom, pan }); else cy.animate({ zoom, pan }, { duration: 380, easing: 'ease-out-cubic' });
  }
  /** Издалека подписи выбранной темы и связанных с ней крупнее остальных, чтобы их можно было прочитать на телефоне. */
  const louder = zoom => Math.round(Math.max(1, Math.min(3.2, 0.95 / zoom)) * 10) / 10;
  function legible(zoom) {
    const k = louder(zoom);
    cy.batch(() => cy.nodes('.near, .lit').forEach(n => { if (n.data('k') !== k) n.data('k', k); }));
  }
  const now = () => new Map(cy.nodes().map(n => [n.id(), st.at.get(n.id()) || n.position()]));
  const whole = quick => frame(cy.nodes().map(n => n.id()), now(), quick);

  // ---------- рисование ----------
  const kind = n => {
    const m = n.lecture, out = [n.folder || 'leaf'];
    if (m) { if (m.empty) out.push('empty'); if (m.level) out.push(m.level); if (m.live) out.push('live'); }
    if (st.pins.has(n.id)) out.push('pin');
    if (n.id === pick) out.push('pick');
    return out.join(' ');
  };
  /** Доля тем папки с таким знанием, в процентах. */
  const share = (n, level) => { const own = leaves(n); return own.length ? own.filter(m => (m.level || '') === level).length / own.length * 100 : 0; };
  const face = m => { let n = all.get('m' + m); while (n && cy.getElementById(n.id).empty()) n = all.get(n.parent); return n?.id; };
  /** Найденные связи узла среди того, что видно. Тема внутри свёрнутой ветки представлена этой веткой. */
  function ties(id) {
    const mine = new Set(leaves(all.get(id)).map(m => m.id)), found = new Map();
    for (const l of data.links) {
      if (l.kind === 'course' || mine.has(l.a) === mine.has(l.b)) continue;
      const other = face(mine.has(l.a) ? l.b : l.a);
      if (other && other !== 'root' && other !== id && !inside(other, id) && !inside(id, other)) found.set(other, { count: (found.get(other)?.count || 0) + 1, far: found.get(other)?.far || subjectOf.get(l.a) !== subjectOf.get(l.b) });
    }
    // в своём предмете свёрнутую ветку не подсвечиваем, если есть связи с другими предметами: они важнее
    if (all.get(id).lecture && [...found.values()].some(t => t.far)) for (const [other, t] of found) if (!t.far && all.get(other).folder) found.delete(other);
    return [...found].sort((a, b) => b[1].far - a[1].far || b[1].count - a[1].count).slice(0, all.get(id).folder ? 5 : 12);
  }
  const inside = (id, up) => { for (let n = all.get(id); n; n = all.get(n.parent)) if (n.id === up) return true; return false; };
  /** Приводит картинку к состоянию. focus: какую ветку показать крупно. */
  function sync(how = {}) {
    if (!cy || cy.destroyed()) return;
    try { draw(how); } catch (e) { rescue(e); }
  }
  /** Граф не должен пропасть с экрана: собираем его заново в начальном виде, а если сбой повторился, включаем прежнюю карту. */
  function rescue(e) {
    console.error(e);
    if (gone) return;
    if (broken) { gone = true; saved.delete(key); return onError(); }
    broken = true; reset(); setTimeout(() => { onSelect(null); start(); }); // после текущего нажатия: старый граф ещё занят им
  }
  function reset() { st.open = new Set(['root']); st.at.clear(); for (const s of [st.extra, st.hidden, st.pins, guests]) s.clear(); pick = over = null; }
  function draw({ quick = false, focus = null, again = false, still = false, hold = focus } = {}) {
    const list = visible(), shown = new Set(list.map(n => n.id));
    const added = list.filter(n => cy.getElementById(n.id).empty()), changed = added.length || cy.nodes().some(n => !shown.has(n.id()));
    let pos = now();
    if (changed || again) {
      const next = { rays, tree, grid }[st.layout](list, again ? null : hold);
      if ([...next.values()].some(p => !Number.isFinite(p.x + p.y))) throw new Error('раскладка графа не сошлась');
      if (list.length > 70 || slow > 1) quick = true; else if (!quick && !calm.matches) clock();
      if (again) st.at.clear();
      pos = next;
      for (const [id, p] of pos) st.at.set(id, p);
    }
    cy.batch(() => {
      cy.nodes().filter(n => !shown.has(n.id())).remove();
      for (const n of added) {
        const from = cy.getElementById(n.parent || '');
        // пальцем двигают весь граф, мышью можно двигать и узел
        cy.add({ group: 'nodes', data: { id: n.id }, grabbable: !touch.matches, pannable: touch.matches, position: { ...(quick || from.empty() ? pos.get(n.id) : from.position()) } });
      }
      cy.edges().remove();
      for (const n of list) if (n.parent && shown.has(n.parent)) cy.add({ group: 'edges', data: { id: 'e' + n.id, source: n.parent, target: n.id }, classes: 'branch' });
      const roads = new Map(); // связь темы из свёрнутой ветки рисуем от самой ветки
      for (const l of across) {
        const a = face(l.a), b = face(l.b);
        if (!a || !b || a === b || inside(a, b) || inside(b, a)) continue;
        const id = a < b ? a + '~' + b : b + '~' + a;
        if (roads.has(id) || roads.size < ROADS) roads.set(id, { a, b, count: (roads.get(id)?.count || 0) + 1 });
      }
      for (const [id, { a, b, count }] of roads) cy.add({ group: 'edges', data: { id: 'r' + id, source: a, target: b, count }, classes: 'road' });
      if (small) for (const l of data.links) if (l.kind !== 'course' && subjectOf.get(l.a) === subjectOf.get(l.b) && shown.has('m' + l.a) && shown.has('m' + l.b)) cy.add({ group: 'edges', data: { id: `l${l.a}-${l.b}`, source: 'm' + l.a, target: 'm' + l.b }, classes: 'link' });
    });
    dress();
    cy.nodes().forEach(n => {
      n.stop();
      if (quick || calm.matches) n.position({ ...pos.get(n.id()) }); else n.animate({ position: { ...pos.get(n.id()) } }, { duration: 380, easing: 'ease-out-cubic' });
    });
    if (!still) {
      if (focus && shown.has(focus)) frame(W() >= 700 && list.length <= 30 ? [...shown] : [focus, ...all.get(focus).kids.map(k => k.id).filter(id => shown.has(id))], pos, quick, 0.55);
      else frame([...shown], pos, quick);
    }
    state();
  }
  /** Подсветка: узел под курсором или выбранная тема, её связи и путь к центру. Остальное бледнеет. */
  function dress() {
    const lit = over || (pick && all.get(pick)?.lecture ? pick : null);
    cy.batch(() => {
      cy.edges('.hot').remove();
      cy.nodes().forEach(n => { n.classes(kind(all.get(n.id()))); });
      cy.nodes('[k > 1]').data('k', 1);
      cy.edges().removeClass('dim path');
      if (!lit || lit === 'root' || cy.getElementById(lit).empty()) return;
      const near = new Set(), own = new Set();
      for (const [id, { count, far }] of ties(lit)) { near.add(id); cy.add({ group: 'edges', data: { id: 'h' + id, source: lit, target: id, count }, classes: far ? 'hot far' : 'hot' }); }
      for (let n = all.get(lit); n; n = all.get(n.parent)) own.add(n.id);
      cy.nodes().forEach(n => {
        const id = n.id();
        if (id === lit) n.addClass('lit'); else if (near.has(id)) n.addClass('near'); else if (!own.has(id) && all.get(id).parent !== lit) n.addClass('dim');
      });
      cy.edges('.branch').forEach(e => { e.addClass(own.has(e.target().id()) || e.source().id() === lit ? 'path' : 'dim'); });
      cy.edges('.link, .road').addClass('dim');
    });
    legible(cy.zoom());
  }
  function state() {
    const n = pick && all.get(pick);
    onState({ picked: !!n, folder: !!n?.folder, opened: !!n && (n.folder ? st.open.has(n.id) : false), can: !!n && (n.folder ? closed(n) : linked(n).length > 0), shut: n ? !n.folder || st.open.has(n.id) : st.open.size > 1, many: st.open.size > 2 || st.extra.size > 0, pinned: st.pins.has(pick), hidden: st.hidden.size, layout: st.layout });
  }
  const closed = n => n.folder && n.kids.length > 0 && (!st.open.has(n.id) || n.kids.some(k => k.folder && !st.open.has(k.id)));
  const linked = n => n.lecture ? data.links.filter(l => l.kind !== 'course' && (l.a === n.lecture.id || l.b === n.lecture.id)).map(l => 'm' + (l.a === n.lecture.id ? l.b : l.a)).filter(id => all.has(id)) : [];
  /** Убирает подсказку «начните отсюда», как только человек что-то нажал. */
  function quiet() {
    if (calling) { const v = cy.getElementById(calling); calling = null; v.stop(); v.removeStyle('underlay-opacity underlay-padding underlay-color underlay-shape'); }
  }
  function choose(id, later = false) {
    pick = id;
    const n = id && all.get(id), was = [...guests].join();
    quiet();
    guests = guestsOf(id); st.shown = n?.lecture?.id ?? null;
    if (later) { /* вызвавший сам перерисует */ } else if (was !== [...guests].join() || n?.lecture && cy.getElementById(id).empty()) sync({ still: true, hold: id }); else { dress(); state(); }
    onSelect(!n ? null : n.lecture || { folder: n.folder, title: n.title, subject: n.subject || '', own: leaves(n) });
  }
  const leaves = n => (n.lecture ? [n.lecture] : n.kids.flatMap(leaves));
  const shut = n => { st.open.delete(n.id); st.extra.delete(n.id); n.kids.forEach(shut); };
  function toggle(id, open = !st.open.has(id)) {
    if (open) { st.open.delete(id); st.open.add(id); tidy(id); } // последняя открытая ветка сворачивается последней
    else { shut(all.get(id)); if (id === 'root') st.open.add('root'); }
    sync({ focus: open ? id : null, hold: id });
  }

  /** Палец попадает не точно: берём ближайший узел, чья точка или подпись не дальше 24 пикселей (зона не меньше 48). */
  function nearest({ x, y }) {
    const z = cy.zoom();
    let best = null, dist = 24;
    cy.nodes().forEach(v => {
      const n = all.get(v.id()), p = v.renderedPosition(), half = n.w / 2 * z;
      const d = Math.min(Math.hypot(p.x - x, p.y - y), Math.hypot(Math.max(0, Math.abs(p.x - x) - half), Math.max(0, p.y - y, y - p.y - (n.r + n.h) * z)) + 4);
      if (d < dist) { best = v.id(); dist = d; }
    });
    return best;
  }
  /** Граф нельзя утащить совсем: если на экране его почти не осталось, он возвращается к краю. */
  function bringBack() {
    if (!cy || cy.destroyed() || cy.animated() || wheel) return;
    const b = cy.nodes().boundingBox({ includeLabels: false }), z = cy.zoom(), p = cy.pan(), i = inset(), m = 70;
    const x1 = b.x1 * z + p.x, x2 = b.x2 * z + p.x, y1 = b.y1 * z + p.y, y2 = b.y2 * z + p.y, right = W() - i.right, low = H() - i.bottom;
    const dx = x2 < m ? m - x2 : x1 > right - m ? right - m - x1 : 0, dy = y2 < i.top + m ? i.top + m - y2 : y1 > low - m ? low - m - y1 : 0;
    if (dx || dy) cy.animate({ panBy: { x: dx, y: dy } }, { duration: 220 });
  }

  // ---------- мини-карта ----------
  function overview() {
    const c = map.getContext('2d'), k = devicePixelRatio, w = map.clientWidth, hh = map.clientHeight;
    if (!w || !cy) return;
    map.style.setProperty('--under', inset().bottom + 10 + 'px');
    const b = cy.nodes().boundingBox({ includeLabels: false }), v = cy.extent();
    const inside = v.x1 <= b.x1 && v.x2 >= b.x2 && v.y1 <= b.y1 && v.y2 >= b.y2;
    map.classList.toggle('quiet', inside); // всё и так на экране
    if (inside) return;
    const s = Math.min((w - 12) / Math.max(b.w, 1), (hh - 12) / Math.max(b.h, 1)), ox = w / 2 - (b.x1 + b.x2) / 2 * s, oy = hh / 2 - (b.y1 + b.y2) / 2 * s;
    map.width = w * k; map.height = hh * k; c.setTransform(k, 0, 0, k, 0, 0);
    c.fillStyle = '#0050B21A'; c.strokeStyle = BLUE;
    c.fillRect(v.x1 * s + ox, v.y1 * s + oy, v.w * s, v.h * s); c.strokeRect(v.x1 * s + ox, v.y1 * s + oy, v.w * s, v.h * s);
    c.fillStyle = DOT;
    cy.nodes().forEach(n => { const p = n.position(); c.beginPath(); c.arc(p.x * s + ox, p.y * s + oy, all.get(n.id()).folder ? 2 : 1.3, 0, 7); c.fill(); });
    map.go = (x, y) => { const z = cy.zoom(), i = inset(); cy.pan({ x: (W() - i.right) / 2 - (x - ox) / s * z, y: (H() + i.top - i.bottom) / 2 - (y - oy) / s * z }); };
  }

  const style = [
    { selector: 'node', style: { width: n => all.get(n.id()).r * 2, height: n => all.get(n.id()).r * 2, 'background-color': DOT, label: n => all.get(n.id()).text, 'transition-property': 'opacity', 'transition-duration': '0.15s', 'text-wrap': 'wrap', 'text-max-width': 400,
      'font-family': FONT, 'font-size': n => all.get(n.id()).size, 'font-weight': 500, color: '#2B313B', 'text-valign': 'bottom', 'text-margin-y': 3, 'line-height': 1.15, 'min-zoomed-font-size': 5.5,
      'text-background-color': '#fff', 'text-background-opacity': 0.8, 'text-background-padding': 1, 'overlay-opacity': 0 } },
    { selector: '.root, .term, .part, .subject', style: { 'font-weight': 600, 'background-color': '#3C424C' } },
    { selector: '.group', style: { 'font-weight': 600, color: '#5A6475' } },
    // кольцо вокруг папки: сколько её тем знают, почти знают и сколько пробелов
    { selector: '.root, .term, .part, .subject, .group', style: { 'background-color': '#fff', 'pie-size': '100%', 'pie-hole': '58%', ...Object.fromEntries(PARTS.flatMap(([level, color], i) => [[`pie-${i + 1}-background-color`, color], [`pie-${i + 1}-background-size`, n => share(all.get(n.id()), level)]])) } },
    { selector: '.leaf', style: { 'background-color': PALE } },
    { selector: '.empty', style: { 'background-color': '#fff', 'border-width': 2, 'border-color': PALE } },
    // состояние видно и без цвета: пробел с дыркой, «почти» квадрат, «знаю» крупнее
    { selector: '.gap', style: { 'background-color': '#fff', 'border-width': 3.5, 'border-color': '#D3261B', width: 15, height: 15 } },
    { selector: '.ok', style: { 'background-color': '#F09A00', shape: 'round-rectangle', width: 14, height: 14 } },
    { selector: '.strong', style: { 'background-color': '#16804A', width: 17, height: 17 } },
    { selector: '.live', style: { 'underlay-color': '#FFED00', 'underlay-opacity': 1, 'underlay-padding': 6, 'underlay-shape': 'ellipse' } },
    { selector: '.pin', style: { shape: 'diamond', width: 19, height: 19 } },
    { selector: '.pick', style: { color: BLUE, 'font-weight': 700, 'underlay-color': BLUE, 'underlay-opacity': 0.18, 'underlay-padding': 8, 'underlay-shape': 'ellipse', 'z-index': 9 } },
    { selector: 'edge', style: { width: 1, 'line-color': LINE, 'curve-style': 'straight', 'overlay-opacity': 0, events: 'no' } },
    { selector: '.leaf', style: { 'min-zoomed-font-size': 6.5 } }, // издалека видны только предметы и группы
    { selector: '.link', style: { 'line-color': '#9DB4D6', opacity: 0.35 } },
    { selector: '.road', style: { 'line-color': BLUE, 'line-style': 'dashed', 'line-dash-pattern': [5, 4], 'curve-style': 'unbundled-bezier', 'control-point-distances': 26, 'control-point-weights': 0.5, width: e => Math.min(2.6, 1 + e.data('count') * 0.3), opacity: 0.45 } }, // связь разных предметов
    { selector: '.dim', style: { opacity: 0.13 } },
    { selector: 'edge.path', style: { 'line-color': '#8A93A1', width: 1.4 } },
    { selector: 'edge.hot', style: { 'line-color': BLUE, width: e => Math.min(4, 1.2 + (e.data('count') || 1) * 0.4), opacity: 0.75, 'z-index': 8 } },
    { selector: 'edge.hot.far', style: { width: 3, opacity: 1 } },
    { selector: 'node.near, node.lit', style: { 'font-size': n => all.get(n.id()).size * (n.data('k') || 1) } },
    { selector: 'node.near', style: { color: BLUE, 'min-zoomed-font-size': 0, 'z-index': 9 } },
    { selector: 'node.lit', style: { label: n => all.get(n.id()).full, color: BLUE, 'font-weight': 700, 'min-zoomed-font-size': 0, 'text-background-opacity': 0.95, 'z-index': 10 } },
  ];

  async function start() {
    let cytoscape;
    try { [cytoscape] = await Promise.all([loadEngine(), document.fonts?.load(`600 12px Onest`, 'Я').catch(() => {})]); } catch { return onError(); }
    if (gone || !box.isConnected) return;
    for (const n of all.values()) caption(n); // шрифт загружен, места под подписи считаем точно
    live?.destroy();
    try { live = cy = cytoscape({ container: box.firstChild, style, minZoom: 0.1, maxZoom: 2.6, touchTapThreshold: 14, desktopTapThreshold: 6, boxSelectionEnabled: false, pixelRatio: Math.min(2, devicePixelRatio || 1), autounselectify: true, layout: { name: 'preset' } }); } catch (e) { return rescue(e); }
    map = box.lastChild;
    let last = null, busy = 0;
    const tap = id => { over = null; const folder = all.get(id).folder; choose(id, !!folder); if (folder && id !== 'root') toggle(id); else if (folder) sync(); };
    cy.on('tap', e => { const id = e.target === cy ? nearest(e.renderedPosition) : e.target.isNode() ? e.target.id() : null; if (id) tap(id); else choose(null); });
    // наведение мышью; на телефоне то же самое делает нажатие на тему
    cy.on('mouseover', 'node', e => { clearTimeout(leaving); if (!last && over !== e.target.id()) { over = e.target.id(); dress(); } });
    cy.on('mouseout', 'node', () => { clearTimeout(leaving); leaving = setTimeout(() => { if (over && cy && !cy.destroyed()) { over = null; dress(); } }, 70); });
    cy.on('free', 'node', () => { last = null; });
    cy.on('grab', 'node', e => { last = { ...e.target.position() }; });
    // за узлом едет вся его ветка
    cy.on('drag', 'node', e => {
      const p = e.target.position(), dx = p.x - last.x, dy = p.y - last.y;
      last = { ...p };
      const move = n => n.kids.forEach(k => { const v = cy.getElementById(k.id); if (v.nonempty() && !st.pins.has(k.id)) { v.position({ x: v.position().x + dx, y: v.position().y + dy }); st.at.set(k.id, { ...v.position() }); } move(k); });
      st.at.set(e.target.id(), { ...p }); if (st.pins.has(e.target.id())) st.pins.set(e.target.id(), { ...p }); move(all.get(e.target.id()));
    });
    cy.on('viewport position add remove', () => { busy ||= requestAnimationFrame(() => { busy = 0; if (!gone && cy && !cy.destroyed()) { overview(); st.view = { zoom: cy.zoom(), pan: { ...cy.pan() } }; } }); });
    // колесо: плавно к нужному масштабу, точка под курсором остаётся на месте
    cy.on('viewport', () => { clearTimeout(settle); settle = setTimeout(() => { if (cy && !cy.destroyed()) { legible(cy.zoom()); bringBack(); } }, 220); });
    if (!wired) wire();
    const back = st.view, target = selected != null && st.shown !== selected;
    st.shown = selected;
    if (target && all.has(pick)) tidy(pick);
    sync({ quick: true, still: !!back && !target, focus: target && all.has(pick) ? all.get(pick).parent : null });
    if (back && !target) cy.viewport(back);
    if (first && !target) opening();
  }
  /** Слушатели самой страницы: один раз, даже если граф собирали заново. */
  function wire() {
    wired = true;
    box.addEventListener('wheel', ev => {
      if (!cy || ev.target === map) return;
      ev.preventDefault(); ev.stopPropagation();
      const r = box.getBoundingClientRect(), step = Math.max(-140, Math.min(140, ev.deltaY * (ev.deltaMode ? 24 : 1))) * (ev.ctrlKey ? 0.008 : 0.0022);
      const run = !wheel, limit = z => Math.max(cy.minZoom(), Math.min(cy.maxZoom(), z));
      wheel = { zoom: limit((wheel?.zoom || cy.zoom()) * Math.exp(-step)), at: { x: ev.clientX - r.left, y: ev.clientY - r.top } };
      if (!run) return;
      cy.stop();
      const go = () => {
        if (!wheel || cy.destroyed()) return;
        const z = cy.zoom(), left = Math.log(wheel.zoom / z);
        cy.zoom({ level: Math.abs(left) < 0.004 ? wheel.zoom : z * Math.exp(left * 0.28), renderedPosition: wheel.at });
        if (Math.abs(left) < 0.004) wheel = null; else requestAnimationFrame(go);
      };
      go();
    }, { passive: false, capture: true });
    // жест на графе не достаётся ни странице, ни MAX
    for (const type of ['touchstart', 'touchmove']) box.firstChild.addEventListener(type, ev => { if (ev.cancelable) ev.preventDefault(); }, { passive: false });
    const drag = ev => { if (ev.buttons || ev.type === 'pointerdown') { const r = map.getBoundingClientRect(); map.go?.(ev.clientX - r.left, ev.clientY - r.top); } };
    map.addEventListener('pointerdown', ev => { map.setPointerCapture(ev.pointerId); drag(ev); });
    map.addEventListener('pointermove', drag);
  }
  /** При первом показе ветки разъезжаются из центра. */
  function opening() {
    if (calm.matches) return;
    cy.nodes().forEach(n => { const p = st.at.get(n.id()); n.position({ x: p.x * 0.25, y: p.y * 0.25 }); n.animate({ position: { ...p } }, { duration: 550, easing: 'ease-out-cubic' }); });
    // предмет, где больше всего пробелов, дважды подсвечивается: с него и стоит начать
    const weak = n => leaves(n).filter(m => m.level === 'gap').length, first = [...all.values()].filter(n => n.folder === 'subject' && weak(n)).sort((a, b) => weak(b) - weak(a))[0];
    calling = first?.id;
    const blink = left => {
      const v = first && cy && !cy.destroyed() && cy.getElementById(first.id);
      if (!v || v.empty() || !calling || !left) return quiet();
      v.style({ 'underlay-color': BLUE, 'underlay-shape': 'ellipse', 'underlay-opacity': 0.35, 'underlay-padding': 2 });
      v.animate({ style: { 'underlay-opacity': 0, 'underlay-padding': 20 } }, { duration: 900, complete: () => blink(left - 1) });
    };
    setTimeout(() => blink(2), 700);
  }

  box.replaceChildren(document.createElement('div'), document.createElement('canvas'));
  box.firstChild.className = 'stage'; box.lastChild.className = 'mini quiet'; box.lastChild.setAttribute('aria-hidden', 'true');
  let seen = 0;
  const watch = new ResizeObserver(() => {
    if (!box.isConnected) { gone = true; watch.disconnect(); return; }
    if (!seen && W()) { seen = W(); start(); } else if (cy && !cy.destroyed() && W()) { cy.resize(); if (W() !== seen) { seen = W(); sync({ quick: true, again: true }); } }
  });
  watch.observe(box);

  return {
    select(id) {
      const n = id == null ? null : lecture(id);
      if (!cy) { pick = n; return; }
      if (n && all.has(n) && cy.getElementById(n).empty()) { pick = n; st.extra.add(n); st.hidden.delete(n); sync({ focus: all.get(n).parent }); } else { pick = n; dress(); state(); }
      const v = n && cy.getElementById(n);
      // смотрим туда, куда узлы приедут, а не где они сейчас в движении
      const goal = id => { const p = st.at.get(id) || cy.getElementById(id).position(), z = cy.zoom(), q = cy.pan(); return { x: p.x * z + q.x, y: p.y * z + q.y }; };
      const mates = v?.nonempty() ? ties(n).map(t => t[0]) : [], seen = id => { const p = goal(id), half = all.get(id).w / 2; return p.x > half && p.x < W() - inset().right - half && p.y > inset().top && p.y < H() - inset().bottom - 40; };
      if (mates.length && [n, ...mates].some(id => !seen(id))) return frame([n, ...mates], now(), false, 0.27, true); // отъезжаем, чтобы связи было видно целиком
      if (v?.nonempty()) { // тему не должна закрывать панель
        const p = goal(n), i = inset(), dx = Math.max(50 - p.x, 0) + Math.min(W() - i.right - 50 - p.x, 0), dy = Math.max(i.top + 30 - p.y, 0) + Math.min(H() - i.bottom - 50 - p.y, 0);
        if (dx || dy) cy.animate({ panBy: { x: dx, y: dy } }, { duration: 200 });
      }
    },
    reset: () => cy && whole(false),
    center: () => cy && cy.animate({ center: { eles: cy.getElementById(pick || 'root') } }, { duration: 300 }),
    zoom: k => cy && cy.zoom({ level: cy.zoom() * k, renderedPosition: { x: (W() - inset().right) / 2, y: H() / 2 } }),
    layout(name) { st.layout = name; sync({ again: true }); },
    filter(text) { filter = text; if (pick) choose(null); sync({ again: true }); return visible().filter(n => n.lecture).length; },
    /** Соседи: у папки её содержимое, у лекции связанные темы из других веток. */
    expand() {
      const n = all.get(pick);
      if (!n) return;
      if (n.folder) { // первая кнопка открывает ветку, повторная всё, что в ней ещё закрыто
        if (st.open.has(n.id)) n.kids.forEach(k => k.folder && st.open.add(k.id)); else st.open.add(n.id);
        tidy(n.id === 'root' ? null : n.id);
        return sync({ hold: n.id });
      }
      linked(n).forEach(id => { st.extra.add(id); st.hidden.delete(id); });
      tidy(n.id);
      sync({ hold: n.id });
    },
    collapse() {
      const n = all.get(pick);
      if (!n) return toggle('root', false); // ничего не выбрано: сворачиваем всё
      if (n.folder) return toggle(pick, false);
      const before = st.extra.size;
      linked(n).forEach(id => st.extra.delete(id));
      if (st.extra.size === before && n.parent !== 'root') { const up = n.parent; choose(up); return toggle(up, false); }
      sync();
    },
    /** Всё как при первом открытии: одни предметы. */
    collapseAll() { st.open = new Set(['root']); st.extra.clear(); choose(null, true); sync({ again: true }); },
    hide() { if (!pick || pick === 'root') return; st.hidden.add(pick); choose(null); sync({ still: true }); },
    unhide() { st.hidden.clear(); sync(); },
    pin() { if (!pick) return; if (!st.pins.delete(pick)) st.pins.set(pick, { ...cy.getElementById(pick).position() }); dress(); state(); },
  };
}
