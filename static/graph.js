// Карта знаний на canvas: у предмета своя территория, темы на ней связаны линиями.
// Виды (mode): free, небольшой граф, раскладка силами; bubbles, предметы одного семестра кругами и связи между ними;
// course, лекции одного предмета дорожкой по порядку; rows, вся учёба рядами по семестрам.
const COLOR = { gap: '#D3261B', ok: '#F09A00', strong: '#16804A' };
const PAD = 52; // поля территории вокруг узлов
const FONT = 'Onest,system-ui,sans-serif';
const calm = matchMedia('(prefers-reduced-motion: reduce)');

const places = new Map(); // где стояли узлы: при обновлении граф не прыгает, новая тема въезжает к соседям

let camera = null; // куда смотрели на большой карте: подгрузка новых тем её не сдвигает

export function drawGraph(canvas, data, { mode = 'free', onSelect, onSubject, selected = null, hue, inset = () => ({ top: 0, bottom: 0, right: 0 }) }) {
  const ctx = canvas.getContext('2d');
  const subjects = [...new Set(data.nodes.map(n => n.subject))];
  const nodes = data.nodes.map((n, i) => {
    const s = subjects.indexOf(n.subject), a = s / subjects.length * Math.PI * 2;
    return { ...n, r: 11, x: Math.cos(a) * 210 + Math.cos(i * 2.4) * 40, y: Math.sin(a) * 210 + Math.sin(i * 2.4) * 40, vx: 0, vy: 0 };
  });
  const big = mode === 'rows' || mode === 'bubbles';
  if (big) nodes.sort((a, b) => a.ord - b.ord || a.id - b.id);
  const lands = []; // территории: предмет, а на большой карте предмет в одном семестре
  for (const n of nodes) {
    const key = mode === 'rows' ? n.subject + '|' + n.term : n.subject;
    let l = lands.find(l => l.key === key);
    if (!l) lands.push(l = { key, subject: n.subject, term: n.term, ord: n.ord, own: [] });
    l.own.push(n); l.ord = Math.max(l.ord, n.ord);
  }
  const course = mode === 'course';
  if (course && lands.length) { lands[0].own.sort((a, b) => a.ord - b.ord || a.id - b.id).forEach((n, i) => { n.r = 17; n.num = i + 1; }); }
  const terms = []; // подписи семестров
  const byId = new Map(nodes.map(n => [n.id, n]));
  let known = 0;
  for (const n of nodes) {
    const p = places.get(n.id), near = !p && data.links.map(l => l.a === n.id ? l.b : l.b === n.id ? l.a : null).map(id => places.get(id)).find(Boolean);
    if (p) { [n.x, n.y] = p; known++; } else if (near) { n.x = near[0] + 30; n.y = near[1] + 30; }
  }
  const edges = data.links.filter(l => byId.has(l.a) && byId.has(l.b)).map(l => ({ ...l, s: byId.get(l.a), t: byId.get(l.b), len: byId.get(l.a).subject === byId.get(l.b).subject ? 125 : 215 }));
  if (mode === 'free') for (const e of edges) { e.s.r = Math.min(20, e.s.r + 1.5); e.t.r = Math.min(20, e.t.r + 1.5); }
  // связи между предметами, у предмета оставляем самые сильные
  const roads = [], used = {};
  for (const { a: from, b: to, count } of mode === 'bubbles' ? data.bridges : []) {
    const a = lands.find(l => l.subject === from), b = lands.find(l => l.subject === to);
    if (!a || !b) continue;
    if ((used[a.key] || 0) < 3 && (used[b.key] || 0) < 3) { roads.push({ a, b, count }); used[a.key] = (used[a.key] || 0) + 1; used[b.key] = (used[b.key] || 0) + 1; }
  }
  for (const c of big || course ? [] : data.concepts || []) {
    const near = c.materials.map(id => byId.get(id)).filter(Boolean);
    if (near.length < 2) continue;
    const n = { id: 'c:' + c.name, title: c.name, concept: true, r: 4, vx: 0, vy: 0,
      x: near.reduce((a, b) => a + b.x, 0) / near.length + Math.random() * 20, y: near.reduce((a, b) => a + b.y, 0) / near.length };
    nodes.push(n);
    for (const m of near) edges.push({ s: n, t: m, kind: 'concept', len: 75 });
  }

  let W = 0, H = 0, scale = 1, ox = 0, oy = 0, heat = big || course ? 0 : !known ? 1 : known === data.nodes.length ? 0.1 : 0.5, frame = 0, touched = false, pick = selected;
  function tick() {
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y;
        const d2 = dx * dx + dy * dy + 60;
        const f = (a.concept || b.concept ? 2500 : a.subject === b.subject ? 13000 : 30000) / d2 / Math.sqrt(d2) * heat;
        dx *= f; dy *= f;
        a.vx += dx; a.vy += dy; b.vx -= dx; b.vy -= dy;
        if (!a.concept && a.subject === b.subject) { // материалы одного предмета держатся рядом
          const k = 0.012 * heat;
          a.vx -= (a.x - b.x) * k; a.vy -= (a.y - b.y) * k; b.vx += (a.x - b.x) * k; b.vy += (a.y - b.y) * k;
        }
      }
      a.vx -= a.x * 0.008 * Math.min(2, H / W || 1) * heat; a.vy -= a.y * 0.008 * Math.min(2, W / H || 1) * heat; // карта вытягивается по форме экрана
    }
    for (const e of edges) {
      const dx = e.t.x - e.s.x, dy = e.t.y - e.s.y, d = Math.hypot(dx, dy) || 1, f = (d - e.len) / d * 0.07 * heat;
      e.s.vx += dx * f; e.s.vy += dy * f; e.t.vx -= dx * f; e.t.vy -= dy * f;
    }
    for (const n of nodes) {
      if (n !== held) { n.x += n.vx; n.y += n.vy; }
      n.vx *= 0.6; n.vy *= 0.6;
    }
    heat *= 0.985;
    for (const n of nodes) if (!n.concept) places.set(n.id, [n.x, n.y]);
  }
  /** Соседние темы курса стоят рядом: спираль с равным шагом. */
  function coil(count) {
    const step = 74, spots = [[0, 0]];
    for (let a = 2.6; spots.length < count; a += step / Math.max(step * 0.42, step * a / 6.283)) spots.push([step * a / 6.283 * Math.cos(a), step * a / 6.283 * Math.sin(a)]);
    return [spots, Math.max(...spots.map(p => Math.hypot(...p))) + PAD];
  }
  /** Предметы семестра: круги расталкиваются, связанные притягиваются, вся картина вытягивается по экрану. */
  function bubbles() {
    const i = inset(), w = W - (W < 700 ? 0 : i.right), h = H - i.top - i.bottom, wide = Math.max(0.5, Math.min(2.4, w / h));
    const spots = lands.map(l => { const [s, R] = coil(l.own.length); l.R = R; return s; });
    lands.forEach((l, k) => { const a = k * 2.4, d = 260 * Math.sqrt(k); l.x = d * Math.cos(a) * wide; l.y = d * Math.sin(a) / wide; });
    for (let step = 0; step < 500; step++) {
      for (const { a, b } of roads) {
        const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, f = (d - a.R - b.R - 130) / d * 0.02;
        a.x += dx * f; a.y += dy * f; b.x -= dx * f; b.y -= dy * f;
      }
      for (const l of lands) { l.x -= l.x * 0.012 / wide; l.y -= l.y * 0.012 * wide; }
      for (const a of lands) for (const b of lands) if (a !== b) {
        const dx = b.x - a.x || 1, dy = b.y - a.y || 1, d = Math.hypot(dx, dy), need = a.R + b.R + 70 + 70 * Math.abs(dy / d); // сверху и снизу место под название
        if (d < need) { const f = (need - d) / d / 2; a.x -= dx * f; a.y -= dy * f; b.x += dx * f; b.y += dy * f; }
      }
    }
    lands.forEach((l, k) => l.own.forEach((n, j) => { n.x = l.x + spots[k][j][0]; n.y = l.y + spots[k][j][1]; }));
    const x0 = Math.min(...lands.map(l => l.x - l.R)), x1 = Math.max(...lands.map(l => l.x + l.R)), y0 = Math.min(...lands.map(l => l.y - l.R)), y1 = Math.max(...lands.map(l => l.y + l.R));
    scale = Math.min(1, (w - 28) / (x1 - x0), (h - 60) / (y1 - y0));
    ox = w / 2 - (x0 + x1) / 2 * scale; oy = i.top + 40 + (h - 60) / 2 - (y0 + y1) / 2 * scale;
  }
  /** Лекции предмета дорожкой, ряд туда, ряд обратно. Подпись помещается у каждой. */
  function path() {
    const i = inset(), left = side(), k = W < 700 ? 1 : 1.2, w = (W - left - (W < 700 ? 14 : i.right + 20)) / k, columns = Math.max(2, Math.floor(w / 172)), own = lands[0]?.own || [];
    own.forEach((n, j) => {
      const row = Math.floor(j / columns), c = j % columns, col = row % 2 ? columns - 1 - c : c;
      n.x = (col + 0.5) * w / columns; n.y = row * 122 + (col % 2 ? 26 : 0);
    });
    scale = k; ox = left; oy = i.top + 96;
  }
  /** Большая карта: ряды семестров, новые сверху, темы предмета спиралью в порядке курса. */
  let whole = false;
  const side = () => (W < 700 ? 14 : 86); // слева на компьютере стоят кнопки масштаба
  function arrange(room = (W < 700 ? W - 14 : W - inset().right - side()) / near1(), columns = 1) {
    const groups = new Map();
    for (const l of [...lands].sort((a, b) => !b.term - !a.term || b.ord - a.ord)) groups.set(l.term, [...(groups.get(l.term) || []), l]);
    let y = 0, width = 0, i = 0, top = 0, low = 0;
    terms.length = 0;
    for (const [term, row] of groups) {
      const left = i++ % columns * (room + 120);
      if (!left) top = low;
      y = top;
      if (term) terms.push([term, left, y]);
      let x = 0, tall = 0;
      y += term ? 110 : 60;
      for (const l of row) {
        const [spots, R] = coil(l.own.length);
        if (x && x + 2 * R > room) { x = 0; y += tall + 110; tall = 0; }
        l.own.forEach((n, i) => { n.x = left + x + R + spots[i][0]; n.y = y + R + spots[i][1]; });
        l.x = left + x + R; l.y = y + R; l.R = R;
        width = Math.max(width, left + x + 2 * R);
        x += 2 * R + 34; tall = Math.max(tall, 2 * R);
      }
      low = Math.max(low, y + tall + 90);
    }
    return [width, low];
  }
  const near1 = () => (W < 700 ? 0.4 : 0.55); // масштаб, в котором читаются названия предметов
  function fit() {
    if (!nodes.length || !W) return;
    if (mode === 'bubbles') return bubbles();
    if (course) return path();
    if (big) {
      const i = inset(), w = W - i.right - 28, h = H - i.top - i.bottom - 24;
      if (!whole) { arrange(); scale = near1(); ox = side(); oy = i.top + 22; return; } // последний семестр сверху, остальное ниже
      // вся учёба на одном экране: подбираем ширину рядов под форму экрана
      const size = ([room, columns]) => { const [a, b] = arrange(room, columns); return Math.min((w - side() + 14) / a, h / b); };
      const tries = [600, 900, 1300, 1800, 2400].flatMap(room => [1, 2, 3, 4].map(columns => [room, columns]));
      const best = tries.map(t => [size(t), t]).reduce((a, b) => (b[0] > a[0] ? b : a));
      scale = Math.min(0.6, size(best[1])); ox = side(); oy = i.top + 22;
      return;
    }
    const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    // вокруг крайних узлов место под их территорию и подписи, плюс то, что закрыто шапкой и панелью
    const i = inset(), w = W - i.right, h = H - i.top - i.bottom;
    scale = Math.max(big ? 0.06 : 0.3, Math.min(1.5, w / (x1 - x0 + 170), h / (y1 - y0 + 190)));
    ox = w / 2 - (x0 + x1) / 2 * scale; oy = i.top + h / 2 + 14 - (y0 + y1) / 2 * scale;
  }
  let taken = [];
  function label(n, dim) {
    const words = n.title.split(' '), lines = [''];
    for (const w of words) {
      if ((lines.at(-1) + ' ' + w).length > (course ? 20 : 17) && lines.at(-1)) lines.push('');
      lines[lines.length - 1] = (lines.at(-1) + ' ' + w).trim();
    }
    if (lines.length > (course ? 3 : 2)) { lines.length = course ? 3 : 2; lines[lines.length - 1] += '…'; }
    const size = n.concept ? 12 : 13, r = n.r * Math.max(scale, 0.7), tall = (lines.length - 1) * (size + 1);
    ctx.font = `${n.id === pick ? 700 : n.concept ? 400 : 550} ${size}px ${FONT}`;
    const half = Math.max(...lines.map(t => ctx.measureText(t).width)) / 2 + 2;
    let x = n.x * scale + ox, y = n.y * scale + oy + r + size + 3;
    if (x > 0 && x < W) x = Math.max(half + 4, Math.min(W - half - 4, x));
    const spot = at => [x - half, at - size, x + half, at + tall + 3];
    const busy = b => b[0] < 0 || b[2] > W || taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);
    // если снизу занято, пробуем сверху; иначе подпись появится при увеличении или выборе
    if (busy(spot(y))) {
      y = n.y * scale + oy - r - tall - 6;
      if (busy(spot(y))) { y = n.y * scale + oy + 4; x = n.x * scale + ox + r + half + 5; }
      if (busy(spot(y))) x = n.x * scale + ox - r - half - 5;
      if (busy(spot(y))) return;
    }
    taken.push(spot(y));
    ctx.textAlign = 'center';
    ctx.lineWidth = 3.5; ctx.lineJoin = 'round'; ctx.strokeStyle = n.concept ? '#ffffffcc' : hue(n.subject)[0];
    ctx.fillStyle = n.concept ? '#5A6475' : '#101623';
    ctx.globalAlpha = dim ? 0.3 : 1;
    lines.forEach((t, i) => { ctx.strokeText(t, x, y + i * (size + 1)); ctx.fillText(t, x, y + i * (size + 1)); });
    ctx.globalAlpha = 1;
  }
  /** Территория предмета: выпуклый контур вокруг его тем со скруглёнными краями. */
  function land(l) {
    const { subject } = l;
    if (l.R) { ctx.beginPath(); ctx.arc(l.x * scale + ox, l.y * scale + oy, l.R * scale, 0, 7); ctx.fillStyle = hue(subject)[0]; ctx.fill(); return; }
    const own = [...l.own].sort((a, b) => a.x - b.x || a.y - b.y);
    if (!own.length) return;
    const half = list => { const out = []; for (const p of list) {
      while (out.length > 1 && (out.at(-1).x - out.at(-2).x) * (p.y - out.at(-2).y) <= (out.at(-1).y - out.at(-2).y) * (p.x - out.at(-2).x)) out.pop();
      out.push(p);
    } return out; };
    ctx.beginPath();
    for (const p of [...half(own), ...half([...own].reverse())]) ctx.lineTo(p.x * scale + ox, p.y * scale + oy);
    ctx.lineTo(own[0].x * scale + ox + 0.1, own[0].y * scale + oy);
    ctx.lineCap = ctx.lineJoin = 'round'; ctx.lineWidth = 2 * PAD * Math.max(scale, 0.55); ctx.strokeStyle = ctx.fillStyle = hue(subject)[0];
    ctx.save(); ctx.globalCompositeOperation = 'source-over'; ctx.fill(); ctx.stroke(); ctx.restore(); ctx.lineCap = 'butt';
  }
  /** Название над кругом предмета, в две строки, если не помещается. */
  function circleName(l) {
    const size = Math.max(11, Math.min(24, 30 * scale)), room = Math.max(l.R * 2 * scale + 12, 40), lines = [''];
    if (l.R * scale < 34) return;
    ctx.font = `750 ${size}px ${FONT}`; ctx.textAlign = 'center';
    for (const w of l.subject.split(' ')) {
      const next = (lines.at(-1) + ' ' + w).trim();
      if (lines.at(-1) && ctx.measureText(next).width > room) lines.push(w); else lines[lines.length - 1] = next;
    }
    if (lines.length > 2) { lines.length = 2; lines[1] += '…'; }
    lines.forEach((t, i) => { while (t.length > 4 && ctx.measureText(t).width > room) t = t.replace(/…$/, '').slice(0, -1).trimEnd() + '…'; lines[i] = t; });
    const x = l.x * scale + ox, y = (l.y - l.R) * scale + oy - 5 - (lines.length - 1) * size * 1.05;
    ctx.fillStyle = hue(l.subject)[1];
    ctx.lineWidth = 4; ctx.lineJoin = 'round'; ctx.strokeStyle = '#fff';
    lines.forEach((t, i) => { ctx.strokeText(t, x, y + i * size * 1.05); ctx.fillText(t, x, y + i * size * 1.05); });
    taken.push([x - room / 2, y - size, x + room / 2, y + lines.length * size]);
  }
  function landName(l) {
    if (l.R) return circleName(l);
    const { subject, own } = l, size = Math.max(16, Math.min(26, 22 * scale));
    if (!own.length) return;
    const top = own.reduce((a, b) => a.y < b.y ? a : b);
    ctx.font = `800 ${size}px ${FONT}`; ctx.textAlign = 'center';
    let text = subject;
    while (text.length > 12 && ctx.measureText(text).width > Math.min(W - 30, 300)) text = text.slice(0, -2).trimEnd() + '…';
    const half = ctx.measureText(text).width / 2, x = Math.max(half + 10, Math.min(W - half - 10, top.x * scale + ox));
    const y = top.y * scale + oy - PAD * Math.max(scale, 0.55) - 6;
    ctx.lineWidth = 5; ctx.lineJoin = 'round'; ctx.strokeStyle = '#fff'; ctx.strokeText(text, x, y);
    ctx.fillStyle = hue(subject)[1]; ctx.fillText(text, x, y);
    taken.push([x - half, y - size, x + half, y + 4]);
  }
  function number(n, x, y, r, color) {
    if (!n.num) return;
    ctx.font = `750 ${r * 0.95}px ${FONT}`; ctx.textAlign = 'center'; ctx.fillStyle = color; ctx.fillText(n.num, x, y + r * 0.34);
  }
  function mark(n, x, y, r) { // состояние видно и без цвета: у пробела дырка, у «почти» половина, у «знаю» галочка
    const disc = (c, k = 1) => { ctx.beginPath(); ctx.arc(x, y, r * k, 0, 7); ctx.fillStyle = c; ctx.fill(); };
    if (n.concept) return disc('#8A94A6');
    if (n.live) disc('#FFED00', 1.75);
    disc('#fff', 1.18);
    if (n.empty && r <= 9) return disc(hue(n.subject)[1], 0.8);
    if (n.empty) {
      disc(hue(n.subject)[0]); ctx.beginPath(); ctx.arc(x, y, r * 0.94, 0, 7); ctx.lineWidth = 2.5; ctx.strokeStyle = hue(n.subject)[1]; ctx.stroke(); number(n, x, y, r, hue(n.subject)[1]); return;
    }
    disc(COLOR[n.level] || hue(n.subject)[1]);
    if (!n.level) number(n, x, y, r, '#fff');
    if (n.level === 'gap') disc('#fff', 0.45);
    if (n.level === 'ok') { ctx.beginPath(); ctx.arc(x, y, r * 0.62, -Math.PI / 2, Math.PI / 2); ctx.fillStyle = '#fff'; ctx.fill(); }
    if (n.level === 'strong') {
      ctx.beginPath(); ctx.moveTo(x - r * 0.42, y + r * 0.02); ctx.lineTo(x - r * 0.1, y + r * 0.36); ctx.lineTo(x + r * 0.46, y - r * 0.34);
      ctx.lineWidth = Math.max(2, r * 0.22); ctx.lineCap = ctx.lineJoin = 'round'; ctx.strokeStyle = '#fff'; ctx.stroke(); ctx.lineCap = 'butt';
    }
  }
  function paint() {
    const near = new Set([pick]);
    if (pick != null) for (const e of edges) { if (e.s.id === pick) near.add(e.t.id); if (e.t.id === pick) near.add(e.s.id); }
    const dimmed = n => pick != null && !near.has(n.id);
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'multiply';
    for (const { a, b, count } of roads) { // дороги между предметами под кругами
      ctx.beginPath(); ctx.moveTo(a.x * scale + ox, a.y * scale + oy); ctx.lineTo(b.x * scale + ox, b.y * scale + oy);
      ctx.lineWidth = Math.min(9, 2 + count * 0.8); ctx.strokeStyle = '#C5CEDC'; ctx.stroke();
    }
    if (roads.length) ctx.globalCompositeOperation = 'source-over';
    if (!course) lands.forEach(land);
    ctx.globalCompositeOperation = 'source-over';
    taken = [];
    if (!course) lands.forEach(landName);
    for (const [term, x, y] of terms) {
      ctx.font = `800 ${Math.max(15, Math.min(30, 40 * scale))}px ${FONT}`; ctx.textAlign = 'left'; ctx.fillStyle = '#101623';
      ctx.fillText(term[0].toUpperCase() + term.slice(1), x * scale + ox, y * scale + oy);
    }
    for (const n of nodes) if (!n.concept) { const x = n.x * scale + ox, y = n.y * scale + oy, r = n.r * Math.max(scale, big ? 0.2 : 0.7) * 0.8; taken.push([x - r, y - r, x + r, y + r]); }
    for (const e of edges) {
      const hot = pick != null && (e.s.id === pick || e.t.id === pick);
      if (big && !hot && e.s.subject !== e.t.subject && (scale < 0.9 || roads.length)) continue;
      if (course && !hot && e.kind !== 'course' && e.score < 0.35) continue; // связи между предметами видны вблизи или у выбранной темы
      ctx.beginPath();
      const ax = e.s.x * scale + ox, ay = e.s.y * scale + oy, bx = e.t.x * scale + ox, by = e.t.y * scale + oy, bend = e.kind === 'concept' ? 0 : 0.1;
      ctx.moveTo(ax, ay); ctx.quadraticCurveTo((ax + bx) / 2 - (by - ay) * bend, (ay + by) / 2 + (bx - ax) * bend, bx, by);
      ctx.lineWidth = e.kind === 'concept' ? 0.8 : e.kind === 'auto' ? 1.4 + e.score * 5 : 2.4;
      ctx.strokeStyle = hot ? '#0050B2' : '#101623';
      ctx.globalAlpha = hot ? 1 : pick != null ? 0.1 : e.kind === 'concept' ? 0.2 : big ? 0.22 : 0.35;
      ctx.stroke();
    }
    for (const n of nodes) {
      const x = n.x * scale + ox, y = n.y * scale + oy, r = n.r * Math.max(scale, big ? 0.2 : 0.7);
      if (x < -30 || x > W + 30 || y < -30 || y > H + 30) continue;
      ctx.globalAlpha = dimmed(n) ? 0.3 : 1;
      mark(n, x, y, r);
      if (n.id === pick) { ctx.beginPath(); ctx.arc(x, y, r + 6, 0, 7); ctx.lineWidth = 3; ctx.strokeStyle = '#0050B2'; ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    const rank = n => (n.id === pick ? 0 : pick != null && near.has(n.id) ? 1 : n.concept ? 5 : n.level === 'gap' ? 2 : 3);
    for (const n of [...nodes].sort((a, b) => rank(a) - rank(b) || b.r - a.r)) if (!big || scale > 0.95 || n.id === pick || near.has(n.id)) label(n, dimmed(n));
    camera = mode === 'rows' && touched ? { ox, oy, scale, whole } : camera;
  }
  function loop() {
    frame = 0;
    if (!canvas.isConnected) return;
    if (heat > 0.02) { tick(); tick(); if (!touched) fit(); }
    paint();
    if (heat > 0.02) ask();
  }
  const ask = () => { frame ||= requestAnimationFrame(loop); };

  function show(n) {
    if (!n || !W) return;
    const i = inset(), m = 50, x = n.x * scale + ox, y = n.y * scale + oy;
    const dx = Math.max(m - x, 0) + Math.min(W - i.right - m - x, 0), dy = Math.max(i.top + m - y, 0) + Math.min(H - i.bottom - m - y, 0);
    if (dx || dy) { ox += dx; oy += dy; touched = true; }
  }

  // ---------- жесты ----------
  let held = null, moved = 0;
  const points = new Map();
  const at = ev => { const b = canvas.getBoundingClientRect(); return [ev.clientX - b.left, ev.clientY - b.top]; };
  const hit = (x, y) => {
    let best = null, dist = 26;
    for (const n of nodes) {
      const d = Math.hypot(n.x * scale + ox - x, n.y * scale + oy - y) - (n.concept ? 0 : n.r * scale / 2);
      if (d < dist) { best = n; dist = d; }
    }
    return best;
  };
  const zoom = (k, x, y) => {
    const next = Math.max(big ? 0.06 : 0.25, Math.min(4, scale * k));
    ox = x - (x - ox) * next / scale; oy = y - (y - oy) * next / scale; scale = next; touched = true; ask();
  };
  canvas.addEventListener('pointerdown', ev => {
    canvas.setPointerCapture(ev.pointerId);
    points.set(ev.pointerId, at(ev)); moved = 0;
    held = points.size === 1 ? hit(...at(ev)) : null;
  });
  canvas.addEventListener('pointermove', ev => {
    const p = points.get(ev.pointerId);
    if (!p) return;
    const q = at(ev), dx = q[0] - p[0], dy = q[1] - p[1];
    moved += Math.abs(dx) + Math.abs(dy);
    if (points.size === 2) {
      const other = [...points].find(([id]) => id !== ev.pointerId)[1];
      const was = Math.hypot(p[0] - other[0], p[1] - other[1]), is = Math.hypot(q[0] - other[0], q[1] - other[1]);
      if (was > 0) zoom(is / was, other[0], other[1]);
    } else if (moved > 6) {
      touched = true;
      if (held) { held.x += dx / scale; held.y += dy / scale; if (!calm.matches && !big) heat = Math.max(heat, 0.25); } else { ox += dx; oy += dy; }
      ask();
    }
    points.set(ev.pointerId, q);
  });
  const up = ev => {
    if (!points.delete(ev.pointerId)) return;
    if (ev.type === 'pointerup' && moved <= 6 && points.size === 0) {
      const [x, y] = at(ev), l = !held && big && lands.find(l => Math.hypot(l.x * scale + ox - x, l.y * scale + oy - y) < l.R * scale);
      if (l) { held = null; return onSubject(l.subject); }
      pick = held?.id ?? null;
      onSelect(held); ask();
    }
    held = null;
  };
  canvas.addEventListener('pointerup', up);
  canvas.addEventListener('pointercancel', up);
  canvas.addEventListener('wheel', ev => { ev.preventDefault(); zoom(Math.exp(-ev.deltaY * 0.0015), ...at(ev)); }, { passive: false });

  new ResizeObserver(() => {
    if (!canvas.isConnected) return;
    W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = W * devicePixelRatio; canvas.height = H * devicePixelRatio;
    if (mode === 'rows' && camera && !touched) { ({ ox, oy, scale, whole } = camera); touched = true; const was = [ox, oy, scale]; fit(); [ox, oy, scale] = was; } else if (!touched) fit();
    if (pick != null) show(byId.get(pick));
    ask();
  }).observe(canvas);
  // при большом графе или отключённой анимации раскладываем сразу
  if (calm.matches) while (heat > 0.02) tick(); else if (!known) for (let i = 0; i < 60; i++) tick();
  document.fonts?.ready.then(ask);
  return {
    /** Выделяет тему и сдвигает карту, если тему закрыла панель. */
    select(id) { pick = id; show(byId.get(id)); ask(); },
    reset() { whole = !whole; touched = mode === 'rows'; fit(); ask(); },
    zoom: k => zoom(k, W / 2, H / 2),
  };
}
