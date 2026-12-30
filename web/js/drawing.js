// Drawing screen: the v1 engine, with SVG nodes (no HTML built from text).
import { $, h, s, toast, LS, openDlg, closeDlg, download, fileName, uid } from './dom.js';
import { t, tn, loc } from './i18n.js';
import { api } from './api.js';
import { subOpts, subNow, addParts } from './records.js';
import { analyze, wireCsv, pinCsv, fmtGauge, fmtLength } from './drawing-lists.js';
import { SYM, BOX, BOXCAT } from './symbols.js';
import * as store from './drawing-store.js';
import { D, route, nearest, segments } from './routing.js';

const phone = matchMedia('(max-width:759px)'), sv = $('svg'), HOT = 'var(--hot)', LINE = 'var(--line)';
// On phones the drawing is view-only at first; turning on "Edit mode" makes it editable as on desktop.
let touchEdit = false; const ro = () => phone.matches && !touchEdit;
function setEdit(v) { touchEdit = v && phone.matches; $('tedit').setAttribute('aria-pressed', String(touchEdit)); $('p-draw').toggleAttribute("data-edit", touchEdit); if (!touchEdit) { sel.clear(); pend = null; } render(); }
// [color, name, shortcut letter]. Pressing the same letter again moves to that letter's next color.
// The letters vary by language too (lowercase in the dictionary); R and F (rotate, mirror) and the AUTO letter cannot be used.
const WC = {
  red: ['#d4351c', t('Red (12V)'), t('d##key: red')], brown: ['#94602c', t('Brown (ground)'), t('b##key: brown')], black: [LINE, t('Black'), t('b##key: black')], yellow: ['#c99b00', t('Yellow (CAN H)'), t('y##key: yellow')],
  green: ['#2f9142', t('Green (CAN L)'), t('g##key: green')], blue: ['#2f74d6', t('Blue'), t('b##key: blue')], purple: ['#8a58cc', t('Purple'), t('p##key: purple')], orange: ['#e07b00', t('Orange (5V)'), t('o##key: orange')],
  gray: ['#8a9296', t('Gray'), t('g##key: gray')], white: ['#ffffff', t('White'), t('w##key: white')], pink: ['#e0559a', t('Pink'), t('p##key: pink')],
}, AUTO = t('a##key: automatic color');
const wc = (c, d) => Object.hasOwn(WC, c) ? WC[c][0] : d;
let pid = '', boards = [], B = null, buffer = null, load = 0;
let sel = new Set(), V = { x: 0, y: 0, k: 1 }, fitted = false, mode = 'sel', pend = null, act = null, mouse = null, tag = '';
let paths = new Map(), segs = [], obs = [], ink = LS.g('renk') || 'auto'; // last drawn wire paths, obstacles, selected wire color
const ptr = new Map(), visible = () => !$('p-draw').hidden && !$('work').hidden;
const sym = k => Object.hasOwn(SYM, k) ? SYM[k] : null, isBox = k => k === 'box' || k === 'conn', R10 = n => Math.round(n / 10) * 10;

/* ---- geometry (v1) ---- */
function geo(it) {
  const S = sym(it.type); if (S) return { w: S.w, h: S.h, pins: S.pins.map(([n, x, y, d]) => ({ n, x, y, d })) };
  if (isBox(it.type)) {
    const L = it.pinsL || [], R = it.pinsR || [], w = Math.max(it.w || 150, 80), H = Math.max(it.h || 0, 50 + 20 * Math.max(L.length, R.length, .5));
    return { w, h: H, pins: [...L.map((n, i) => ({ n, x: 0, y: 40 + 20 * i, d: 'l' })), ...R.map((n, i) => ({ n, x: w, y: 40 + 20 * i, d: 'r' }))] };
  }
  if (it.type === 'node') return { w: 12, h: 12, pins: [{ n: '1', x: 6, y: 6, d: null }] };
  if (it.type === 'zone') return { w: it.w || 300, h: it.h || 200, pins: [] };
  if (it.type === 'note') { const l = String(it.label || '').split('\n'); return { w: Math.max(...l.map(x => x.length)) * 8 + 10, h: l.length * 20 + 6, pins: [] }; }
  const p = it.pts || []; return { w: Math.max(10, ...p.filter((_, i) => !(i % 2))), h: Math.max(10, ...p.filter((_, i) => i % 2)), pins: [] };
}
// Orientation: symbols and boxes turn around their centers (rot: 0, 90, 180, 270); mirror (flip) swaps left and right before turning.
const TURN = { t: 'r', r: 'b', b: 'l', l: 't' }, MIR = { l: 'r', r: 'l' }, turns = k => !!sym(k) || isBox(k);
const rotOf = it => turns(it.type) ? ((Math.round((it.rot || 0) / 90) * 90) % 360 + 360) % 360 : 0;
function turn(it, g, x, y, d) { // point relative to the item's own corner > its place in the drawing
  x -= g.w / 2; y -= g.h / 2; if (it.flip && turns(it.type)) { x = -x; d = MIR[d] || d; }
  for (let i = rotOf(it) / 90; i > 0; i--) { [x, y] = [-y, x]; d = TURN[d]; }
  return { x: it.x + g.w / 2 + x, y: it.y + g.h / 2 + y, d };
}
function pins(it) { const g = geo(it); return g.pins.map(p => ({ n: p.n, ...turn(it, g, p.x, p.y, p.d) })); }
function bbox(it, g = geo(it)) { const t = rotOf(it) % 180, w = t ? g.h : g.w, H = t ? g.w : g.h; return { x: it.x + (g.w - w) / 2, y: it.y + (g.h - H) / 2, w, h: H }; } // the area it covers after turning
function end(e) {
  const it = B.items.find(i => i.id === e.i); if (!it) return null; const p = pins(it).find(q => q.n === e.p); if (p) return p;
  const g = geo(it); return { x: it.x + g.w / 2, y: it.y + g.h / 2, d: 'b' };
}
function obstacles() {
  return B.items.filter(i => sym(i.type) || isBox(i.type)).map(i => {
    const b = bbox(i); return [b.x + 2, b.y + 2, b.x + b.w - 2, b.y + b.h - 2];
  });
}

/* ---- connections ---- */
const isNode = i => B.items.find(x => x.id === i)?.type === 'node', at = (w, i) => w.a.i === i || w.b.i === i;
const endKey = e => isNode(e.i) ? e.i : e.i + ' ' + e.p; // ends at the same point give the same key
function net(w) { // electrically joined wires and the pins they connect to
  const wires = new Set([w]), keys = new Set([endKey(w.a), endKey(w.b)]); let n;
  do { n = wires.size; for (const x of B.wires) if (!wires.has(x) && (keys.has(endKey(x.a)) || keys.has(endKey(x.b)))) { wires.add(x); keys.add(endKey(x.a)); keys.add(endKey(x.b)); } } while (wires.size > n);
  const pinsAt = new Map(); for (const x of wires) for (const e of [x.a, x.b]) if (!isNode(e.i)) pinsAt.set(endKey(e), e);
  return { ids: new Set([...wires].map(x => x.id)), ends: [...pinsAt.values()].map(e => { const it = B.items.find(i => i.id === e.i); return `${it?.label || sym(it?.type)?.n || '?'} · ${e.p}`; }) };
}
function pinAt(p, max, nodes) { // nearest pin; when starting (no nodes) the area does not cover the body of a small symbol
  let best = null;
  for (const it of B.items) if (nodes || it.type !== 'node') { const g = geo(it), r = nodes ? max : Math.min(max, Math.max(9, Math.min(g.w, g.h) * .3)); for (const q of pins(it)) { const m = Math.hypot(q.x - p[0], q.y - p[1]); if (m <= r && (!best || m < best.m)) best = { i: it.id, p: q.n, x: q.x, y: q.y, d: q.d, m }; } }
  return best;
}
function wireAt(p, r, skip) { let best = null; for (const [id, P] of paths) { if (id === skip) continue; const q = nearest(P, ...p); if (q && q.m <= r && (!best || q.m < best.m)) best = { w: id, ...q, d: null }; } return best; }
function target(p, from) { const q = pinAt(p, Math.max(12, 18 / V.k), true); return q && !(q.i === from.i && q.p === from.p) ? q : wireAt(p, Math.max(8, 12 / V.k), from.w); }
// If the end is on a wire, splits that wire in two and puts a junction in between.
function solid(e) {
  if (!e.w) return { i: e.i, p: e.p }; const w = B.wires.find(x => x.id === e.w); if (!w) return null;
  const n = { id: uid(), type: 'node', x: e.x - 6, y: e.y - 6 }; B.items.push(n);
  B.wires.push({ id: uid(), a: { i: n.id, p: '1' }, b: w.b, color: w.color }); w.b = { i: n.id, p: '1' }; return { i: n.id, p: '1' };
}
function inkFor(a, b) {
  if (ink !== 'auto') return ink;
  for (const e of [a, b].filter(Boolean)) { const w = e.w ? B.wires.find(x => x.id === e.w) : isNode(e.i) && B.wires.find(x => at(x, e.i)); if (w) return w.color; }
  return b?.p ? autoColor(a.p || '', b.p) : 'black';
}
function link(a, b) {
  pend = null; if (!a.w && a.i === b.i && a.p === b.p) return; const color = inkFor(a, b), x = solid(a), y = solid(b);
  if (x && y) B.wires.push({ id: uid(), a: x, b: y, color });
}
function tidy() { // a junction left with two wires becomes a plain wire; one left with none is deleted
  for (const n of B.items.filter(i => i.type === 'node')) {
    const ws = B.wires.filter(w => at(w, n.id)); if (!ws.length) { B.items = B.items.filter(i => i !== n); continue; } if (ws.length !== 2) continue;
    const far = w => w.a.i === n.id ? w.b : w.a, [p, q] = ws; if (endKey(far(p)) === endKey(far(q)) || far(p).i === n.id) continue;
    [p.a, p.b] = [far(p), far(q)]; if (!p.label && q.label) p.label = q.label; B.wires = B.wires.filter(w => w !== q); B.items = B.items.filter(i => i !== n);
  }
}

