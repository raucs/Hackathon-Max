// Обёртка над MAX Bridge (https://dev.max.ru/docs/webapps/bridge). В обычном браузере работают замены.
const launch = new URLSearchParams(location.hash.slice(1));
export const inMax = launch.has('WebAppData');

export async function boot() {
  if (!inMax) return; // в браузере чужой скрипт не ждём: демо не должно зависеть от сети MAX
  await new Promise(done => {
    const s = document.createElement('script');
    s.src = 'https://st.max.ru/js/max-web-app.js';
    s.onload = s.onerror = done;
    setTimeout(done, 4000);
    document.head.append(s);
  });
  try { window.WebApp?.disableVerticalSwipes?.(); } catch { /* в документации метода нет, поэтому есть и keepOpen */ }
  keepOpen();
}

/**
 * MAX закрывает мини-приложение, если тянуть его вниз. Когда прокручивать вверх уже нечего, такой жест только мешает,
 * поэтому гасим его. Прокрутка списков, касания и движения вбок остаются как были.
 */
function keepOpen() {
  let from = null;
  const canScroll = el => { for (; el && el !== document.documentElement; el = el.parentElement) if (el.scrollTop > 0) return true; return scrollY > 0; };
  document.addEventListener('touchstart', e => { from = e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, { passive: true });
  document.addEventListener('touchmove', e => {
    if (!from || e.touches.length !== 1 || !e.cancelable) return;
    const dx = e.touches[0].clientX - from[0], dy = e.touches[0].clientY - from[1];
    if (dy > 4 && dy > Math.abs(dx) && !canScroll(e.target)) e.preventDefault();
  }, { passive: false });
}

const app = () => (inMax && window.WebApp) || null;
export const initData = () => app()?.initData || launch.get('WebAppData') || '';
/** Кто открыл приложение. Только чтобы заметить смену профиля на устройстве, входом это не считается. */
export const userId = () => String(app()?.initDataUnsafe?.user?.id || '');
export const startParam = () =>
  app()?.initDataUnsafe?.start_param || new URLSearchParams(initData()).get('start_param') ||
  new URLSearchParams(location.search).get('startapp') || '';

/** Ссылки приходят и от людей: открываем только http и https, остальное считаем пустым. */
export function safeUrl(raw) {
  try { const u = new URL(raw, location.origin); return ['http:', 'https:'].includes(u.protocol) ? u.href : null; } catch { return null; }
}

/** Чат открывается прямо в MAX. false: пусть ссылку откроет браузер. */
export function openChat(url) {
  const w = app();
  if (!w?.openMaxLink) return false;
  w.openMaxLink(url);
  return true;
}

/** Обычные ссылки на скачивание в MAX не работают, там файл качает само приложение. false: пусть качает браузер. */
export function download(url, name) {
  const w = app();
  if (!w?.downloadFile) return false;
  Promise.resolve(w.downloadFile(url, name)).catch(() => w.openLink?.(url));
  return true;
}

export function buzz(type) {
  try { app()?.HapticFeedback?.notificationOccurred(type)?.catch?.(() => {}); } catch { /* в вебе не поддерживается */ }
}

export function backButton(visible, onBack) {
  const b = app()?.BackButton;
  if (!b) return;
  try {
    if (!backButton.bound) { b.onClick(onBack); backButton.bound = true; }
    visible ? b.show() : b.hide();
  } catch { /* кнопка «Назад» есть и на экране */ }
}

/** Возвращает 'shared', 'copied', 'cancelled' или 'failed'. */
export async function share(text, link) {
  const w = app();
  try {
    if (w?.shareMaxContent) return (await w.shareMaxContent({ text, link })).status;
    // на компьютере системное окно часто не появляется вовсе, поэтому там сразу копируем ссылку и говорим об этом
    if (navigator.share && matchMedia('(pointer: coarse)').matches) { await navigator.share({ text, url: link }); return 'shared'; }
  } catch (e) {
    if (e?.name === 'AbortError') return 'cancelled';
  }
  return await copy(`${text}\n${link}`) ? 'copied' : 'failed';
}

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* по http буфер закрыт */ }
  const t = document.createElement('textarea');
  t.value = text;
  t.style.cssText = 'position:fixed;opacity:0';
  (document.querySelector('dialog[open]') || document.body).append(t);
  t.select();
  let ok = false;
  try { ok = !!document.execCommand?.('copy'); } catch { /* тогда ссылку покажем в окне */ }
  t.remove();
  return ok;
}
