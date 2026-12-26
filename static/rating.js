// Рейтинг по тестам: место в группе и на факультете. Помощники приходят из app.js.
export function ratingUi({ h, btn, act, get, post, go, toast, refresh, backBtn, tabs, plural }) {
  const points = n => plural(n, 'балл', 'балла', 'баллов');

  const row = (r, scope) => h('div', { class: 'item' + (r.me ? ' mine' : '') }, h('span', { class: 'n' }, String(r.place)),
    h('span', { class: 'grow' }, r.name || h('span', { class: 'soft' }, 'Имя скрыто'), r.me && ', это вы',
      scope === 'faculty' && h('span', { class: 'soft small block' }, r.grp)),
    h('span', { class: 'tag' }, points(r.points)));

  function table(d) {
    if (d.locked) return [h('p', {}, 'Рейтинг видят студенты с привязанной учёткой ВятГУ: так в него не попадут люди из чужих групп.'), btn('Открыть профиль', () => go('profile'), 'main')];
    if (d.scope === 'faculty' && !d.faculty) return h('p', {}, `Не удалось определить факультет по шифру ${d.grp}. Рейтинг группы работает.`);
    return [
      d.me ? h('div', {}, h('p', { class: 'score' }, String(d.me.place), h('small', {}, `-е место из ${d.total}`)),
        h('p', { class: 'gap' }, `У вас ${points(d.me.points)}. `, d.ahead ? `До места выше не хватает ${d.ahead}.` : 'Выше никого нет.'))
        : h('p', {}, 'У вас пока нет баллов. Они появятся после первого верного ответа в тесте.'),
      d.rows.length > 0 && h('div', { class: 'list' }, d.rows.map(r => row(r, d.scope))),
      h('div', { class: 'row wrap' }, btn('Пройти тест', act(() => startQuiz()), 'main'),
        btn(d.shown ? 'Скрыть моё имя' : 'Показать моё имя', act(async () => { await post('/rating/name', { show: !d.shown }); toast(d.shown ? 'Имя скрыто' : 'Имя видно однокурсникам'); await refresh(); }))),
      h('p', { class: 'soft small' }, d.shown ? 'Однокурсники видят ваше имя.' : 'Однокурсники видят ваши баллы без имени.', d.demo && ' Люди и их баллы в демо вымышлены.')];
  }

  let startQuiz;
  const screen = {
    load: ({ scope }) => get('/rating?scope=' + (scope || 'group')),
    view: d => h('div', { class: 'stack' }, backBtn(), h('h1', {}, 'Рейтинг по тестам'),
      tabs('Где сравнивать', [['group', 'Группа'], ['faculty', 'Факультет']], d.scope, scope => go('rating', { scope }, true)),
      h('p', { class: 'soft small' }, `${d.scope === 'group' ? d.grp : d.faculty || d.grp}, ${d.season}`),
      table(d),
      h('h2', {}, 'Как считаются баллы'),
      h('p', {}, `Верный ответ на новый вопрос даёт 1 балл. Засчитывается только первая попытка, повтор того же вопроса ничего не меняет. За одну тему можно получить до ${d.per_topic} баллов, за день до ${d.per_day}.`)),
  };
  return { screen, points, onQuiz: fn => { startQuiz = fn; } };
}
