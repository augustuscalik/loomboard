// History: who did what, and when. Filtered by person.
import { h, toast } from './dom.js';
import { api } from './api.js';
import { PS, TS, DS, PR } from './status.js';

import { t, tn, loc } from './i18n.js';

// Sentences are templates: {who} the actor, {what} the object template below, {item} the record name. Each language builds the word order in its own template.
const KIND = { parts: t('the part {item}##history object'), tasks: t('the task {item}##history object'), decisions: t('the decision {item}##history object'), notes: t('the note {item}##history object'), subs: t('the sub-project {item}##history object'), firms: t('the supplier {item}##history object'), comments: t('the note under {item}##history object'), links: t('the link {item}##history object'),
  boards: t('the drawing {item}##history object'), sembol: t('the symbol {item}##history object'), proje: t('the project {item}##history object'), uye: t('the member {item}##history object'), izin: t('sign-in access for {item}##history object') };
const DO = { ekle: t('{who} added {what}'), degis: t('{who} changed {what}'), sil: t('{who} deleted {what}'), surum: t('{who} saved {what} as a version'), geri: t('{who} reverted {what} to an earlier version') };
const SESSION = { giris: t('{who} signed in'), cikis: t('{who} signed out'), giris_red: t('{who} tried to sign in but is not on the allow list') };
const MSG = { sil: t('{who} deleted a message'), degis: t('{who} edited a message'), tepki: t('{who} reacted to a message'), sabit: t('{who} pinned a message'), sabit_kaldir: t('{who} unpinned a message') };
const FIELD = { name: t('Name'), title: t('Title'), qty: t('Qty'), status: t('Status'), box: t('Section'), where: t('Supplier'), note: t('Note'), due: t('Due date'), why: t('Why'), date: t('Date'), text: t('Text##record field'), sub: t('Sub-project'), assignee: t('Assignee'), prio: t('Priority'), checks: t('Checklist'), code: t('Code'), price: t('Unit price'), url: t('Link'), desc: t('Description'), rules: t('Claude rules'), archived: t('Archive'), yazan: t('Author'),
  x: t('position'), y: t('position'), w: t('size'), h: t('size'), rot: t('orientation'), flip: t('orientation'), label: t('text##drawing'), color: t('color'), pinsL: t('pins'), pinsR: t('pins'), a: t('connection'), b: t('connection'), gauge: t('cross-section'), len: t('length'), pts: t('line##drawing') };
const ITEM = { box: t('box##drawing item'), conn: t('connector'), note: t('text##drawing'), zone: t('zone'), pen: t('line##drawing'), node: t('junction'), kablo: t('cable'), relay: t('relay'), fuse: t('fuse'), battery: t('battery'), v12: '+12V', gnd: t('ground##drawing item'), lamp: t('lamp'), motor: t('motor'), sw: t('switch'), btn: t('push button'), res: t('resistor'), cap: t('capacitor'), diode: t('diode'), mosfet: 'MOSFET' };
const TONE = ['mavi', 'mor', 'yesil', 'sari', 'kirmizi', 'gri'];
const clock = x => new Date(x).toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' }), day = x => new Date(x).toLocaleDateString(loc, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
const date = v => /^\d{4}-\d\d-\d\d$/.test(v) ? new Date(v + 'T00:00').toLocaleDateString(loc, { day: '2-digit', month: '2-digit', year: 'numeric' }) : String(v).split('-').reverse().join('.');
const val = (r, f, v) => v === '' || v == null ? t('empty') : f === 'prio' ? PR[v] || v : v === true ? t('yes') : v === false ? t('no') : f === 'status' ? ({ parts: PS, tasks: TS }[r.kind] || DS)[v] || v : f === 'date' || f === 'due' ? date(v) : String(v);
// Puts text or an element into the {name} slots of a template; the returned array is rendered with h().
const mix = (s, v) => s.split(/\{(\w+)\}/).flatMap((x, i) => (i % 2 ? (x in v ? v[x] : `{${x}}`) : x) || []);

