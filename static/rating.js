// Рейтинг по тестам: место в группе и на потоке. Помощники приходят из app.js.
export function ratingUi({ h, btn, act, get, post, go, toast, refresh, backBtn, tabs, plural }) {
  const points = n => plural(n, 'балл', 'балла', 'баллов');

  /** Цена вопроса, видна до ответа. */
  const FREE = { done: 'Уже засчитан, без баллов', spent: 'Три попытки были, без баллов', topic: 'Предел по теме набран', day: 'Предел на сегодня набран' };
  const price = w => h('span', { class: 'tag' + (w.points ? '' : ' l-none') }, w.points ? `${w.attempt > 1 ? `${w.attempt}-я попытка: ` : ''}+${points(w.points)}` : FREE[w.why]);

  const row = (r, scope) => h('div', { class: 'item' + (r.me ? ' mine' : '') }, h('span', { class: 'n' }, String(r.place)),
    h('span', { class: 'grow' }, r.name || h('span', { class: 'soft' }, 'Имя скрыто'), r.me && ', это вы',
      scope === 'stream' && h('span', { class: 'soft small block' }, r.grp)),
    h('span', { class: 'tag' }, points(r.points)));

  function table(d) {
    if (d.locked) return [h('p', {}, 'Рейтинг видят студенты с привязанной учёткой ВятГУ: так в него не попадут люди из чужих групп.'), btn('Открыть профиль', () => go('profile'), 'main')];
    return [
      d.me ? h('div', {}, h('p', { class: 'score' }, String(d.me.place), h('small', {}, `-е место из ${d.total}`)),
        h('p', { class: 'gap' }, `У вас ${points(d.me.points)}. `, d.ahead ? `До места выше не хватает ${plural(d.ahead, 'балла', 'баллов', 'баллов')}.` : 'Выше никого нет.'))
        : h('p', {}, 'У вас пока нет баллов. Они появятся после первого верного ответа в тесте.'),
      d.rows.length > 0 && h('div', { class: 'list' }, d.rows.map(r => row(r, d.scope))),
      h('div', { class: 'row wrap' }, btn('Пройти тест', act(() => startQuiz()), 'main'),
        !d.demo && btn(d.shown ? 'Скрыть моё имя' : 'Показать моё имя', act(async () => { await post('/rating/name', { show: !d.shown }); toast(d.shown ? 'Имя скрыто' : 'Имя видно однокурсникам'); await refresh(); }))),
      h('p', { class: 'soft small' }, d.demo ? 'Люди и начальные баллы в демо вымышлены, поэтому имена видны. В настоящей группе имя появится, только если студент сам разрешит.' : d.shown ? 'Однокурсники видят ваше имя.' : 'Однокурсники видят ваши баллы без имени.')];
  }

  let startQuiz;
  const screen = {
    load: ({ scope }) => get('/rating?scope=' + (scope || 'group')),
    view: d => h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Рейтинг по тестам'),
      tabs('Где сравнивать', [['group', 'Группа'], ['stream', 'Поток']], d.scope, scope => go('rating', { scope }, true)),
      h('p', { class: 'soft small' }, `${d.scope === 'group' ? d.grp : d.stream}, ${d.season}`),
      table(d),
      h('h2', {}, 'Как считаются баллы'),
      h('p', {}, `Верный ответ с первой попытки даёт ${points(d.pay[0])}, со второй ${d.pay[1]}, с третьей ${d.pay[2]}, дальше ноль. Засчитанный вопрос второй раз баллов не даёт, даже в другой формулировке. Набранное не отнимается.`),
      h('p', {}, `За одну тему можно получить до ${points(d.per_topic)}, за день до ${d.per_day}. Знания на графе обновляются при любой попытке.`)),
  };
  return { screen, points, price, onQuiz: fn => { startQuiz = fn; } };
}