/* ---- drawing ---- */
// f: the field edited when clicked (label, L0, R2…)
const T = (x, y, v, a = 'start', z = 13, w, f) => s('text', { x, y, 'text-anchor': a, 'font-size': z, fill: LINE, 'font-weight': w, 'data-t': f, cursor: f && 'text' }, String(v ?? ''));
const parsed = {}; // symbol drawings are constant; parsed once, then cloned
function shape(k, stroke, face = 'var(--face)') {
  parsed[k] ??= document.importNode(new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg">${SYM[k].d}</svg>`, 'image/svg+xml').documentElement, true);
  return [...parsed[k].cloneNode(true).children].map(e => { const c = e.getAttribute('class'); e.removeAttribute('class'); if (c === 'f' && face) e.setAttribute('fill', face); if (c === 'k') e.setAttribute('fill', stroke); return e; });
}
const hand = (it, g) => ro() ? null : s('rect', { 'data-h': it.id, x: bbox(it, g).x + bbox(it, g).w - 8, y: bbox(it, g).y + bbox(it, g).h - 8, width: 16, height: 16, rx: 3, fill: HOT, cursor: 'nwse-resize' });
function itemSvg(it) {
  if (it.type === 'node') {
    const w = B.wires.find(x => at(x, it.id)), on = sel.has(it.id), c = wc(w?.color, LINE), x = it.x + 6, y = it.y + 6;
    return s('g', { 'data-i': it.id }, s('circle', { cx: x, cy: y, r: 11, fill: 'transparent' }), s('circle', { cx: x, cy: y, r: 5.5, fill: c, stroke: on ? HOT : c === '#ffffff' ? LINE : 'var(--sheet)', 'stroke-width': on ? 3 : 1 }));
  }
  const out = shapeOf(it); if (sel.has(it.id) && wc(it.color)) { const g = bbox(it); out.push(s('rect', { x: g.x - 5, y: g.y - 5, width: g.w + 10, height: g.h + 10, rx: 4, fill: 'none', stroke: HOT, 'stroke-width': 1.5, 'stroke-dasharray': '5 4', 'pointer-events': 'none' })); }
  return out;
}
function shapeOf(it) {
  const g = geo(it), on = sel.has(it.id), k = { 'data-i': it.id }, own = wc(it.color), st = own || (on ? HOT : LINE), frame = { x: it.x, y: it.y, width: g.w, height: g.h };
  if (it.type === 'zone') return [s('g', k, s('rect', { ...frame, rx: 10, fill: 'var(--zone)', stroke: own || (on ? HOT : 'var(--dot)'), 'stroke-width': 2 }), T(it.x + 14, it.y + 26, it.label, 'start', 18, 700, 'label')), on && hand(it, g)];
  if (it.type === 'pen') {
    const p = it.pts || [], q = []; for (let i = 0; i < p.length; i += 2) q.push((it.x + p[i]) + ' ' + (it.y + p[i + 1]));
    const l = { points: q.join(' '), fill: 'none' }; return [s('g', k, s('polyline', { ...l, stroke: 'transparent', 'stroke-width': 16 }), s('polyline', { ...l, stroke: st, 'stroke-width': 2.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }))];
  }
  if (it.type === 'note') return [s('g', k, s('rect', { ...frame, fill: 'transparent', stroke: on ? HOT : 'none' }), String(it.label || '').split('\n').map((l, i) => T(it.x + 5, it.y + 18 + 20 * i, l, 'start', 15, null, 'label')))];
  const P = pins(it), S = sym(it.type), out = [], bb = bbox(it, g), area = { x: bb.x, y: bb.y, width: bb.w, height: bb.h };
  if (isBox(it.type)) { // on an upright box the title and the top/bottom pin names read bottom to top
    const a = turn(it, g, 0, 27), z = turn(it, g, g.w, 27), c = turn(it, g, g.w / 2, 14), up = rotOf(it) % 180, nL = (it.pinsL || []).length;
    const Vt = (x, y, ...r) => { const e = T(x, y, ...r); e.setAttribute('transform', `rotate(-90 ${x} ${y})`); return e; };
    out.push(s('g', k, s('rect', { ...area, rx: it.type === 'conn' ? 14 : 4, fill: 'var(--face)', stroke: st, 'stroke-width': 2 }), s('path', { d: `M${a.x} ${a.y}L${z.x} ${z.y}`, stroke: st }),
      up ? Vt(c.x + 5, c.y, it.label, 'middle', 14, 700, 'label') : T(c.x, c.y + 5, it.label, 'middle', 14, 700, 'label'),
      P.map((p, i) => { const f = i < nL ? 'L' + i : 'R' + (i - nL); return p.d === 'l' ? T(p.x + 10, p.y + 4, p.n, 'start', 12, null, f) : p.d === 'r' ? T(p.x - 10, p.y + 4, p.n, 'end', 12, null, f) : p.d === 't' ? Vt(p.x + 4, p.y + 10, p.n, 'end', 12, null, f) : Vt(p.x + 4, p.y - 10, p.n, 'start', 12, null, f); })));
  } else if (S) {
    const r = rotOf(it), cx = it.x + g.w / 2, cy = it.y + g.h / 2, v = r % 180 ? g.w : g.h, hw = (r % 180 ? g.h : g.w) / 2;
    const lab = !it.label ? null : ['v12', 'v5', 'v33'].includes(it.type) ? T(cx, it.y - 4, it.label, 'middle', 14, 600, 'label') : P.some(p => p.d === 'r') && !P.some(p => p.d === 'b') ? T(cx, cy + v / 2 + 17, it.label, 'middle', 14, 600, 'label') : T(cx + hw + 8, cy + 5, it.label, 'start', 14, 600, 'label');
    out.push(s('g', k, s('rect', { ...area, fill: 'transparent' }), s('g', { transform: `rotate(${r} ${cx} ${cy}) translate(${it.x} ${it.y})` + (it.flip ? ` translate(${g.w} 0) scale(-1 1)` : ''), fill: 'none', stroke: st, 'stroke-width': 2 }, shape(it.type, st)), lab,
      ['relay', 'mosfet', 'battery', 'diode'].includes(it.type) && P.map(p => T(p.x + (D[p.d][0] ? D[p.d][0] * 8 : 5), p.y + (D[p.d][1] < 0 ? -6 : D[p.d][1] > 0 ? 14 : -5), p.n, p.d === 'l' ? 'end' : 'start', 11))));
  } else out.push(s('g', k, s('rect', { ...frame, fill: 'var(--face)', stroke: st }), T(it.x, it.y - 4, it.label || it.type)));
  if (!ro()) out.push(P.map(p => [s('circle', { 'data-pin': it.id, 'data-n': p.n, cx: p.x, cy: p.y, r: 9, fill: 'transparent' }),
    s('circle', { cx: p.x, cy: p.y, r: 3.5, fill: pend?.i === it.id && pend.p === p.n ? HOT : 'var(--sheet)', stroke: st, 'stroke-width': 1.5, 'pointer-events': 'none' })]));
  if (on && isBox(it.type)) out.push(hand(it, g));
  return out;
}
function wireSvg(w, n, labs, lit) {
  const a = end(w.a), b = end(w.b); if (!a || !b) return null;
  const P = route(a, b, n, obs, segs), d = 'M' + P.map(p => p.join(' ')).join('L'), c = wc(w.color, LINE), line = (stroke, width, x) => s('path', { d, fill: 'none', stroke, 'stroke-width': width, 'stroke-linejoin': 'round', ...x }); paths.set(w.id, P); segs.push(...segments(P));
  const caption = [w.label, fmtGauge(w.gauge)].filter(Boolean).join(' · ');
  if (caption) {
    let m = [0, 0, 0]; for (let i = 1; i < P.length; i++) { const l = Math.abs(P[i][0] - P[i - 1][0]) * 1.5 + Math.abs(P[i][1] - P[i - 1][1]); if (l > m[2]) m = [(P[i][0] + P[i - 1][0]) / 2, (P[i][1] + P[i - 1][1]) / 2, l]; }
    const lw = caption.length * 6.6 + 8; labs.push(s('g', { 'data-w': w.id }, s('rect', { x: m[0] - lw / 2, y: m[1] - 9, width: lw, height: 18, rx: 3, fill: 'var(--sheet)' }), T(m[0], m[1] + 4, caption, 'middle', 12, null, 'label')));
  }
  return s('g', { 'data-w': w.id, cursor: 'pointer' }, line('transparent', 14), lit?.has(w.id) && line(HOT, 7, { opacity: sel.has(w.id) ? .4 : .16 }), c === '#ffffff' && line(LINE, 4.5), line(c, 2.5));
}
function inner() {
  obs = obstacles(); paths = new Map(); segs = [];
  const labs = [], z = B.items.filter(i => i.type === 'zone'), r = B.items.filter(i => i.type !== 'zone'), one = sel.size === 1 && B.wires.find(w => sel.has(w.id));
  const lit = one ? net(one).ids : sel, wires = B.wires.map((w, n) => wireSvg(w, n, labs, lit)), use = new Map();
  for (const w of B.wires) for (const e of [w.a, w.b]) if (!isNode(e.i)) { const k = endKey(e); use.set(k, [...(use.get(k) || []), [e, w]]); }
  const dots = [...use.values()].filter(u => u.length > 1).map(([[e, w]]) => { const p = end(e); return p && s('circle', { cx: p.x, cy: p.y, r: 5.5, fill: wc(w.color, LINE), stroke: 'var(--sheet)', 'pointer-events': 'none' }); });
  return [z.map(itemSvg), wires, labs, r.map(itemSvg), dots]; // dots: more than one wire on the same pin
}
let raf = 0; const paint = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; render(true); }); };
function draft() { // the shape the wire being dragged will take when released
  const to = act.hit || { x: mouse[0], y: mouse[1], d: null }, P = route(act.o, to, B.wires.length, obs, segs), c = wc(inkFor(act.o, act.hit), LINE);
  return s('g', { 'pointer-events': 'none' }, s('path', { d: 'M' + P.map(p => p.join(' ')).join('L'), fill: 'none', stroke: c === '#ffffff' ? LINE : c, 'stroke-width': 2.5, 'stroke-dasharray': act.hit ? null : '6 5' }),
    act.hit && s('circle', { cx: to.x, cy: to.y, r: act.hit.w ? 6 : 8, fill: act.hit.w ? c : 'none', stroke: HOT, 'stroke-width': 2 }));
}
function render(fast) {
  if (!visible()) return; const tr = `translate(${V.x} ${V.y}) scale(${V.k})`;
  sv.replaceChildren(s('defs', {}, s('pattern', { id: 'gr', width: 20, height: 20, patternUnits: 'userSpaceOnUse', patternTransform: tr }, s('circle', { cx: 1, cy: 1, r: 1, fill: 'var(--dot)' }))),
    s('rect', { width: '100%', height: '100%', fill: 'url(#gr)' }),
    s('g', { 'font-family': 'Barlow,sans-serif', transform: tr }, B && inner(),
      act?.t === 'wire' && mouse && draft(),
      act?.t === 'box' && s('rect', { x: Math.min(act.p[0], act.q[0]), y: Math.min(act.p[1], act.q[1]), width: Math.abs(act.p[0] - act.q[0]), height: Math.abs(act.p[1] - act.q[1]), fill: HOT, 'fill-opacity': .08, stroke: HOT, 'stroke-dasharray': '5 4', 'pointer-events': 'none' }),
      act?.t === 'pen' && s('polyline', { points: act.pts.map(q => q.join(' ')).join(' '), fill: 'none', stroke: wc(ink, LINE), 'stroke-width': 2.5 })));
  $('hint').textContent = !B ? (buffer ? t('Loading…') : ro() ? t('No drawings yet.') : t('No drawings yet. Start with "+ Drawing".')) : ro() ? '' : pend ? t('Now click the other pin or wire to connect.') : phone.matches ? (!B.items.length ? t('Pick a part from the strip above.') : sel.size ? '' : t('To wire, tap one pin, then the other.')) : !B.items.length ? t('Drag a part from the left. To wire, drag from one pin to another or onto another wire.') : sel.size ? '' : t('Right-click: menu · Shift+drag: select area · ?: shortcuts');
  $('undo').disabled = !B?.hist.length; $('redo').disabled = !B?.fut.length; swatches(); if (!fast) inspect();
}

