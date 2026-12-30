import { h } from './dom.js';
// Small markdown: bold, code, list, heading. Produces no HTML, returns DOM nodes.
const URL_RE = /(https?:\/\/[^\s<>"'`]+)/;
// A link is clickable only if it is http(s); trailing punctuation is not part of the link.
export function linkify(t) {
  return String(t ?? '').split(URL_RE).filter(Boolean).flatMap(p => {
    if (!/^https?:\/\//.test(p)) return [p];
    const tail = p.match(/[.,;:!?)\]]+$/)?.[0] || '', u = tail ? p.slice(0, -tail.length) : p;
    return [h('a', { href: u, target: '_blank', rel: 'noopener noreferrer' }, u), tail].filter(Boolean);
  });
}
function inline(t) {
  return t.split(/(`[^`]+`|\*\*.+?\*\*)/).filter(Boolean).flatMap(p =>
    /^`[^`]+`$/.test(p) ? [h('code', {}, p.slice(1, -1))] : /^\*\*.+\*\*$/.test(p) ? [h('b', {}, linkify(p.slice(2, -2)))] : linkify(p));
}
export function richText(s) {
  const out = []; let ul = null, pre = null;
  for (const l of String(s ?? '').split('\n')) {
    if (l.startsWith('```')) { if (pre) pre = null; else out.push(pre = h('pre')); ul = null; continue; }
    if (pre) { pre.append(l + '\n'); continue; }
    const m = l.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
    if (m) { if (!ul) out.push(ul = h('ul')); ul.append(h('li', {}, inline(m[1]))); continue; }
    ul = null;
    const b = l.match(/^#+\s+(.*)/);
    if (l.trim()) out.push(h('p', {}, b ? h('b', {}, inline(b[1])) : inline(l)));
  }
  return out;
}
