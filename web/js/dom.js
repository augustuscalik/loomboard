// Every text put on screen is written with textContent; innerHTML is not used in this project.
import { t } from './i18n.js';
export const $ = i => document.getElementById(i);
export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().filter(x => x != null && x !== false));
  return e;
}
let timer;
// act: if [label, action] is given, a button appears next to the toast (e.g. "Undo") and the toast stays longer.
export function toast(msg, act) {
  $('toast').replaceChildren(msg, ...(act ? [h('button', { onclick: () => { $('toast').hidden = true; act[1](); } }, act[0])] : [])); $('toast').hidden = false;
  clearTimeout(timer); timer = setTimeout(() => $('toast').hidden = true, act ? 9000 : 4000);
}
export const LS = {
  g(k) { try { return localStorage.getItem('pp-' + k) || ''; } catch { return ''; } },
  s(k, v) { try { v ? localStorage.setItem('pp-' + k, v) : localStorage.removeItem('pp-' + k); } catch { /* private window */ } },
};
export function closeDlg() { $('dlg').close(); }
export function openDlg(...kids) { $('dlg').replaceChildren(...kids); if (!$('dlg').open) $('dlg').showModal(); }
const NS = 'http://www.w3.org/2000/svg';
export function s(tag, attrs = {}, ...kids) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) e.setAttribute(k, v);
  e.append(...kids.flat(9).filter(x => x != null && x !== false && x !== ''));
  return e;
}
export function download(name, blob) {
  const u = URL.createObjectURL(blob), a = h('a', { href: u, download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 30000);
}
export const fileName = x => (x || '').replace(/[^\p{L}\p{N} _-]/gu, '').trim() || t('project##file name');
export const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
export const today = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