/* ---- properties box ---- */
function inspect(force) {
  const I = $('insp'), key = [...sel].join(); if (!B || !sel.size || ro()) { I.hidden = true; return; }
  if (!I.contains(document.activeElement)) { // do not cover the selected part: move to the left if needed
    const W = sv.clientWidth, a = B.items.filter(i => sel.has(i.id)).map(i => [i.x * V.k + V.x, (i.x + geo(i).w) * V.k + V.x]);
    I.classList.toggle('sol', a.some(x => x[1] > W - 250) && !a.some(x => x[0] < 250));
  }
  if (!force && I.contains(document.activeElement) && I.dataset.k === key) return;
  const id = [...sel][0], w = B.wires.find(x => x.id === id), it = B.items.find(x => x.id === id), one = sel.size === 1;
  const b = (c, l, cl = 'line') => h('button', { class: cl, onclick: () => cmd(c) }, l), rm = b('rm', t('Delete'), 'kir');
  const who = k => { const n = B.by.get(k); return n && h('small', { class: 'none' }, t('Added by: {name}', { name: n })); };
  const colorField = o => { const c = h('select', { id: 'i-color', onchange: edit, onfocus: () => tag = uid() }, !o.a && h('option', { value: '' }, t('Default')), Object.entries(WC).map(([k, x]) => h('option', { value: k }, x[1]))); c.value = Object.hasOwn(WC, o.color) ? o.color : o.a ? 'black' : ''; return h('label', {}, t('Line color'), c); };
  const f = (l, n, v, el = 'input', p = {}) => h('label', {}, l, h(el, { id: 'i-' + n, value: v ?? '', oninput: edit, onfocus: () => tag = uid(), ...p }));
  I.hidden = !w && !it; I.dataset.k = key;
  if (!one) I.replaceChildren(h('b', {}, tn('{n} item selected', '{n} items selected', sel.size)), h('div', {}, b('al', t('Align left')), b('at', t('Align top')), b('dh', t('Distribute horizontally')), b('dv', t('Distribute vertically'))), h('div', {}, b('dup', t('Duplicate##drawing items')), b('rot', t('Rotate')), b('flip', t('Mirror')), rm));
  else if (w) {
    const ends = net(w).ends;
    I.replaceChildren(h('b', {}, t('Wire')), colorField(w), f(t('Label (signal, line name…)'), 'label', w.label, 'input', { maxlength: 300 }), h('div', { class: 'iki' }, f(t('Cross-section (mm²)'), 'gauge', w.gauge, 'input', { maxlength: 20, list: 'kesitler', inputmode: 'decimal' }), f(t('Length (cm)'), 'len', w.len, 'input', { maxlength: 20, inputmode: 'decimal' })),
      h('small', { class: 'none' }, t('Connected ends: {list}', { list: ends.join(', ') })), who('w:' + id), h('div', {}, rm));
  } else if (it) I.replaceChildren(...[h('b', {}, sym(it.type)?.n || { box: t('Box'), conn: t('Connector'), zone: t('Zone'), note: t('Text'), pen: t('Line##drawn stroke'), node: t('Junction') }[it.type] || it.type),
    it.type !== 'node' && colorField(it), !['pen', 'node'].includes(it.type) && f(t('Text'), 'label', it.label, 'textarea', { rows: it.type === 'note' ? 3 : 1, maxlength: 2000 }),
    ...(isBox(it.type) ? [f(t('Left pins (comma-separated)'), 'pinsL', (it.pinsL || []).join(', ')), f(t('Right pins (comma-separated)'), 'pinsR', (it.pinsR || []).join(', '))] : []),
    !['pen', 'node'].includes(it.type) && f(t('Note'), 'note', it.note, 'textarea', { rows: 1, maxlength: 8000 }), who('i:' + id), isBox(it.type) && h('div', {}, h('button', { class: 'line', onclick: () => addPin(id, 'pinsL') }, t('+ Left pin')), h('button', { class: 'line', onclick: () => addPin(id, 'pinsR') }, t('+ Right pin'))),
    h('div', {}, b('dup', t('Duplicate##drawing items')), turns(it.type) && b('rot', t('Rotate')), turns(it.type) && b('flip', t('Mirror')), isBox(it.type) && h('button', { class: 'line', onclick: () => keep(it) }, t('Add to library')), rm)].filter(Boolean));
}
function edit(e) {
  const f = e.currentTarget.id.slice(2), id = [...sel][0], o = B?.wires.find(x => x.id === id) || B?.items.find(x => x.id === id); if (!o) return;
  if (f === 'pinsL' || f === 'pinsR') {
    const old = o[f] || [], nw = e.currentTarget.value.split(',').map(x => x.trim().slice(0, 60)).filter(Boolean).slice(0, 40);
    if (old.length === nw.length) old.forEach((n, i) => { if (n !== nw[i]) for (const w of B.wires) for (const q of [w.a, w.b]) if (q.i === o.id && q.p === n) q.p = nw[i]; });
    o[f] = nw;
  } else if (['color', 'gauge', 'len'].includes(f) && !e.currentTarget.value.trim()) delete o[f]; else o[f] = f === 'gauge' || f === 'len' ? e.currentTarget.value.trim() : e.currentTarget.value;
  commit(tag);
}
/* ---- color ---- */
const bar = h('div', { id: 'renk', class: 'ed', role: 'group', 'aria-label': t('Line color') }); $('cv').append(bar);
const picked = () => B ? [...B.wires, ...B.items].filter(o => sel.has(o.id) && o.type !== 'node') : [];
function setInk(c) { // paints the selected line if there is one; otherwise becomes the color of the next wire
  const a = act ? [] : picked(); if (!a.length) { ink = c; LS.s('renk', c); return act ? paint() : render(); }
  for (const o of a) if (c === 'auto') { if (o.a) o.color = autoColor(o.a.p, o.b.p); else delete o.color; } else o.color = c;
  commit(); inspect(true);
}
function letter(k) {
  if (k === AUTO) { setInk('auto'); return true; } const a = Object.keys(WC).filter(c => WC[c][2] === k); if (!a.length) return false;
  const now = act ? ink : picked()[0]?.color ?? (picked().length ? '' : ink); setInk(a[(a.indexOf(now) + 1) % a.length]); return true;
}
for (const [k, l, name, css] of [['auto', AUTO.toUpperCase(), t('Automatic: by pin')], ...Object.entries(WC).map(([k, w]) => [k, w[2].toUpperCase(), w[1], w[0]])]) {
  const b = h('button', { 'data-c': k, title: t('{name} ({key} key)', { name, key: l }), 'aria-label': name, onclick: () => { setInk(k); b.blur(); } }, l); if (css) b.style.background = css; bar.append(b);
}
function swatches() { const a = act ? [] : picked(), c = a.length ? a[0].color || (a[0].a ? 'black' : '') : ink; for (const b of bar.children) b.setAttribute('aria-pressed', b.dataset.c === c); }

