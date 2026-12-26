// Граф «от центра»: учёба, предметы, месяцы или номера лекций, сами лекции. Ветки раскрываются по нажатию.
// Поведение повторяет Juggl, открытый плагин для Obsidian. Его код под GPL-3.0, поэтому здесь ни строки из него:
// всё написано заново на Cytoscape.js (лицензия MIT, файл cytoscape-LICENSE.txt).
const MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
const FONT = 'Onest, system-ui, sans-serif', PACK = 8, FOUND = 40;
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const LINE = '#D5D9DF', DOT = '#565C66', PALE = '#A3A9B3', BLUE = '#0050B2';

/** Папки и лекции одним деревом. Месяцы только там, где дата известна, остальные лекции по порядку. */
function grow(nodes, { terms, subject }) {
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
    for (const m of [...new Set(dated.map(n => n.day.slice(0, 7)))]) {
      const id = `g:${s}|${m}`;
      add(id, parent, `${MONTHS[m.slice(5) - 1]} ${m.slice(0, 4)}`, { folder: 'group', subject: s });
      dated.filter(n => n.day.startsWith(m)).forEach(n => leaf(n, id));
    }
    if (rest.length <= PACK + 2) return rest.forEach(n => leaf(n, parent));
    for (let i = 0; i < rest.length; i += PACK) {
      const part = rest.slice(i, i + PACK), id = `g:${s}|${i}`;
      add(id, parent, part.length > 1 ? `Лекции ${i + 1}–${i + part.length}` : `Лекция ${i + 1}`, { folder: 'group', subject: s });
      part.forEach(n => leaf(n, id));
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
/** Подпись в несколько строк и место, которое она займёт. */
function caption(n) {
  const loud = n.folder, size = n.folder === 'root' ? 13 : loud ? 11 : 12, room = loud ? 124 : 112, lines = [''];
  pen.font = `${loud ? 600 : 500} ${size}px ${FONT}`;
  for (const w of (loud ? n.title.toUpperCase() : n.title).split(' ')) {
    if (lines.at(-1) && pen.measureText(lines.at(-1) + ' ' + w).width > room) lines.push(w);
    else lines[lines.length - 1] = (lines.at(-1) + ' ' + w).trim();
  }
  const max = loud ? 4 : 3;
  if (lines.length > max) { lines.length = max; lines[max - 1] += '…'; }
  n.r = { root: 8, term: 7, subject: 6.5, part: 6, group: 5 }[n.folder] || 5;
  n.size = size; n.text = lines.join('\n');
  n.w = Math.max(...lines.map(t => pen.measureText(t).width)) + 6; n.h = lines.length * size * 1.2 + 3;
}

const saved = new Map(); // состояние каждой карты: раскрытое, места, закреплённое. Обновление экрана его не сбрасывает
let engine = null, live = null;
export const loadEngine = () => (engine ||= import('./cytoscape.js').then(m => m.default).catch(e => { engine = null; throw e; }));

export function drawWeb(box, data, { key, terms = [], subject = '', selected = null, filter = '', layout = 'rays', onSelect, onState, onError, inset }) {
  const all = grow(data.nodes, { terms, subject });
  for (const n of all.values()) caption(n);
  const small = data.nodes.length <= 26;
  const first = !saved.has(key);
  if (first) saved.set(key, { open: new Set(['root', ...(small ? [...all.values()].filter(n => n.folder).map(n => n.id) : [])]), extra: new Set(), hidden: new Set(), pins: new Map(), at: new Map(), layout });
  const st = saved.get(key);
  const lecture = id => (id == null ? null : 'm' + id);
  let pick = selected == null ? null : lecture(selected), cy = null, map = null, gone = false;
  if (pick && all.has(pick)) for (let p = all.get(pick).parent; p; p = all.get(p).parent) st.open.add(p); // тема, к которой пришли, видна сразу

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
      for (const id of st.extra) if (all.has(id) && !st.hidden.has(id)) withPath(id);
    }
    return [...all.values()].filter(n => out.has(n.id));
  }

  // ---------- раскладки ----------
  const W = () => box.clientWidth, H = () => box.clientHeight;
  /** Лучи от центра: пружины к родителю, расталкивание, затем подписи раздвигаются, чтобы не накрывать друг друга. */
  function rays(list) {
    const shown = new Map(list.map(n => [n.id, n])), kids = n => n.kids.filter(k => shown.has(k.id));
    const tall = Math.max(0.75, Math.min(1.4, (H() - inset().top - inset().bottom) / Math.max(1, W() - inset().right))); // лучи тянутся по форме экрана
    const sx = 1 / tall, sy = tall, pos = new Map(), fixed = new Set(['root', ...st.pins.keys()]);
    for (const n of list) {
      const was = st.pins.get(n.id) || st.at.get(n.id), p = pos.get(n.parent);
      if (was) { pos.set(n.id, { ...was }); continue; }
      if (!p) { pos.set(n.id, { x: 0, y: 0 }); continue; }
      const own = kids(shown.get(n.parent)), i = own.indexOf(n), far = 80 + own.length * 5, up = pos.get(shown.get(n.parent).parent);
      const a = up ? Math.atan2(p.y - up.y, p.x - up.x) + (i - (own.length - 1) / 2) * Math.min(0.75, 4.4 / own.length) : -Math.PI / 2 + (i + (tall > 1 && own.length > 2 && own.length % 2 === 0 ? 0.5 : 0)) / own.length * Math.PI * 2; // на высоком экране лучи уходят по диагонали
      pos.set(n.id, { x: p.x + Math.cos(a) * far * (up ? 1 : sx * 1.3), y: p.y + Math.sin(a) * far * (up ? 1 : sy * 1.3) });
    }
    const spread = n => { const k = kids(n).length; return k ? 34 + Math.sqrt(k) * 36 : 0; };
    const push = (n, x, y) => { if (!fixed.has(n.id)) { const p = pos.get(n.id); p.x += x; p.y += y; } };
    const rounds = list.length > 160 ? 120 : 240;
    for (let t = 0; t < rounds + 60; t++) {
      const heat = Math.max(0, 1 - t / rounds);
      if (heat) for (const n of list) {
        const up = shown.get(n.parent);
        if (!up) continue;
        const a = pos.get(up.id), b = pos.get(n.id), k = [sx, sy];
        const dx = (b.x - a.x) / k[0] || 0.1, dy = (b.y - a.y) / k[1] || 0.1, d = Math.hypot(dx, dy);
        const need = (up.id === 'root' ? (W() < 700 ? 104 : 118) : W() < 700 ? 66 : 76) + spread(n), f = (need - d) / d * 0.16;
        push(n, dx * f * k[0], dy * f * k[1]);
        if (!fixed.has(up.id)) push(up, -dx * f * 0.12, -dy * f * 0.12);
      }
      for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
        const n = list[i], m = list[j], a = pos.get(n.id), b = pos.get(m.id);
        let dx = b.x - a.x, dy = b.y - a.y;
        if (!dx && !dy) dx = 0.5;
        if (heat) { const d2 = dx * dx + dy * dy + 40; if (d2 < 90000) { const f = (n.parent === 'root' && m.parent === 'root' ? 60000 : 2400) * heat / d2 / Math.sqrt(d2); push(n, -dx * f * sx, -dy * f * sy); push(m, dx * f * sx, dy * f * sy); } } // предметы держатся дальше друг от друга, чем лекции
        // точка вместе с подписью занимает прямоугольник
        const ox = (n.w + m.w) / 2 + 8 - Math.abs(dx), top = Math.max(a.y - n.r, b.y - m.r), low = Math.min(a.y + n.r + n.h, b.y + m.r + m.h), oy = low - top + 9;
        if (ox <= 0 || oy <= 0) continue;
        const s = heat ? 0.25 : 0.5;
        if (ox < oy) { const d = Math.sign(dx || 1) * ox * s; push(n, -d, 0); push(m, d, 0); } else { const d = Math.sign(dy || 1) * oy * s; push(n, 0, -d); push(m, 0, d); }
      }
    }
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
  function frame(ids, pos, quick, least = 0) {
    const boxes = ids.filter(id => pos.has(id)).map(id => { const n = all.get(id), p = pos.get(id); return [p.x - n.w / 2, p.y - n.r - 4, p.x + n.w / 2, p.y + n.r + n.h]; });
    if (!boxes.length || !W()) return;
    const x0 = Math.min(...boxes.map(b => b[0])), y0 = Math.min(...boxes.map(b => b[1])), x1 = Math.max(...boxes.map(b => b[2])), y1 = Math.max(...boxes.map(b => b[3]));
    const i = inset(), w = W() - i.right - 20, h = Math.max(120, H() - i.top - i.bottom - 12);
    const zoom = Math.max(least, Math.min(W() < 700 ? 1.15 : 1.35, w / (x1 - x0), h / (y1 - y0)));
    const pan = { x: 10 + w / 2 - (x0 + x1) / 2 * zoom, y: i.top + 6 + h / 2 - (y0 + y1) / 2 * zoom };
    cy.stop();
    if (quick || calm.matches) cy.viewport({ zoom, pan }); else cy.animate({ zoom, pan }, { duration: 380, easing: 'ease-out-cubic' });
  }
  const now = () => new Map(cy.nodes().map(n => [n.id(), st.at.get(n.id()) || n.position()]));
  const whole = quick => frame(cy.nodes().map(n => n.id()), now(), quick);

  // ---------- рисование ----------
  const kind = n => {
    const m = n.lecture, out = [n.folder || 'leaf'];
    if (m) { if (m.empty) out.push('empty'); if (m.level) out.push(m.level); if (m.live) out.push('live'); }
    else if (!st.open.has(n.id) && gaps(n)) out.push('holds');
    if (st.pins.has(n.id)) out.push('pin');
    if (n.id === pick) out.push('pick');
    return out.join(' ');
  };
  const gaps = n => n.lecture ? n.lecture.level === 'gap' : n.kids.some(gaps);
  function links(shown) {
    return data.links.filter(l => l.kind !== 'course').map(l => ({ l, a: 'm' + l.a, b: 'm' + l.b })).filter(e => shown.has(e.a) && shown.has(e.b));
  }
  /** Приводит картинку к состоянию. focus: какую ветку показать крупно. */
  function sync({ quick = false, focus = null, again = false, still = false } = {}) {
    if (!cy) return;
    const list = visible(), shown = new Set(list.map(n => n.id));
    const added = list.filter(n => cy.getElementById(n.id).empty()), changed = added.length || cy.nodes().some(n => !shown.has(n.id()));
    let pos = now();
    if (changed || again) {
      if (again) st.at.clear();
      pos = { rays, tree, grid }[st.layout](list);
      for (const [id, p] of pos) st.at.set(id, p);
    }
    cy.batch(() => {
      cy.nodes().filter(n => !shown.has(n.id())).remove();
      for (const n of added) {
        const from = cy.getElementById(n.parent || '');
        cy.add({ group: 'nodes', data: { id: n.id }, position: { ...(quick || from.empty() ? pos.get(n.id) : from.position()) } });
      }
      cy.edges().remove();
      for (const n of list) if (n.parent && shown.has(n.parent)) cy.add({ group: 'edges', data: { id: 'e' + n.id, source: n.parent, target: n.id }, classes: 'branch' });
      for (const e of links(shown)) cy.add({ group: 'edges', data: { id: `l${e.a}-${e.b}`, source: e.a, target: e.b }, classes: 'link' });
    });
    dress();
    cy.nodes().forEach(n => {
      n.stop();
      if (quick || calm.matches) n.position({ ...pos.get(n.id()) }); else n.animate({ position: { ...pos.get(n.id()) } }, { duration: 380, easing: 'ease-out-cubic' });
    });
    if (!still) {
      if (focus && shown.has(focus)) frame([focus, ...all.get(focus).kids.map(k => k.id).filter(id => shown.has(id))], pos, quick, 0.55);
      else frame([...shown], pos, quick);
    }
    state();
  }
  function dress() {
    cy.batch(() => {
      cy.nodes().forEach(n => { n.classes(kind(all.get(n.id()))); });
      const near = new Set();
      cy.edges('.link').forEach(e => { const hot = e.source().id() === pick || e.target().id() === pick; e.toggleClass('hot', hot); if (hot) { near.add(e.source().id()); near.add(e.target().id()); } });
      cy.nodes().forEach(n => { n.toggleClass('near', near.has(n.id()) && n.id() !== pick); });
    });
  }
  function state() {
    const n = pick && all.get(pick);
    onState({ picked: !!n, folder: !!n?.folder, opened: !!n && (n.folder ? st.open.has(n.id) : false), can: !!n && (n.folder ? n.kids.length > 0 : linked(n).length > 0), pinned: st.pins.has(pick), hidden: st.hidden.size, layout: st.layout });
  }
  const linked = n => n.lecture ? data.links.filter(l => l.kind !== 'course' && (l.a === n.lecture.id || l.b === n.lecture.id)).map(l => 'm' + (l.a === n.lecture.id ? l.b : l.a)).filter(id => all.has(id)) : [];
  function choose(id) {
    pick = id;
    const n = id && all.get(id);
    dress(); state();
    onSelect(!n ? null : n.lecture || { folder: n.folder, title: n.title, subject: n.subject || '', own: leaves(n) });
  }
  const leaves = n => (n.lecture ? [n.lecture] : n.kids.flatMap(leaves));
  function toggle(id, open = !st.open.has(id)) {
    if (id === 'root' && !open) { st.open = new Set(['root']); st.extra.clear(); return sync({ again: true }); }
    if (open) st.open.add(id); else { const shut = n => { st.open.delete(n.id); st.extra.delete(n.id); n.kids.forEach(shut); }; shut(all.get(id)); }
    sync({ focus: open ? id : null });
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
    { selector: 'node', style: { width: n => all.get(n.id()).r * 2, height: n => all.get(n.id()).r * 2, 'background-color': DOT, label: n => all.get(n.id()).text, 'text-wrap': 'wrap', 'text-max-width': 400,
      'font-family': FONT, 'font-size': n => all.get(n.id()).size, 'font-weight': 500, color: '#2B313B', 'text-valign': 'bottom', 'text-margin-y': 3, 'line-height': 1.15, 'min-zoomed-font-size': 5.5,
      'text-background-color': '#fff', 'text-background-opacity': 0.8, 'text-background-padding': 1, 'overlay-opacity': 0 } },
    { selector: '.root, .term, .part, .subject', style: { 'font-weight': 600, 'background-color': '#3C424C' } },
    { selector: '.group', style: { 'font-weight': 600, color: '#5A6475' } },
    { selector: '.empty', style: { 'background-color': PALE } },
    // состояние видно и без цвета: пробел с дыркой, «почти» квадрат, «знаю» крупнее
    { selector: '.gap', style: { 'background-color': '#fff', 'border-width': 3.5, 'border-color': '#D3261B', width: 13, height: 13 } },
    { selector: '.holds', style: { 'border-width': 3, 'border-color': '#D3261B' } },
    { selector: '.ok', style: { 'background-color': '#F09A00', shape: 'round-rectangle', width: 11, height: 11 } },
    { selector: '.strong', style: { 'background-color': '#16804A', width: 15, height: 15 } },
    { selector: '.live', style: { 'underlay-color': '#FFED00', 'underlay-opacity': 1, 'underlay-padding': 6, 'underlay-shape': 'ellipse' } },
    { selector: '.pin', style: { shape: 'diamond', width: 15, height: 15 } },
    { selector: '.near', style: { color: BLUE } },
    { selector: '.pick', style: { 'background-color': BLUE, color: BLUE, 'font-weight': 700, 'underlay-color': BLUE, 'underlay-opacity': 0.18, 'underlay-padding': 8, 'underlay-shape': 'ellipse', 'z-index': 9 } },
    { selector: 'edge', style: { width: 1, 'line-color': LINE, 'curve-style': 'straight', 'overlay-opacity': 0, events: 'no' } },
    { selector: '.link', style: { 'line-style': 'dashed', 'line-dash-pattern': [4, 4], 'line-color': '#9DB4D6' } },
    { selector: '.hot', style: { 'line-style': 'solid', 'line-color': BLUE, width: 1.6, 'z-index': 8 } },
  ];

  async function start() {
    let cytoscape;
    try { [cytoscape] = await Promise.all([loadEngine(), document.fonts?.load(`600 12px Onest`, 'Я').catch(() => {})]); } catch { return onError(); }
    if (gone || !box.isConnected) return;
    for (const n of all.values()) caption(n); // шрифт загружен, места под подписи считаем точно
    live?.destroy();
    live = cy = cytoscape({ container: box.firstChild, style, minZoom: 0.12, maxZoom: 3, boxSelectionEnabled: false, autounselectify: true, layout: { name: 'preset' } });
    map = box.lastChild;
    let last = null, busy = 0;
    cy.on('tap', 'node', e => { const id = e.target.id(), n = all.get(id); choose(id); if (n.folder && id !== 'root') toggle(id); else if (id === 'root') sync({ again: false }); });
    cy.on('tap', e => { if (e.target === cy) choose(null); });
    cy.on('grab', 'node', e => { last = { ...e.target.position() }; });
    // за узлом едет вся его ветка
    cy.on('drag', 'node', e => {
      const p = e.target.position(), dx = p.x - last.x, dy = p.y - last.y;
      last = { ...p };
      const move = n => n.kids.forEach(k => { const v = cy.getElementById(k.id); if (v.nonempty() && !st.pins.has(k.id)) { v.position({ x: v.position().x + dx, y: v.position().y + dy }); st.at.set(k.id, { ...v.position() }); } move(k); });
      st.at.set(e.target.id(), { ...p }); if (st.pins.has(e.target.id())) st.pins.set(e.target.id(), { ...p }); move(all.get(e.target.id()));
    });
    cy.on('viewport position add remove', () => { busy ||= requestAnimationFrame(() => { busy = 0; if (!gone && cy && !cy.destroyed()) { overview(); st.view = { zoom: cy.zoom(), pan: { ...cy.pan() } }; } }); });
    const drag = ev => { if (ev.buttons || ev.type === 'pointerdown') { const r = map.getBoundingClientRect(); map.go?.(ev.clientX - r.left, ev.clientY - r.top); } };
    map.addEventListener('pointerdown', ev => { map.setPointerCapture(ev.pointerId); drag(ev); });
    map.addEventListener('pointermove', drag);
    const back = st.view, target = selected != null && st.shown !== selected;
    st.shown = selected;
    sync({ quick: true, still: !!back && !target, focus: target && all.has(pick) ? all.get(pick).parent : null });
    if (back && !target) cy.viewport(back);
    if (first && !target) opening();
  }
  /** При первом показе ветки разъезжаются из центра. */
  function opening() {
    if (calm.matches) return;
    cy.nodes().forEach(n => { const p = st.at.get(n.id()); n.position({ x: p.x * 0.25, y: p.y * 0.25 }); n.animate({ position: { ...p } }, { duration: 550, easing: 'ease-out-cubic' }); });
  }

  box.replaceChildren(document.createElement('div'), document.createElement('canvas'));
  box.firstChild.className = 'stage'; box.lastChild.className = 'mini quiet'; box.lastChild.setAttribute('aria-hidden', 'true');
  let seen = 0;
  const watch = new ResizeObserver(() => {
    if (!box.isConnected) { gone = true; watch.disconnect(); return; }
    if (!seen && W()) { seen = W(); start(); } else if (cy && !cy.destroyed() && W()) { cy.resize(); if (W() !== seen) { seen = W(); whole(true); } }
  });
  watch.observe(box);

  return {
    select(id) {
      const n = id == null ? null : lecture(id);
      if (!cy) { pick = n; return; }
      if (n && all.has(n) && cy.getElementById(n).empty()) { pick = n; st.extra.add(n); st.hidden.delete(n); sync({ focus: all.get(n).parent }); } else { pick = n; dress(); state(); }
      const v = n && cy.getElementById(n);
      if (v?.nonempty()) { // тему не должна закрывать панель
        const p = v.renderedPosition(), i = inset(), dx = Math.max(50 - p.x, 0) + Math.min(W() - i.right - 50 - p.x, 0), dy = Math.max(i.top + 30 - p.y, 0) + Math.min(H() - i.bottom - 50 - p.y, 0);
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
      if (n.folder) return toggle(pick, true);
      linked(n).forEach(id => { st.extra.add(id); st.hidden.delete(id); });
      sync();
    },
    collapse() {
      const n = all.get(pick);
      if (!n) return;
      if (n.folder) return toggle(pick, false);
      const before = st.extra.size;
      linked(n).forEach(id => st.extra.delete(id));
      if (st.extra.size === before && n.parent !== 'root') { const up = n.parent; choose(up); return toggle(up, false); }
      sync();
    },
    hide() { if (!pick || pick === 'root') return; st.hidden.add(pick); choose(null); sync({ still: true }); },
    unhide() { st.hidden.clear(); sync(); },
    pin() { if (!pick) return; if (!st.pins.delete(pick)) st.pins.set(pick, { ...cy.getElementById(pick).position() }); dress(); state(); },
  };
}