function details(r) {
  const d = r.detail;
  if (r.action === 'ciz') return [['ekle', list => t('Added: {list}', { list })], ['degis', list => t('Changed: {list}', { list })], ['sil', list => t('Deleted: {list}', { list })]].filter(([k]) => d.n?.[k]).map(([k, say]) => {
    const seen = new Set((d[k] || []).map(e => (ITEM[e.t] || e.t) + (e.l ? ` "${e.l}"` : '') + (e.f ? ` (${[...new Set(e.f.map(f => FIELD[f] || f))].join(', ')})` : ''))), list = [...seen].join(', '), rest = d.n[k] - (d[k] || []).length;
    return say(rest > 0 ? tn('{list} and {n} more item', '{list} and {n} more items', rest, { list }) : list);
  });
  if (d.parcalar) return [d.parcalar.join(', ')];
  if (d.oge != null) return [d.oge ? tn('along with its {n} item', 'along with its {n} items', d.oge) : t('Empty drawing')];
  if (d.yazan !== undefined) return [t('Message written by: {name}', { name: d.yazan || t('unknown') })];
  return Object.entries(d).filter(([, v]) => Array.isArray(v)).map(([f, [a, z]]) => r.action === 'sil' ? `${FIELD[f] || f}: ${val(r, f, a)}` : r.kind === 'comments' && r.action === 'ekle' ? val(r, f, z) : `${FIELD[f] || f}: ${val(r, f, a)} → ${val(r, f, z)}`);
}
// Consecutive actions by the same person on the same drawing are merged into one line.
function group(rows) {
  const out = [];
  for (const r of rows) {
    const p = out.at(-1);
    if (p && r.action === 'ciz' && p.action === 'ciz' && p.byId === r.byId && !p.detail.claude === !r.detail.claude && p.item === r.item && p.first - r.at < 6e5) {
      p.first = r.at; for (const k of ['ekle', 'degis', 'sil']) if (r.detail[k]) { p.detail[k] = [...(p.detail[k] || []), ...r.detail[k]]; p.detail.n[k] = (p.detail.n[k] || 0) + r.detail.n[k]; }
    } else out.push({ ...r, first: r.at, detail: structuredClone(r.detail) });
  }
  return out;
}

export class History {
  constructor(box) { this.box = box; this.url = ''; this.who = ''; this.rows = []; this.load = 0; }
  open(url) { if (url !== this.url) { this.url = url; this.who = ''; this.rows = []; this.box.replaceChildren(h('p', { class: 'none' }, t('Loading…'))); } this.get(); }
  close() { this.url = ''; this.load++; clearTimeout(this.timer); }
  bump() { clearTimeout(this.timer); this.timer = setTimeout(() => this.url && this.rows.length <= 100 && this.get(), 700); }
  async get(older) {
    const n = ++this.load, q = new URLSearchParams(); if (this.who) q.set('kisi', this.who); if (older) q.set('once', this.rows.at(-1).id);
    try { const d = await api('GET', this.url + '?' + q); if (n !== this.load) return; this.rows = older ? [...this.rows, ...d.rows] : d.rows; this.more = d.more; this.people = d.people; this.draw(); }
    catch (e) { if (n === this.load && e.status !== 401) toast(e.message); }
  }
  tone(id) { const i = this.people.findIndex(p => p.id === id); return i < 0 ? 'gri' : TONE[i % TONE.length]; }
  draw() {
    const pick = (id, l, n) => h('button', { class: 'line', 'aria-pressed': String(this.who === id), onclick: () => { this.who = id; this.get(); } }, id && h('i', { class: 'nokta', 'data-d': this.tone(id) }), l, n != null && h('small', { class: 'adet' }, n));
    let last = '';
    const list = group(this.rows).flatMap(r => {
      const d = day(r.at), head = d !== last && h('h4', {}, d); last = d;
      const who = mix(r.detail?.claude ? t('{name} (with Claude)') : '{name}', { name: h('b', {}, r.by) }), item = r.title && h('q', {}, r.title), n = parseInt(r.title) || 0; // the title of a BOM entry starts with the part count
      const line = r.kind === 'oturum' && SESSION[r.action] || (r.action === 'bom' ? tn('{who} added {n} part from a BOM list', '{who} added {n} parts from a BOM list', n) : r.kind === 'mesaj' ? MSG[r.action] || t('{who} wrote a message')
        : r.action === 'ciz' ? t('{who} worked on the drawing {item}') : r.kind === 'comments' && r.action === 'ekle' ? t('{who} wrote a note under {item}') : r.action === 'yedek' ? t('{who} downloaded a backup of the project {item}') : DO[r.action] || '{who} {what} ' + r.action);
      return [head, h('div', { class: 'gs' }, h('span', { class: 'kisi', 'data-d': this.tone(r.byId) }, (r.by || '?')[0].toLocaleUpperCase(loc)),
        h('div', {}, h('div', {}, mix(line, { who, item, what: mix(KIND[r.kind] ?? '{item} ' + r.kind, { item }) })),
          details(r).map(x => h('small', {}, x))), h('time', {}, clock(r.at)))].filter(Boolean);
    });
    this.box.replaceChildren(h('div', { class: 'secim' }, pick('', t('Everyone')), ...this.people.map(p => pick(p.id, p.name, p.n))), ...(list.length ? list : [h('p', { class: 'none' }, t('No activity yet.'))]),
      ...(this.more ? [h('button', { class: 'line', onclick: () => this.get(true) }, t('Older'))] : []));
  }
}