/* ---- click a text to edit it ---- */
let editor = null;
function writeOn(id, f, rect) {
  const o = B.items.find(i => i.id === id) || B.wires.find(w => w.id === id); if (!o || o.type === 'node' || o.type === 'pen') return;
  const board = B, pin = /^[LR]\d+$/.test(f), list = pin && (f[0] === 'L' ? 'pinsL' : 'pinsR'), n = +f.slice(1), old = pin ? o[list]?.[n] ?? '' : o.label || '', multi = o.type === 'note';
  const box = $('cv').getBoundingClientRect(), w = Math.max(120, Math.min(320, (rect?.width || 60) + 50)), el = h(multi ? 'textarea' : 'input', { id: 'yaz', value: old, maxlength: pin ? 60 : o.a ? 300 : 2000, rows: multi ? 4 : null, 'aria-label': t('Edit text') });
  const x = rect ? rect.left + rect.width / 2 - w / 2 : box.left + box.width / 2 - w / 2, y = rect ? rect.top + rect.height / 2 - 20 : box.top + 60;
  el.style.width = w + 'px'; el.style.left = Math.max(4, Math.min(box.width - w - 4, x - box.left)) + 'px'; el.style.top = Math.max(4, y - box.top) + 'px';
  const done = keep => {
    if (editor !== el) return; editor = null; const v = multi ? el.value.trimEnd() : el.value.trim(); el.remove(); if (!keep || v === old || B !== board) return;
    const q = B.items.find(i => i.id === id) || B.wires.find(i => i.id === id); if (!q) return;
    if (!pin) q.label = v;
    else {
      if (!v || q[list]?.[n] !== old) return; if ([...(q.pinsL || []), ...(q.pinsR || [])].includes(v)) return toast(t('This box already has a pin with that name.'));
      for (const k of B.wires) for (const e of [k.a, k.b]) if (e.i === id && e.p === old) e.p = v; q[list][n] = v;
    }
    commit(); inspect(true);
  };
  el.onblur = () => done(true); el.onkeydown = e => { e.stopPropagation(); if (e.key === 'Escape') done(false); else if (e.key === 'Enter' && (!multi || e.ctrlKey)) done(true); };
  editor?.blur(); editor = el; $('cv').append(el); el.focus(); el.select();
}

function commit(g) { if (!B) return; B.commit(g); render(!!g); }
function step(back) { if (!B || act) return; tag = ''; const skipped = B.step(back); sel.clear(); pend = null; render(); if (skipped) toast(t('Someone else has since changed some items; those were left alone.')); }
$('undo').onclick = () => step(true); $('redo').onclick = () => step(false);
function cmd(c) {
  if (!B || !sel.size) return;
  if (c === 'rm') { B.items = B.items.filter(i => !sel.has(i.id)); const ids = new Set(B.items.map(i => i.id)); B.wires = B.wires.filter(w => !sel.has(w.id) && ids.has(w.a.i) && ids.has(w.b.i)); tidy(); sel.clear(); }
  if (c === 'rot' || c === 'flip') for (const i of B.items) if (sel.has(i.id) && turns(i.type)) {
    if (c === 'flip') { i.rot = (360 - rotOf(i)) % 360; if (i.flip) delete i.flip; else i.flip = true; continue; } // swaps left and right on screen
    i.rot = (rotOf(i) + 90) % 360; const b = bbox(i), f = i.rot % 180 ? Math.ceil : Math.floor; // keep pins on the grid; rounds both ways so it does not drift while turning
    i.x += f(b.x / 10) * 10 - b.x; i.y += f(b.y / 10) * 10 - b.y;
  }
  if (['al', 'at', 'dh', 'dv'].includes(c)) { // align and distribute evenly; pins stay on the grid
    const a = B.items.filter(i => sel.has(i.id) && i.type !== 'node').map(i => [i, bbox(i)]), k = c === 'al' || c === 'dh' ? 'x' : 'y'; if (a.length < 2) return;
    a.sort((p, q) => p[1][k] - q[1][k]); const first = a[0][1][k], step = (a.at(-1)[1][k] - first) / (a.length - 1);
    a.forEach(([i, b], n) => { i[k] += (c[0] === 'a' ? first : R10(first + step * n)) - b[k]; });
  }
  if (c === 'dup') {
    const m = {}, n = B.items.filter(i => sel.has(i.id)).map(i => { m[i.id] = uid(); return { ...structuredClone(i), id: m[i.id], x: i.x + 30, y: i.y + 30 }; });
    const w = B.wires.filter(x => m[x.a.i] && m[x.b.i]).map(x => ({ ...structuredClone(x), id: uid(), a: { i: m[x.a.i], p: x.a.p }, b: { i: m[x.b.i], p: x.b.p } }));
    B.items.push(...n); B.wires.push(...w); sel = new Set(n.map(i => i.id));
  }
  commit(); inspect(true);
}

/* ---- box pins ---- */
const textRect = (id, f) => sv.querySelector(`[data-i="${CSS.escape(id)}"] [data-t="${f}"]`)?.getBoundingClientRect();
const pinSlot = f => [f[0] === 'L' ? 'pinsL' : 'pinsR', +f.slice(1)];
function addPin(id, side) { // appends, and opens the editor so the name can be typed right away
  const it = B?.items.find(i => i.id === id); if (!it || !isBox(it.type)) return; const all = [...(it.pinsL || []), ...(it.pinsR || [])], a = it[side] ||= [];
  if (a.length >= 40) return toast(t('A side can hold at most 40 pins.'));
  let n = all.length + 1; while (all.includes(String(n))) n++;
  a.push(String(n)); sel = new Set([id]); commit(); inspect(true);
  const f = (side === 'pinsL' ? 'L' : 'R') + (a.length - 1), r = textRect(id, f); if (r) writeOn(id, f, r);
}
function delPin(id, f) { // wires on the pin go too
  const it = B?.items.find(i => i.id === id), [side, n] = pinSlot(f), name = it?.[side]?.[n]; if (name == null) return;
  it[side].splice(n, 1); if (![...(it.pinsL || []), ...(it.pinsR || [])].includes(name)) { B.wires = B.wires.filter(w => ![w.a, w.b].some(e => e.i === id && e.p === name)); tidy(); }
  commit(); inspect(true);
}
function swapPin(id, f) { // moves to the opposite side; its wires stay connected
  const it = B?.items.find(i => i.id === id), [side, n] = pinSlot(f), to = side === 'pinsL' ? 'pinsR' : 'pinsL'; if (it?.[side]?.[n] == null) return;
  if ((it[to] ||= []).length >= 40) return toast(t('A side can hold at most 40 pins.'));
  it[to].push(it[side].splice(n, 1)[0]); commit(); inspect(true);
}

/* ---- right-click menu ---- */
const menu = h('div', { id: 'cmenu', role: 'menu', hidden: true }); $('cv').append(menu);
const closeMenu = () => { if (!menu.hidden) { menu.hidden = true; menu.replaceChildren(); } };
function openMenu(e, rows) { // row: [text, action, shortcut, class]; '-' is a separator
  rows = rows.filter(Boolean).filter((r, i, a) => r !== '-' || i && a[i - 1] !== '-' && i < a.length - 1);
  menu.replaceChildren(...rows.map(r => r === '-' ? h('hr') : h('button', { role: 'menuitem', class: r[3], onclick: () => { closeMenu(); r[1](); } }, h('span', {}, r[0]), r[2] && h('kbd', {}, r[2]))));
  menu.hidden = false; const c = $('cv').getBoundingClientRect();
  menu.style.left = Math.max(4, Math.min(e.clientX - c.left, c.width - menu.offsetWidth - 4)) + 'px'; menu.style.top = Math.max(4, Math.min(e.clientY - c.top, c.height - menu.offsetHeight - 4)) + 'px';
  menu.querySelector('button')?.focus();
}
menu.onkeydown = e => {
  e.stopPropagation(); if (e.key === 'Escape') return closeMenu(); const d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (!d) return;
  e.preventDefault(); const a = [...menu.querySelectorAll('button')]; a[(a.indexOf(document.activeElement) + d + a.length) % a.length]?.focus();
};
menu.oncontextmenu = e => e.preventDefault();
document.addEventListener('pointerdown', e => { if (!menu.contains(e.target)) closeMenu(); }, true);
addEventListener('blur', closeMenu); addEventListener('resize', closeMenu);
sv.addEventListener('contextmenu', e => {
  if (!B || ro()) return; e.preventDefault(); editor?.blur(); act = null; pend = null;
  const el = e.target, p = XY(e), pn = el.closest('[data-pin]'), id = pn?.dataset.pin || el.closest('[data-i]')?.dataset.i || el.closest('[data-w]')?.dataset.w, tf = el.closest('[data-t]')?.dataset.t;
  if (!id) sel.clear(); else if (!sel.has(id)) sel = new Set([id]); render();
  const here = { left: e.clientX - 30, top: e.clientY - 10, width: 60, height: 20 }, write = () => writeOn(id, 'label', textRect(id, 'label') || here);
  const R = [t('Rotate'), () => cmd('rot'), 'R'], F = [t('Flip horizontally'), () => cmd('flip'), 'F'], C = [t('Duplicate##drawing items'), () => cmd('dup'), 'Ctrl+D'], X = [t('Delete'), () => cmd('rm'), 'Del', 'kir'];
  if (!id) return openMenu(e, [clip() && [t('Paste here'), () => paste(p), 'Ctrl+V'], [t('Add empty box here'), () => put(t('Empty box'), ...p)], [t('Add text here'), () => put(t('Text'), ...p)], '-', [t('Select all'), () => { sel = new Set([...B.items, ...B.wires].map(x => x.id)); render(); }, 'Ctrl+A'], [t('Find in drawing'), findBox, 'Ctrl+F'], [t('Wire list'), lists], [t('Fit drawing'), fit]]);
  if (sel.size > 1) return openMenu(e, [B.items.some(i => sel.has(i.id) && turns(i.type)) && R, B.items.some(i => sel.has(i.id) && turns(i.type)) && F, C, '-', X]);
  if (B.wires.some(w => w.id === id)) return openMenu(e, [[t('Edit label'), write], '-', X]);
  const it = B.items.find(i => i.id === id); if (!it) return; const box = isBox(it.type);
  let f = box && /^[LR]\d+$/.test(tf || '') ? tf : null; if (box && pn) { const l = (it.pinsL || []).indexOf(pn.dataset.n), r = (it.pinsR || []).indexOf(pn.dataset.n); f = l >= 0 ? 'L' + l : r >= 0 ? 'R' + r : null; }
  openMenu(e, [f && [t('Rename pin'), () => writeOn(id, f, textRect(id, f) || here)], f && [t('Move pin to the opposite side'), () => swapPin(id, f)], f && [t('Delete pin'), () => delPin(id, f), '', 'kir'], '-',
    box && [t('Add pin on the left'), () => addPin(id, 'pinsL')], box && [t('Add pin on the right'), () => addPin(id, 'pinsR')], '-',
    turns(it.type) && R, turns(it.type) && F, !['pen', 'node'].includes(it.type) && [t('Edit text'), write], C, box && [t('Add to library'), () => keep(it)], '-', X]);
});

