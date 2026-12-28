// Нейросеть: согласие, конспект в порядок, вопросы по тексту и вопрос к справочнику своими словами.
export function aiUi({ h, btn, act, get, post, sheet, toast, refresh, render, startQuiz, cfg, me }) {
  const on = () => !!cfg().llm;

  /** Спрашивает один раз, до первой отправки. Возвращает true, если можно отправлять. */
  function allow() {
    if (me().ai === 'yes') return Promise.resolve(true);
    return new Promise(done => {
      const answer = ok => act(async () => { await post('/ai/consent', { ok }); me().ai = ok ? 'yes' : 'no'; done(ok); d.close(); });
      const d = sheet('Отправлять текст нейросети?',
        h('p', {}, `Ответ готовит внешний сервис: ${cfg().llm}. Туда уйдёт текст конспекта, лекции или вопрос.`),
        h('p', {}, 'Имена, логины, телефоны, почту и шифры групп мы заменяем метками, но программа может что-то пропустить. Не отправляйте личное и чужие тексты без согласия автора.'),
        h('p', {}, 'Если согласитесь, по конспектам, которые вы пишете сами, вопросы для теста будут составляться автоматически. Отказаться можно в профиле, без нейросети всё остальное работает.'),
        btn('Согласен', answer(true), 'main'), btn('Не отправлять', answer(false)));
      d.addEventListener('close', () => done(false));
    });
  }

  /** Окно ожидания: сервис отвечает по одному, поэтому показываем, сколько запросов впереди. */
  async function wait(title, path, body) {
    const line = h('p', { role: 'status' }, 'Отправляю');
    const d = sheet(title, line, h('p', { class: 'small soft' }, 'Нейросеть отвечает не сразу. Если закрыть окно, ответ не покажем.'));
    let open = true, timer;
    d.addEventListener('close', () => { open = false; clearTimeout(timer); });
    const tick = async () => {
      const { ahead } = await get('/ai/queue').catch(() => ({ ahead: 0 }));
      if (!open) return;
      line.textContent = ahead ? `Нейросеть занята, запросов в очереди: ${ahead}` : 'Нейросеть отвечает';
      timer = setTimeout(tick, 3000);
    };
    timer = setTimeout(tick, 700);
    try { const r = await post(path, body); return open ? r : null; } finally { if (open) d.close(); }
  }

  const tidy = m => act(async () => {
    if (!await allow()) return;
    const r = await wait('Привожу конспект в порядок', `/ai/materials/${m.id}/tidy`);
    if (!r) return;
    const d = sheet('Предложение нейросети',
      h('p', { class: 'small soft' }, 'Это правка вашего текста. Сверьте смысл: нейросеть могла ошибиться.'),
      h('article', { class: 'answer' }, render(r.text, () => {})),
      r.unclear.length > 0 && [h('h2', {}, 'Что уточнить'), h('div', { class: 'list' }, r.unclear.map(x => h('div', { class: 'item' }, h('div', { class: 'grow' }, x.ask, h('span', { class: 'soft small block' }, `«${x.quote}»`)))))],
      r.dropped > 0 && h('p', { class: 'small' }, `Убрали предложений, которых не было в вашем тексте: ${r.dropped}.`),
      r.lost.length > 0 && h('p', { class: 'small late' }, `Могло потеряться: ${r.lost.join(', ')}.`),
      btn('Заменить мой конспект', act(async () => { await post(`/ai/materials/${m.id}/apply`, { body: r.text }); d.close(); await refresh(); toast('Готово, прежний текст можно вернуть'); }), 'main'));
  });

  const questions = m => act(async () => {
    if (!await allow()) return;
    if (await wait('Составляю вопросы', `/ai/materials/${m.id}/questions`)) await startQuiz({ material_id: m.id });
  });

  /** Лекция из Moodle и конспект по длинному тексту. Идёт на сервере и продолжается, если окно закрыть. */
  const lecture = m => act(async () => {
    if (on()) await allow(); // без согласия придёт сам текст лекции
    const path = `/lectures/${m.id}`, line = h('p', { role: 'status' }, 'Начинаю');
    await post(path);
    const d = sheet(m.body ? 'Делаю конспект' : 'Беру лекцию из Moodle', line, h('p', { class: 'small soft' }, 'Большая лекция занимает несколько минут. Окно можно закрыть, конспект появится в этой теме.'));
    let open = true;
    d.addEventListener('close', () => { open = false; });
    for (;;) {
      await new Promise(done => setTimeout(done, 2000));
      if (!open) return;
      const s = await get(path).catch(e => { if (e.status) throw e; return { state: 'work', text: 'Нет связи, жду' }; });
      if (!open) return;
      line.textContent = s.text;
      if (s.state === 'work') continue;
      d.close();
      await refresh();
      return s.state === 'done' ? toast(s.text) : sheet('Не получилось', h('p', {}, s.text));
    }
  });
  const LONG = 12000; // такой текст целиком в порядок не приводим, а делаем по нему конспект

  /** Кнопки под конспектом. Чужой материал нейросети не отправляем. */
  const forMaterial = m => m.mine && !m.body && m.moodle ? h('div', { class: 'row wrap' }, btn(on() ? 'Сделать конспект из лекции Moodle' : 'Взять лекцию из Moodle', lecture(m), 'main'))
    : m.mine && m.body && on() && [h('h2', {}, 'Нейросеть'),
    h('div', { class: 'row wrap' }, m.body.length > LONG ? btn('Сделать конспект', lecture(m)) : btn('Привести в порядок', tidy(m)), btn('Тест с новыми вопросами', questions(m)))];

  const forProfile = () => on() && btn(me().ai === 'yes' ? 'Запретить отправку нейросети' : 'Разрешить нейросеть', act(async () => {
    if (me().ai !== 'yes') await allow();
    else { await post('/ai/consent', { ok: false }); toast('Больше ничего не отправляем'); }
    await refresh();
  }));

  const ask = async q => (await allow()) ? wait('Ищу в справочнике', '/ai/directory', { q }) : null;
  return { on, forMaterial, forProfile, ask };
}
