// Граф знаний на canvas: раскладка силами, перетаскивание, масштаб, выбор узла.
const COLOR = { gap: '#C4231A', ok: '#E08A00', strong: '#1B7A43', '': '#98A1AD' };
const calm = matchMedia('(prefers-reduced-motion: reduce)');

const places = new Map(); // где стояли узлы: при обновлении граф не прыгает, новая тема въезжает к соседям

export function drawGraph(canvas, data, { onSelect, selected = null }) {
  const ctx = canvas.getContext('2d');
  const subjects = [...new Set(data.nodes.map(n => n.subject))];
  const nodes = data.nodes.map((n, i) => {
    const s = subjects.indexOf(n.subject), a = s / subjects.length * Math.PI * 2;
    return { ...n, r: 5, x: Math.cos(a) * 170 + Math.cos(i * 2.4) * 40, y: Math.sin(a) * 210 + Math.sin(i * 2.4) * 40, vx: 0, vy: 0 };
  });
  const byId = new Map(nodes.map(n => [n.id, n]));
  let known = 0;
  for (const n of nodes) {
    const p = places.get(n.id), near = !p && data.links.map(l => l.a === n.id ? l.b : l.b === n.id ? l.a : null).map(id => places.get(id)).find(Boolean);
    if (p) { [n.x, n.y] = p; known++; } else if (near) { n.x = near[0] + 30; n.y = near[1] + 30; }
  }
  const edges = data.links.map(l => ({ ...l, s: byId.get(l.a), t: byId.get(l.b), len: 135 }));
  for (const e of edges) { e.s.r = Math.min(12, e.s.r + 1); e.t.r = Math.min(12, e.t.r + 1); }
  for (const c of data.concepts || []) {
    const near = c.materials.map(id => byId.get(id)).filter(Boolean);
    if (near.length < 2) continue;
    const n = { id: 'c:' + c.name, title: c.name, concept: true, r: 2.5, vx: 0, vy: 0,
      x: near.reduce((a, b) => a + b.x, 0) / near.length + Math.random() * 20, y: near.reduce((a, b) => a + b.y, 0) / near.length };
    nodes.push(n);
    for (const m of near) edges.push({ s: n, t: m, kind: 'concept', len: 75 });
  }

  let W = 0, H = 0, scale = 1, ox = 0, oy = 0, heat = !known ? 1 : known === data.nodes.length ? 0.1 : 0.5, frame = 0, touched = false, pick = selected;
  function tick() {
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        let dx = a.x - b.x, dy = a.y - b.y;
        const d2 = dx * dx + dy * dy + 60;
        const f = (a.concept || b.concept ? 2500 : 11000) / d2 / Math.sqrt(d2) * heat;
        dx *= f; dy *= f;
        a.vx += dx; a.vy += dy; b.vx -= dx; b.vy -= dy;
        if (!a.concept && a.subject === b.subject) { // материалы одного предмета держатся рядом
          const k = 0.006 * heat;
          a.vx -= (a.x - b.x) * k; a.vy -= (a.y - b.y) * k; b.vx += (a.x - b.x) * k; b.vy += (a.y - b.y) * k;
        }
      }
      a.vx -= a.x * 0.014 * heat; a.vy -= a.y * 0.007 * heat; // экран телефона вытянут, граф тоже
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
  function fit() {
    if (!nodes.length || !W) return;
    const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    // поля в пикселях экрана: по бокам подписи, снизу кнопки масштаба
    scale = Math.min(1.5, (W - 120) / (x1 - x0 || 1), (H - 130) / (y1 - y0 || 1));
    ox = W / 2 - (x0 + x1) / 2 * scale; oy = 30 + (H - 130) / 2 - (y0 + y1) / 2 * scale;
  }
  let taken = [];
  function label(n, dim) {
    const words = n.title.split(' '), lines = [''];
    for (const w of words) {
      if ((lines.at(-1) + ' ' + w).length > 17 && lines.at(-1)) lines.push('');
      lines[lines.length - 1] = (lines.at(-1) + ' ' + w).trim();
    }
    if (lines.length > 2) { lines.length = 2; lines[1] += '…'; }
    const size = n.concept ? 10.5 : 12, r = n.r * Math.max(scale, 0.7), tall = (lines.length - 1) * (size + 1);
    ctx.font = `${n.id === pick ? 600 : 400} ${size}px system-ui,sans-serif`;
    const half = Math.max(...lines.map(t => ctx.measureText(t).width)) / 2 + 2;
    let x = n.x * scale + ox, y = n.y * scale + oy + r + size + 3;
    if (x > 0 && x < W) x = Math.max(half + 4, Math.min(W - half - 4, x));
    const spot = at => [x - half, at - size, x + half, at + tall + 3];
    const busy = b => taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);
    // если снизу занято, пробуем сверху; иначе подпись появится при увеличении или выборе
    if (busy(spot(y))) { y = n.y * scale + oy - r - tall - 6; if (busy(spot(y))) return; }
    taken.push(spot(y));
    ctx.textAlign = 'center';
    ctx.lineWidth = 3; ctx.strokeStyle = '#fff';
    ctx.fillStyle = n.concept ? '#5D6673' : '#15181E';
    ctx.globalAlpha = dim ? 0.3 : 1;
    lines.forEach((t, i) => { ctx.strokeText(t, x, y + i * (size + 1)); ctx.fillText(t, x, y + i * (size + 1)); });
    ctx.globalAlpha = 1;
  }
  function paint() {
    const near = new Set([pick]);
    if (pick != null) for (const e of edges) { if (e.s.id === pick) near.add(e.t.id); if (e.t.id === pick) near.add(e.s.id); }
    const dimmed = n => pick != null && !near.has(n.id);
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    ctx.clearRect(0, 0, W, H);
    for (const e of edges) {
      const hot = pick != null && (e.s.id === pick || e.t.id === pick);
      ctx.beginPath();
      ctx.moveTo(e.s.x * scale + ox, e.s.y * scale + oy); ctx.lineTo(e.t.x * scale + ox, e.t.y * scale + oy);
      ctx.lineWidth = e.kind === 'concept' ? 0.6 : e.kind === 'auto' ? 0.8 + e.score * 3 : 2;
      ctx.strokeStyle = hot ? '#0050B2' : '#B4BBC5';
      ctx.globalAlpha = pick != null && !hot ? 0.35 : e.kind === 'concept' ? 0.7 : 1;
      ctx.stroke();
    }
    for (const n of nodes) {
      const x = n.x * scale + ox, y = n.y * scale + oy, r = n.r * Math.max(scale, 0.7);
      ctx.globalAlpha = dimmed(n) ? 0.25 : 1;
      if (n.live) { // лекция идёт сейчас
        ctx.beginPath(); ctx.arc(x, y, r + 7, 0, 7); ctx.fillStyle = '#FFED00'; ctx.fill();
      }
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
      ctx.fillStyle = n.empty ? '#fff' : n.concept ? '#98A1AD' : COLOR[n.level]; ctx.fill();
      if (n.empty) { ctx.lineWidth = 1.5; ctx.strokeStyle = '#5D6673'; ctx.stroke(); }
      if (n.id === pick) { ctx.lineWidth = 2; ctx.strokeStyle = '#0050B2'; ctx.stroke(); }
      if (n.level === 'gap') { // пробел виден и без цвета
        ctx.beginPath(); ctx.arc(x, y, r + 3, 0, 7); ctx.lineWidth = 1.5; ctx.strokeStyle = COLOR.gap; ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
    taken = [];
    const rank = n => (n.id === pick ? 0 : pick != null && near.has(n.id) ? 1 : n.concept ? 5 : n.level === 'gap' ? 2 : 3);
    for (const n of [...nodes].sort((a, b) => rank(a) - rank(b) || b.r - a.r)) label(n, dimmed(n));
  }
  function loop() {
    frame = 0;
    if (!canvas.isConnected) return;
    if (heat > 0.02) { tick(); tick(); if (!touched) fit(); }
    paint();
    if (heat > 0.02) ask();
  }
  const ask = () => { frame ||= requestAnimationFrame(loop); };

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
    const next = Math.max(0.25, Math.min(4, scale * k));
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
      if (held) { held.x += dx / scale; held.y += dy / scale; if (!calm.matches) heat = Math.max(heat, 0.25); } else { ox += dx; oy += dy; }
      ask();
    }
    points.set(ev.pointerId, q);
  });
  const up = ev => {
    if (!points.delete(ev.pointerId)) return;
    if (ev.type === 'pointerup' && moved <= 6 && points.size === 0) {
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
    if (!touched) fit();
    ask();
  }).observe(canvas);
  // при большом графе или отключённой анимации раскладываем сразу
  if (calm.matches || nodes.length > 120) while (heat > 0.02) tick(); else if (!known) for (let i = 0; i < 60; i++) tick();
  return {
    select(id) { pick = id; ask(); },
    reset() { touched = false; fit(); ask(); },
    zoom: k => zoom(k, W / 2, H / 2),
  };
}