/* ---- drawing list and sync ---- */
export function options() { // grouped by subproject
  const o = b => h('option', { value: b.id }, b.name), subs = subOpts(), of = b => subs[b.sub] ? b.sub : '', groups = Object.keys(subs).map(k => [k, boards.filter(b => of(b) === k)]).filter(([, a]) => a.length);
  $('bsel').replaceChildren(...(!boards.length ? [h('option', {}, t('No drawings'))] : groups.length === 1 && !groups[0][0] ? boards.map(o) : groups.map(([k, a]) => h('optgroup', { label: subs[k] }, a.map(o))))); if (B) $('bsel').value = B.id;
}
export const list = () => boards;
let wantB = null; // arrived from search: open once drawings have loaded; if an item was given, select and center it
export function openBoard(id, el) { wantB = [id, el]; if (buffer) return; wantB = null; const b = boards.find(x => x.id === id); if (!b) return; show(b); if (el) focusOn([el]); }
function focusOn(ids) {
  const a = B.items.filter(i => ids.includes(i.id)); if (!a.length) return; sel = new Set(a.map(i => i.id)); const r = sv.getBoundingClientRect(); if (!r.width) return render();
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (const i of a) { const g = bbox(i); x0 = Math.min(x0, g.x); y0 = Math.min(y0, g.y); x1 = Math.max(x1, g.x + g.w); y1 = Math.max(y1, g.y + g.h); }
  const k = Math.max(V.k, Math.min(1, r.width / (x1 - x0 + 300), r.height / (y1 - y0 + 300))); V = { k, x: r.width / 2 - (x0 + x1) / 2 * k, y: r.height / 2 - (y0 + y1) / 2 * k }; fitted = true; render();
}
function show(b) { if (b === B) return; editor?.blur(); closeMenu(); B = b; sel.clear(); pend = null; act = null; ptr.clear(); fitted = false; if (b) LS.s('b-' + pid, b.id); options(); render(); if (visible()) fit(); }
function apply(e) {
  let b = boards.find(x => x.id === (e.board?.id ?? e.bid ?? e.id));
  if (e.t === 'board_del') { if (b) remove(b); return; }
  if (e.t === 'board') {
    if (!b) { b = new store.Board(pid, e.board); boards.push(b); boards.sort((x, y) => x.at - y.at); }
    else store.rename(b, e.board);
    options(); if (!B) show(b);
  } else if (b) { store.receive(b, e); refreshed(b); if (e.src === 'claude' && b === B && visible()) fit(); } else sync();
}
function remove(b, mine) { // drawing was deleted
  store.forget(b); boards = boards.filter(x => x !== b); if (b !== B) return options();
  if (!mine) toast(t('Drawing "{name}" was deleted.', { name: b.name })); B = null; show(boards.find(x => x.id === LS.g('b-' + pid)) || boards[0] || null); if (!B) { options(); render(); }
}
function refreshed(b) {
  if (b !== B) return; const ids = new Set([...b.items, ...b.wires].map(x => x.id)); for (const i of sel) if (!ids.has(i)) sel.delete(i);
  if (pend && !ids.has(pend.i)) pend = null; options(); render();
}
export function event(e) { if (e.pid !== pid) return; if (buffer) buffer.push(e); else apply(e); }
export function sync() {
  const p = pid, n = ++load; buffer ??= [];
  return store.run(async () => { // does not read until the save in progress finishes
    if (n !== load) return;
    try {
      const list = await api('GET', `/api/projeler/${encodeURIComponent(p)}/cizimler`); if (n !== load) return;
      for (const d of list) { let b = boards.find(x => x.id === d.id); if (!b) boards.push(b = new store.Board(p, d)); store.merge(b, d); refreshed(b); }
      for (const b of [...boards]) if (b.version && !list.some(d => d.id === b.id)) remove(b); // deleted while we were away
      boards.sort((a, b) => a.at - b.at);
    } catch (e) { if (n !== load) return; if (e.status !== 401) toast(e.message); }
    const b = buffer; buffer = null; b.forEach(apply); options();
    if (!B && boards.length) show(boards.find(x => x.id === LS.g('b-' + p)) || boards[0]); else render();
    if (wantB) openBoard(...wantB);
  });
}
export function open(p) { if (p === pid) return; wantB = null; store.flush(); loadLib(); pid = p; boards = []; buffer = []; show(null); options(); render(); sync(); }
export function close() { store.flush(); pid = ''; load++; boards = []; buffer = null; show(null); }
export const flush = () => store.flush();
export const current = () => B?.version ? B.id : null; // the open drawing the server knows about
export function shown() { render(); if (!fitted) fit(); }
store.on({ changed: refreshed, conflict: () => { if (!act) toast(t('Someone else changed the same item; their version was kept.')); }, error: toast });
document.addEventListener('visibilitychange', () => document.hidden && store.flush());
addEventListener('beforeunload', e => { if (store.unsaved()) { store.flush(); e.preventDefault(); } });

$('bsel').onchange = e => { const b = boards.find(x => x.id === e.target.value); if (b) show(b); };
function newBoard(name, sub = subNow() || '') { const b = new store.Board(pid, { id: uid(), name, sub, at: Date.now() }); boards.push(b); show(b); store.mark(b); }
function askName(title, v, sub, ok, del) {
  const a = subOpts(), q = h('select', {}, Object.entries(a).map(([k, l]) => h('option', { value: k }, l))); q.value = a[sub] ? sub : '';
  const i = h('input', { value: v, maxlength: 120 });
  openDlg(h('form', { onsubmit: e => { e.preventDefault(); const n = i.value.trim(); if (n) { closeDlg(); ok(n, q.value); } } }, h('h3', {}, title), h('label', {}, t('Name##of a drawing'), i), Object.keys(a).length > 1 && h('label', {}, t('Subproject'), q),
    h('div', { class: 'end' }, del && h('button', { type: 'button', class: 'kir sola', onclick: e => { const b = e.currentTarget; if (b.dataset.sure) { closeDlg(); del(); } else { b.dataset.sure = 1; b.textContent = t('The drawing cannot be recovered. Press again to delete'); } } }, t('Delete drawing')),
      h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Cancel')), h('button', { class: 'hot' }, t('OK')))));
}
async function delBoard(b) {
  try { await store.flush(); if (b.version) await api('DELETE', `/api/projeler/${encodeURIComponent(b.pid)}/cizimler/${encodeURIComponent(b.id)}?version=${b.version}`); if (boards.includes(b)) remove(b, true); toast(t('Drawing deleted.')); }
  catch (e) { toast(e.message); }
}
$('bnew').onclick = () => pid && !buffer && askName(t('New drawing'), '', subNow() || '', newBoard);
// Versions: saved states of the drawing. Restoring happens on the server; the result reaches everyone item by item.
$('bsur').onclick = async () => {
  const b = B; if (!b) return; const base = `/api/projeler/${encodeURIComponent(pid)}/cizimler/${encodeURIComponent(b.id)}/surumler`;
  let list; try { await flush(); list = await api('GET', base); } catch (e) { return toast(e.status === 404 ? t('Add something to the drawing first.') : e.message); }
  const note = h('input', { maxlength: 200, placeholder: t('Note (optional)'), 'aria-label': t('Version note') }), box = h('div', { class: 'surumler' });
  const back = async v => { try { await flush(); await api('POST', `${base}/${encodeURIComponent(v.id)}/geri`); closeDlg(); toast(t('Drawing restored to that version. Its previous state is kept in the versions too.')); } catch (e) { toast(e.message); } };
  const draw = () => box.replaceChildren(...(list.length ? list.map(v => h('div', {}, h('div', {}, h('b', {}, new Date(v.at).toLocaleString(loc, { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })), h('small', {}, [v.by, tn('{n} item', '{n} items', v.count), v.note].filter(Boolean).join(' · '))),
    h('button', { type: 'button', class: 'line', onclick: e => { const k = e.currentTarget; if (k.dataset.ok) back(v); else { k.dataset.ok = 1; k.textContent = t('Are you sure?'); } } }, t('Restore')))) : [h('p', { class: 'none' }, t('No saved versions yet.'))]));
  openDlg(h('h3', {}, t('Versions: {name}', { name: b.name })), h('form', { class: 'surumkaydet', onsubmit: async e => { e.preventDefault(); try { await flush(); list = await api('POST', base, { note: note.value.trim() }); note.value = ''; draw(); toast(t('Current state saved as a version.')); } catch (x) { toast(x.message); } } }, note, h('button', { class: 'hot' }, t('Save current state'))),
    box, h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Close')))); draw();
};
$('bren').onclick = () => { const b = B; if (b) askName(t('Drawing'), b.name, b.sub, (n, k) => { b.name = n; b.sub = k; options(); store.mark(b); }, () => delBoard(b)); };

/* ---- view ---- */
const zoom = (f, cx, cy) => { const r = sv.getBoundingClientRect(); cx ??= r.width / 2; cy ??= r.height / 2; const k = Math.min(3, Math.max(.15, V.k * f)); f = k / V.k; V = { k, x: cx - (cx - V.x) * f, y: cy - (cy - V.y) * f }; paint(); };
$('zi').onclick = () => zoom(1.25); $('zo').onclick = () => zoom(.8); $('fit').onclick = () => fit();
function bounds() { let a = 1e9, b = 1e9, c = -1e9, d = -1e9; for (const i of B.items) { const g = bbox(i); a = Math.min(a, g.x); b = Math.min(b, g.y); c = Math.max(c, g.x + g.w); d = Math.max(d, g.y + g.h); } return [a - 40, b - 40, c + 40, d + 40]; }
function fit() {
  const r = sv.getBoundingClientRect(); if (!r.width || !B) return; fitted = true; if (!B.items.length) { V = { x: 40, y: 40, k: 1 }; return render(); }
  const [a, b, c, d] = bounds(), k = Math.min(1.3, r.width / (c - a), r.height / (d - b)); V = { k, x: (r.width - (a + c) * k) / 2, y: (r.height - (b + d) * k) / 2 }; render();
}
const XY = e => { const r = sv.getBoundingClientRect(); return [(e.clientX - r.left - V.x) / V.k, (e.clientY - r.top - V.y) / V.k]; };
sv.addEventListener('wheel', e => { e.preventDefault(); closeMenu(); const r = sv.getBoundingClientRect(); if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) >= 50 && !e.deltaX) zoom(Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0015)), e.clientX - r.left, e.clientY - r.top); else { V.x -= e.deltaX; V.y -= e.deltaY; paint(); } }, { passive: false });
let boxw = 0; new ResizeObserver(() => { const w = sv.clientWidth; if (B && w && w !== boxw && !act) fit(); boxw = w; }).observe($('cv'));
phone.addEventListener('change', () => { sel.clear(); setEdit(false); });

