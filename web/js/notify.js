// Install on the phone, and notifications. The service worker registers in every browser; notification permission is asked only when the button is pressed.
import { $, h, toast, openDlg, closeDlg } from './dom.js';
import { api } from './api.js';
import { t } from './i18n.js';

const can = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const ios = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
let reg = null, sub = null;
const bytes = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
const text = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
function label() { $('bell').textContent = sub ? t('Notifications on') : t('Notifications off'); $('bell').setAttribute('aria-pressed', String(!!sub)); }
const save = s => api('POST', '/api/bildirim', { endpoint: s.endpoint, p256dh: text(s.getKey('p256dh')), auth: text(s.getKey('auth')) });

async function turnOn() {
  if (!can || !reg) return openDlg(h('h3', {}, t('Notifications')), h('p', {}, ios && !installed
    ? t('On iPhone and iPad, notifications need the app on your Home Screen: tap Share in Safari, choose "Add to Home Screen", then open it from there and press this button again.')
    : t('This browser does not support notifications.')), h('div', { class: 'end' }, h('button', { class: 'hot', onclick: closeDlg }, t('OK'))));
  if (await Notification.requestPermission() !== 'granted') return toast(t('Notification permission was not granted. You can allow it in the site settings of your browser.'));
  const { key } = await api('GET', '/api/bildirim');
  sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
  await save(sub); toast(t('Notifications are on. You will be told about messages that arrive while you are not looking at the app.'));
}
async function turnOff() {
  const s = sub; sub = null; label();
  await api('DELETE', '/api/bildirim', { endpoint: s.endpoint }).catch(() => {}); await s.unsubscribe().catch(() => {});
  toast(t('Notifications turned off on this device.'));
}
/** Before sign-out: this device must not get someone else's notifications. */
export async function forget() { if (sub) { await sub.unsubscribe().catch(() => {}); sub = null; } }
/** onOpen(pid): when a notification is clicked. */
export async function start(onOpen) {
  $('bell').hidden = false; label();
  $('bell').onclick = async () => { $('bell').disabled = true; try { await (sub ? turnOff() : turnOn()); } catch (e) { toast(e.message || t('Could not turn on notifications.')); } $('bell').disabled = false; label(); };
  if (!('serviceWorker' in navigator)) return;
  navigator.serviceWorker.addEventListener('message', e => { if (e.data && 'open' in e.data) onOpen(e.data.open); });
  try {
    reg = await navigator.serviceWorker.register('/sw.js');
    if (!can) return;
    sub = await reg.pushManager.getSubscription();
    if (sub && Notification.permission === 'granted') await save(sub).catch(() => {}); // if the session was renewed, the subscription is tied to the new session
    else if (sub) { await sub.unsubscribe().catch(() => {}); sub = null; }
    label();
  } catch { /* service worker could not be installed: the app works without it too */ }
}
