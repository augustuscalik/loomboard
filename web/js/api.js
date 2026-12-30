import { t } from './i18n.js';
export class ApiError extends Error { constructor(status, msg) { super(msg); this.status = status; } }
let onLogout = () => {};
export const setLogout = f => onLogout = f;
export async function api(method, path, body) {
  let r;
  try {
    r = await fetch(path, {
      method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(20000),
    });
  } catch { throw new ApiError(0, t('Cannot reach the server. Check your connection.')); }
  if (r.status === 204) return null;
  const d = await r.json().catch(() => null);
  if (r.ok) return d;
  if (r.status === 401) onLogout();
  throw new ApiError(r.status, typeof d?.detail === 'string' ? d.detail : r.status === 422 ? t('One of the fields is empty or invalid.') : t('Something went wrong on the server. Try again.'));
}
// On disconnect it reconnects at growing intervals. On every connection the server says "hazir", and the screen resyncs from scratch right then.
export function live(onEvent, onState) {
  let wait = 1000, sock, ping, stop = false, timer;
  const go = () => {
    clearTimeout(timer);
    sock = new WebSocket(location.origin.replace(/^http/, 'ws') + '/ws');
    sock.onmessage = e => { const d = JSON.parse(e.data); if (d.t === 'hazir') { wait = 1000; onState(true); } onEvent(d); };
    const say = () => sock.readyState === 1 && sock.send(document.hidden ? 'h' : 'v'); // the server sends a notification if the page is not being looked at
    sock.onopen = () => { say(); ping = setInterval(say, 25000); };
    sock.onclose = () => {
      clearInterval(ping); if (stop) return;
      onState(false); timer = setTimeout(go, wait); wait = Math.min(wait * 2, 30000);
      api('GET', '/api/ben').catch(() => {}); // if the session has ended, returns to the sign-in screen
    };
  };
  const wake = () => { if (stop) return; if (!document.hidden && sock.readyState === 3) go(); else if (sock.readyState === 1) sock.send(document.hidden ? 'h' : 'v'); };
  addEventListener('online', wake); document.addEventListener('visibilitychange', wake);
  go();
  return () => { stop = true; clearTimeout(timer); sock.close(); };
}