/* ---- mouse and touch ---- */
const autoColor = (a, b) => { const v = a + ' ' + b; return /CANH/i.test(v) ? 'yellow' : /CANL/i.test(v) ? 'green' : /GND|(^|\s)-|B-|31/.test(v) ? 'brown' : /12V|B\+|(^|\s)\+|(^| )30|87/.test(v) ? 'red' : /5V|3V3|VCC/.test(v) ? 'orange' : 'black'; };
const textOf = (t, id) => { const x = t.closest('[data-t]'); return x && { id, f: x.dataset.t, r: x.getBoundingClientRect() }; };
sv.onpointerdown = e => {
  if (!B || e.button > 1) return; if (document.activeElement !== document.body) document.activeElement.blur(); sv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, [e.clientX, e.clientY]);
  if (ptr.size === 2) { act = { t: 'pinch' }; commit(); return; }
  const p = XY(e), t = e.target;
  if (!ro() && e.button === 0) {
    if (mode === 'pen') { act = { t: 'pen', pts: [p] }; return; }
    const from = { sx: e.clientX, sy: e.clientY };
    if (pend) { const hit = target(p, pend); if (hit) { link(pend, hit); act = null; return commit(); } }
    const pn = !t.closest('[data-h]') && pinAt(p, Math.max(9, Math.min(12 / V.k, 18))); if (pn) { act = { t: 'wire', o: pn, ...from }; mouse = null; return; }
    const hd = t.closest('[data-h]'); if (hd) { const it = B.items.find(i => i.id === hd.dataset.h), g = geo(it); act = { t: 'size', it, p, w: g.w, h: g.h, b: bbox(it, g) }; return; }
    const w = t.closest('[data-w]'); if (w) { sel = new Set([w.dataset.w]); pend = null; const q = nearest(paths.get(w.dataset.w), ...p); act = { t: 'tap', o: { w: w.dataset.w, x: q.x, y: q.y, d: null }, ...from, text: textOf(t, w.dataset.w) }; return render(); }
    const i = t.closest('[data-i]'); if (i) {
      const id = i.dataset.i; if (e.shiftKey) { sel.has(id) ? sel.delete(id) : sel.add(id); } else if (!sel.has(id)) sel = new Set([id]);
      const mv = new Set(sel); for (const z of B.items) if (z.type === 'zone' && sel.has(z.id)) { const g = geo(z); for (const k of B.items) { const q = bbox(k); if (k !== z && q.x >= z.x && q.y >= z.y && q.x + q.w <= z.x + g.w && q.y + q.h <= z.y + g.h) mv.add(k.id); } }
      act = { t: 'move', p, o: B.items.filter(k => mv.has(k.id)).map(k => [k, k.x, k.y]), moved: false, text: !e.shiftKey && textOf(t, id) }; pend = null; return render();
    }
  }
  if (!ro() && e.button === 0 && e.shiftKey && mode === 'sel') { act = { t: 'box', p, q: p, keep: new Set(sel) }; pend = null; return; } // Shift+drag: select area
  act = { t: 'pan', x: e.clientX, y: e.clientY, vx: V.x, vy: V.y, c: true };
};
sv.onpointermove = e => {
  if (!ptr.has(e.pointerId) || !act) return;
  if (act.t === 'pinch' && ptr.size === 2) {
    const o = [...ptr.values()], d0 = Math.hypot(o[0][0] - o[1][0], o[0][1] - o[1][1]), m0 = [(o[0][0] + o[1][0]) / 2, (o[0][1] + o[1][1]) / 2]; ptr.set(e.pointerId, [e.clientX, e.clientY]);
    const n = [...ptr.values()], d1 = Math.hypot(n[0][0] - n[1][0], n[0][1] - n[1][1]), m1 = [(n[0][0] + n[1][0]) / 2, (n[0][1] + n[1][1]) / 2], r = sv.getBoundingClientRect(); V.x += m1[0] - m0[0]; V.y += m1[1] - m0[1]; return zoom(d1 / (d0 || 1), m1[0] - r.left, m1[1] - r.top);
  }
  ptr.set(e.pointerId, [e.clientX, e.clientY]); const p = XY(e);
  if (act.t === 'pan') { if (Math.hypot(e.clientX - act.x, e.clientY - act.y) > 4) act.c = false; V.x = act.vx + e.clientX - act.x; V.y = act.vy + e.clientY - act.y; paint(); }
  if (act.t === 'tap' && Math.hypot(e.clientX - act.sx, e.clientY - act.sy) > 8) { act.t = 'wire'; sel.clear(); inspect(); } // pull a new branch from the middle of the wire
  if (act.t === 'wire') { mouse = p; act.hit = target(p, act.o); paint(); }
  if (act.t === 'box') {
    act.q = p; const x0 = Math.min(act.p[0], p[0]), y0 = Math.min(act.p[1], p[1]), x1 = Math.max(act.p[0], p[0]), y1 = Math.max(act.p[1], p[1]);
    sel = new Set(act.keep); for (const i of B.items) { const g = bbox(i); if (i.type !== 'zone' ? g.x < x1 && g.x + g.w > x0 && g.y < y1 && g.y + g.h > y0 : g.x >= x0 && g.y >= y0 && g.x + g.w <= x1 && g.y + g.h <= y1) sel.add(i.id); }
    for (const w of B.wires) if (sel.has(w.a.i) && sel.has(w.b.i)) sel.add(w.id); paint();
  }
  if (act.t === 'pen') { const l = act.pts.at(-1); if (Math.hypot(p[0] - l[0], p[1] - l[1]) > 3 / V.k && act.pts.length < 1500) { act.pts.push(p); paint(); } }
  if (act.t === 'move') { const dx = R10(p[0] - act.p[0]), dy = R10(p[1] - act.p[1]); if (dx || dy) act.moved = true; if (act.moved) { for (const [k, x, y] of act.o) { k.x = x + dx; k.y = y + dy; } paint(); } }
  if (act.t === 'size') { // on a turned box the top-left corner stays put too
    const it = act.it, t = rotOf(it) % 180, dx = p[0] - act.p[0], dy = p[1] - act.p[1]; it.w = Math.max(80, R10(act.w + (t ? dy : dx))); it.h = Math.max(50, R10(act.h + (t ? dx : dy)));
    const g = geo(it); it.x = act.b.x + ((t ? g.h : g.w) - g.w) / 2; it.y = act.b.y + ((t ? g.w : g.h) - g.h) / 2; paint();
  }
};
sv.onpointerup = sv.onpointercancel = e => {
  ptr.delete(e.pointerId); const a = act; act = null; mouse = null; if (!a || a.t === 'pinch') return;
  if (a.t === 'move' && a.moved || a.t === 'size') return commit(); if (e.type === 'pointercancel') return render();
  if (a.t === 'box') return render();
  if (a.t === 'pan' && a.c) { sel.clear(); pend = null; render(); }
  if (a.t === 'pen') { if (a.pts.length > 1) { const x = Math.round(Math.min(...a.pts.map(p => p[0]))), y = Math.round(Math.min(...a.pts.map(p => p[1]))); B.items.push({ id: uid(), type: 'pen', x, y, ...(ink !== 'auto' && { color: ink }), pts: a.pts.flatMap(p => [Math.round(p[0] - x), Math.round(p[1] - y)]) }); } return commit(); }
  if ((a.t === 'tap' || a.t === 'move') && a.text) return writeOn(a.text.id, a.text.f, a.text.r);
  if (a.t === 'wire') { if (a.hit) { link(a.o, a.hit); return commit(); } pend = a.o.i && Math.hypot(e.clientX - a.sx, e.clientY - a.sy) < 6 ? a.o : null; render(); }
};
sv.ondblclick = e => { if (editor || ro()) return; const g = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-i],[data-w]'); if (g) writeOn(g.dataset.i || g.dataset.w, 'label', g.querySelector('[data-t=label]')?.getBoundingClientRect() || { left: e.clientX - 30, top: e.clientY - 10, width: 60, height: 20 }); };
const setMode = m => { mode = m; $('tsel').setAttribute('aria-pressed', m === 'sel'); $('tpen').setAttribute('aria-pressed', m === 'pen'); sv.style.cursor = m === 'pen' ? 'crosshair' : ''; };
$('tsel').onclick = () => setMode('sel'); $('tpen').onclick = () => setMode('pen'); $('tedit').onclick = () => setEdit(!touchEdit);
document.addEventListener('keydown', e => {
  if (!visible() || !B || ro() || $('dlg').open || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return; const c = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (c && k === 'a') { e.preventDefault(); sel = new Set([...B.items, ...B.wires].map(x => x.id)); pend = null; return render(); }
  if (c && (k === 'c' || k === 'x') && sel.size && !getSelection()?.toString()) { e.preventDefault(); copy(); if (k === 'x') cmd('rm'); return; }
  if (c && k === 'v') { if (clip()) { e.preventDefault(); paste(); } return; }
  if (c && k === 'f') { e.preventDefault(); return findBox(); }
  if (c && k === 'z') { e.preventDefault(); step(!e.shiftKey); } else if (c && k === 'y') { e.preventDefault(); step(false); } else if (c && k === 'd') { e.preventDefault(); cmd('dup'); }
  else if (k === 'delete' || k === 'backspace') cmd('rm'); else if (k === 'r' && !c) cmd('rot'); else if (k === 'f' && !c) cmd('flip'); else if (!c && !e.altKey && letter(k)) e.preventDefault(); else if (k === 'escape') { pend = null; act = act?.t === 'wire' ? null : act; sel.clear(); setMode('sel'); render(); }
  else if (k.startsWith('arrow') && sel.size) { e.preventDefault(); const [x, y] = { arrowleft: [-10, 0], arrowright: [10, 0], arrowup: [0, -10], arrowdown: [0, 10] }[k]; for (const i of B.items) if (sel.has(i.id)) { i.x += x; i.y += y; } commit('arrow ' + [...sel].join()); }
});

/* ---- clipboard: copy, paste (across drawings and projects too) ---- */
let hover = null; sv.addEventListener('pointermove', e => { hover = [e.clientX, e.clientY]; }); sv.addEventListener('pointerleave', () => { hover = null; });
function copy() {
  const items = B.items.filter(i => sel.has(i.id)), ids = new Set(items.map(i => i.id)), wires = B.wires.filter(w => ids.has(w.a.i) && ids.has(w.b.i)); // wires whose both ends are copied
  if (!items.length) return; LS.s('pano', JSON.stringify({ items, wires })); toast(tn('{n} item copied. Paste it into this or another drawing with Ctrl+V.', '{n} items copied. Paste them into this or another drawing with Ctrl+V.', items.length));
}
function clip() { try { const d = JSON.parse(LS.g('pano') || 'null'); return d?.items?.length ? d : null; } catch { return null; } }
function paste(at) {
  const d = clip(); if (!d || !B || ro()) return; const r = sv.getBoundingClientRect();
  at ||= hover && hover[0] > r.left && hover[0] < r.right && hover[1] > r.top && hover[1] < r.bottom ? XY({ clientX: hover[0], clientY: hover[1] }) : [(r.width / 2 - V.x) / V.k, (r.height / 2 - V.y) / V.k];
  const m = {}, x0 = Math.min(...d.items.map(i => i.x)), y0 = Math.min(...d.items.map(i => i.y)), x1 = Math.max(...d.items.map(i => i.x + geo(i).w)), y1 = Math.max(...d.items.map(i => i.y + geo(i).h));
  const dx = R10(at[0] - (x0 + x1) / 2), dy = R10(at[1] - (y0 + y1) / 2), n = d.items.map(i => { m[i.id] = uid(); return { ...structuredClone(i), id: m[i.id], x: i.x + dx, y: i.y + dy }; });
  const w = d.wires.filter(x => m[x.a.i] && m[x.b.i]).map(x => ({ ...structuredClone(x), id: uid(), a: { i: m[x.a.i], p: x.a.p }, b: { i: m[x.b.i], p: x.b.p } }));
  B.items.push(...n); B.wires.push(...w); sel = new Set(n.map(i => i.id)); pend = null; commit(); inspect(true);
}

/* ---- find in drawing ---- */
const findBar = h('div', { id: 'bul', hidden: true }), findQ = h('input', { type: 'search', maxlength: 60, placeholder: t('Find in drawing: name or pin'), 'aria-label': t('Find in drawing') }), findN = h('small', { role: 'status' }); findBar.append(findQ, findN, h('button', { class: 'x', 'aria-label': t('Close search'), onclick: () => closeFind() }, '×')); $('cv').append(findBar);
let found = [], foundAt = 0;
const itemName = it => (it.label || '').split('\n')[0].trim() || sym(it.type)?.n || { box: t('Box'), conn: t('Connector') }[it.type] || it.type;
function findBox() { if (!B) return; findBar.hidden = false; findQ.focus(); findQ.select(); }
function closeFind() { findBar.hidden = true; findQ.value = ''; findN.textContent = ''; found = []; }
function runFind(next) {
  const q = low(findQ.value.trim()); if (!B || !q) { found = []; findN.textContent = ''; return; }
  found = B.items.filter(i => !['node', 'pen'].includes(i.type) && [i.label || '', sym(i.type)?.n || '', i.note || '', ...(q.length > 1 ? pins(i).map(p => p.n) : [])].some(x => low(x).includes(q))).map(i => i.id);
  const one = found.length === 1 || next && found.length; foundAt = !found.length ? -1 : found.length === 1 ? 0 : next ? (foundAt + 1) % found.length : -1;
  findN.textContent = !found.length ? t('Not found') : one ? `${foundAt + 1} / ${found.length}` : t('{n} found, Enter: next', { n: found.length });
  if (found.length) { focusOn(one ? [found[foundAt]] : found); inspect(true); }
}
findQ.oninput = () => runFind(false); findQ.onkeydown = e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); runFind(true); } else if (e.key === 'Escape') { closeFind(); } };
$('bfind').onclick = findBox;

/* ---- wire list, pin table, check ---- */
function lists() {
  const b = B; if (!b) return; if (!b.items.length) return toast(t('The drawing is empty.'));
  const A = analyze(b, { pins, name: itemName, color: k => (Object.hasOwn(WC, k) ? WC[k][1] : WC.black[1]).replace(/ \(.*/, '') }), go = ids => { closeDlg(); if (B === b) focusOn(ids); };
  const tableOf = (head, rows) => h('div', { class: 'bomt' }, h('table', {}, h('tr', {}, head.map(x => h('th', {}, x))), rows));
  const issues = [A.free.length && h('details', {}, h('summary', {}, tn('{n} unconnected pin', '{n} unconnected pins', A.free.length)), h('div', { class: 'bosta' }, A.free.map(f => h('button', { type: 'button', class: 'line', onclick: () => go([f.i]) }, `${f.name} · ${f.pin}`)))),
    A.dup.length && h('p', {}, t('Some share the same name: {list}. Give them distinct names so the list stays clear.', { list: A.dup.map(d => `${d.name} (${d.n})`).join(', ') })),
    A.noGauge && h('p', {}, tn('{n} wire has no cross-section given.', '{n} wires have no cross-section given.', A.noGauge))].filter(Boolean);
  const sub = subOpts()[b.sub] ? b.sub : '';
  $('dlg').classList.add('genis'); $('dlg').addEventListener('close', () => $('dlg').classList.remove('genis'), { once: true });
  openDlg(...[h('h3', {}, t('Wire list: {name}', { name: b.name })), h('p', { class: 'none' }, [tn('{n} wire', '{n} wires', A.rows.length), A.total && t('{len} total', { len: fmtLength(A.total) }), tn('{n} part', '{n} parts', A.parts.reduce((n, p) => n + p.qty, 0))].filter(Boolean).join(' · ')),
    h('div', { class: 'denetim' }, h('h4', {}, t('Check##wiring review')), issues.length ? issues : h('p', { class: 'none' }, t('No issues found: no unconnected pins.'))),
    A.rows.length ? tableOf([t('No.'), t('From'), t('To'), t('Color'), t('Cross-section'), t('Length'), t('Label')], A.rows.map(r => h('tr', { class: 'git', tabindex: 0, title: t('Show in drawing'), onclick: () => go([r.ai, r.bi]), onkeydown: e => { if (e.key === 'Enter') go([r.ai, r.bi]); } }, [r.no, r.a, r.b, r.color, r.gauge, r.len, r.label].map(c => h('td', {}, String(c)))))) : h('p', { class: 'none' }, t('No wires yet.')),
    A.cut.some(c => c.cm) && h('h4', {}, t('Cutting summary')), A.cut.some(c => c.cm) && tableOf([t('Color'), t('Cross-section'), t('Qty'), t('Total length')], A.cut.map(c => h('tr', {}, [c.color, c.gauge, c.n, c.cm ? (c.missing ? t('{len} (+{n} without length)', { len: fmtLength(c.cm), n: c.missing }) : fmtLength(c.cm)) : t('no length given')].map(x => h('td', {}, String(x)))))),
    h('div', { class: 'end sar' }, h('button', { type: 'button', class: 'line', disabled: !A.parts.length, onclick: async e => { const k = e.currentTarget; k.disabled = true; try { const n = await addParts(A.parts, sub, t('From drawing: {name}', { name: b.name })); toast(n ? tn('{n} part added to the parts list as "To buy".', '{n} parts added to the parts list as "To buy".', n) : t('All the parts in the drawing are already on the list.')); } catch (x) { toast(x.message); } k.disabled = false; } }, t('Add parts to list')),
      h('button', { type: 'button', class: 'line', disabled: !A.pinout.length, onclick: () => download(t('{name} pin table.csv', { name: fileName(b.name) }), new Blob([pinCsv(A)], { type: 'text/csv' })) }, t('Pin table CSV')),
      h('button', { type: 'button', class: 'line', disabled: !A.rows.length, onclick: () => download(t('{name} wire list.csv', { name: fileName(b.name) }), new Blob([wireCsv(A)], { type: 'text/csv' })) }, t('Wire list CSV')),
      h('button', { type: 'button', class: 'hot', onclick: closeDlg }, t('Close')))].filter(Boolean));
}
$('blist').onclick = lists;

/* ---- palette ---- */
const libOf = k => lib.find(x => 'lib:' + x.id === k);
const mk = k => libOf(k) ? structuredClone(libOf(k).data) : SYM[k] ? { type: k, label: k === 'v12' ? '+12V' : k === 'tp' ? 'TP' : k === 'gnd' ? '' : SYM[k].n.replace(/ .*/, '') } : structuredClone(BOX[k]);
function icon(k) {
  const S = SYM[k]; if (S) { const m = Math.max(S.w / 34, S.h / 28); return s('svg', { viewBox: `${(S.w - 34 * m) / 2} ${(S.h - 28 * m) / 2} ${34 * m} ${28 * m}`, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6 * m }, shape(k, 'currentColor', '')); }
  const y = (libOf(k)?.data || BOX[k]).type; return s('svg', { viewBox: '0 0 34 28', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6 }, y === 'note' ? s('path', { d: 'M9 7H25M17 7V22' }) : y === 'zone' ? s('rect', { x: 3, y: 3, width: 28, height: 22, rx: 3, 'stroke-dasharray': '4 3' })
    : [s('rect', { x: 6, y: 4, width: 22, height: 20, rx: y === 'conn' ? 6 : 2 }), s('path', { d: 'M2 11H6M2 18H6M28 11H32M28 18H32' })]);
}
// Palette: grouped built-in symbols and boxes, the shared library (boxes saved by users; the same in every project) and search.
const pal = $('pal'); let lib = [];
const low = x => String(x).toLocaleLowerCase(loc), LIB = t('Library'), palq = h('input', { id: 'palq', type: 'search', placeholder: t('Search parts…'), 'aria-label': t('Search parts'), maxlength: 40, oninput: () => drawPal() }), pall = h('div', { id: 'pall' });
pal.append(palq, pall);
function drawPal() {
  lib.sort((a, b) => a.name.localeCompare(b.name, loc));
  const q = low(palq.value.trim()), hit = (...a) => !q || a.some(x => low(x).includes(q)), groups = new Map([t('Power and protection'), t('Switches and relays'), t('Loads'), t('Passive'), t('Semiconductors')].map(c => [c, []])), add = (c, node) => groups.set(c, [...(groups.get(c) || []), node]);
  for (const [k, S] of Object.entries(SYM)) if (hit(S.n, k, S.c)) add(S.c, h('button', { 'data-a': k }, icon(k), S.n));
  for (const [c, keys] of Object.entries(BOXCAT)) for (const k of keys) if (hit(k, c, BOX[k].label, ...(q.length > 1 ? [...(BOX[k].pinsL || []), ...(BOX[k].pinsR || [])] : []))) add(c, h('button', { 'data-a': k }, icon(k), k));
  for (const x of lib) if (hit(x.name, x.data.label || '', ...(q.length > 1 ? [...(x.data.pinsL || []), ...(x.data.pinsR || [])] : []))) add(LIB, h('div', { class: 'ls' }, h('button', { 'data-a': 'lib:' + x.id, title: t('{name} (added by: {by})', { name: x.name, by: x.by }) }, icon('lib:' + x.id), h('span', {}, x.name)),
    h('button', { class: 'x', 'data-rm': x.id, 'aria-label': t('Delete symbol {name} from the library', { name: x.name }), title: t('Delete from library') }, '×')));
  if (!q && !lib.length) add(LIB, h('small', { class: 'none' }, t('Empty. Select a box and press "Add to library".')));
  const full = [...groups].filter(g => g[1].length);
  pall.replaceChildren(...(full.length ? full.flatMap(([c, nodes]) => [h('h4', {}, c), ...nodes]) : [h('small', { class: 'none' }, t('Nothing found. You can add an "Empty box" and type in its pins.'))]));
}
drawPal();
async function loadLib() { try { lib = await api('GET', '/api/semboller'); drawPal(); } catch { /* without the library the palette still works */ } }
export function symEvent(e) { lib = lib.filter(x => x.id !== (e.sym?.id ?? e.id)); if (e.sym) lib.push(e.sym); drawPal(); }
function keep(it) {
  const name = h('input', { maxlength: 60, required: true, 'aria-label': t('Symbol name') }); name.value = (it.label || '').split('\n')[0].slice(0, 60);
  openDlg(h('form', { onsubmit: async e => { e.preventDefault(); const { type, label, pinsL, pinsR, w, h: hh, color } = it;
    try { symEvent({ sym: await api('PUT', '/api/semboller/' + uid(), { name: name.value.trim(), data: JSON.parse(JSON.stringify({ type, label, pinsL, pinsR, w, h: hh, color })) }) }); closeDlg(); toast(t('Added to the library. It appears at the bottom of the palette in every project.')); } catch (x) { toast(x.message); } } },
    h('h3', {}, t('Add to library')), h('p', { class: 'none' }, t('The box is saved with its pins and can be added from the palette in every project.')), name,
    h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Cancel')), h('button', { class: 'hot' }, t('Add'))))); name.select();
}
pal.addEventListener('click', async e => {
  const b = e.target.closest('[data-rm]'); if (!b) return;
  if (!b.dataset.ok) { b.dataset.ok = 1; b.textContent = t('Delete?'); setTimeout(() => { if (b.isConnected) { delete b.dataset.ok; b.textContent = '×'; } }, 4000); return; }
  try { await api('DELETE', '/api/semboller/' + encodeURIComponent(b.dataset.rm)); symEvent({ id: b.dataset.rm }); } catch (x) { toast(x.message); }
});
function put(k, x, y) { if (!B) newBoard(t('New drawing')); const it = { id: uid(), x: 0, y: 0, ...mk(k) }, g = geo(it); it.x = R10(x - g.w / 2); it.y = R10(y - g.h / 2); B.items.push(it); sel = new Set([it.id]); commit(); }
let pd = null;
pal.onpointerdown = e => { const b = e.target.closest('[data-a]'); if (!b || !pid || buffer) return; pd = { k: b.dataset.a, x: e.clientX, y: e.clientY, b }; b.setPointerCapture(e.pointerId); };
pal.onpointermove = e => { if (pd && !pd.g && Math.hypot(e.clientX - pd.x, e.clientY - pd.y) > 8) { pd.g = pd.b.querySelector('svg').cloneNode(true); pd.g.setAttribute('class', 'surukle'); document.body.append(pd.g); } if (pd?.g) { pd.g.style.left = e.clientX - 30 + 'px'; pd.g.style.top = e.clientY - 25 + 'px'; } };
pal.onpointerup = pal.onpointercancel = e => {
  const d = pd; pd = null; if (!d) return; d.g?.remove(); if (e.type === 'pointercancel') return; const r = sv.getBoundingClientRect();
  if (d.g) { if (e.clientX > r.left && e.clientX < r.right && e.clientY > r.top && e.clientY < r.bottom) put(d.k, ...XY(e)); } else { const n = (B?.items.length || 0) % 6 * 20; put(d.k, (r.width / 2 - V.x) / V.k + n, (r.height / 2 - V.y) / V.k + n); }
};
pal.onkeydown = e => { const b = e.target.closest('[data-a]'); if (b && e.key === 'Enter' && pid && !buffer) { e.preventDefault(); put(b.dataset.a, (sv.clientWidth / 2 - V.x) / V.k, (sv.clientHeight / 2 - V.y) / V.k); } };

/* ---- export ---- */
const LT = { '--sheet': '#fcfcfa', '--line': '#1b2628', '--face': '#ffffff', '--zone': '#eef1ee', '--dot': '#c5cac5', '--hot': '#c8321a' };
function svgOut() {
  sel.clear(); pend = null; const [a, b, c, d] = bounds(), w = c - a, H = d - b;
  const root = s('svg', { width: w, height: H, viewBox: `${a} ${b} ${w} ${H}`, 'font-family': 'Barlow,Arial,sans-serif' }, s('rect', { x: a, y: b, width: w, height: H, fill: '#fcfcfa' }), inner());
  for (const e of root.querySelectorAll('*')) for (const n of ['fill', 'stroke']) { const m = e.getAttribute(n)?.match(/^var\((--\w+)\)$/); if (m) e.setAttribute(n, LT[m[1]] || '#000'); }
  render(); return { w, h: H, root, s: new XMLSerializer().serializeToString(root) };
}
$('svgx').onclick = () => { if (B?.items.length) download(fileName(B.name) + '.svg', new Blob([svgOut().s], { type: 'image/svg+xml' })); };
// PDF: the browser's print dialog opens ("Save as PDF"). Page orientation follows the drawing's shape.
$('pdf').onclick = () => {
  if (!B?.items.length) return toast(t('The drawing is empty.')); const o = svgOut(), box = $('yazdir');
  box.className = o.w >= o.h ? 'yatay' : 'dikey'; o.root.removeAttribute('width'); o.root.removeAttribute('height');
  box.replaceChildren(h('header', {}, h('b', {}, B.name), h('span', {}, [$('pname').textContent, new Date().toLocaleDateString(loc)].filter(Boolean).join(' · '))), o.root);
  addEventListener('afterprint', () => box.replaceChildren(), { once: true }); print();
};
$('png').onclick = () => {
  if (!B?.items.length) return; const n = fileName(B.name) + '.png', o = svgOut(), i = new Image();
  i.onload = () => { const k = Math.min(2, 6000 / Math.max(o.w, o.h)), c = document.createElement('canvas'); c.width = o.w * k; c.height = o.h * k; c.getContext('2d').drawImage(i, 0, 0, c.width, c.height); c.toBlob(b => b && download(n, b)); };
  i.onerror = () => toast(t('Could not create the PNG.')); i.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(o.s);
};
