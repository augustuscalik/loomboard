// Tasks, parts, decisions, notes.
import { $, h, toast, openDlg, closeDlg, download, fileName, uid, today } from './dom.js';
import { api } from './api.js';
import { bomForm } from './bom.js';
import { PS, TS, DS, PR, tone } from './status.js';
import { t, tn, loc } from './i18n.js';

const KIND = {
  // t: name, n: new record title, d and r: deleted / restored toast, f: fields
  parts: { t: t('Part'), n: t('New part'), d: t('Part deleted.'), r: t('Part restored.'), f: [['name', t('Part')], ['qty', t('Qty / amount')], ['status', t('Status'), PS], ['sub', t('Sub-project'), () => subOpts()], ['box', t('Section (front box, cabin…)')], ['where', t('Supplier / vendor'), 'firm'], ['code', t('Part number / MPN')], ['price', t('Unit price (e.g. 12.50 or 3 $)')], ['url', t('Link (product page, datasheet)'), 'url'], ['note', t('Note'), 'area']] },
  tasks: { t: t('Task'), n: t('New task'), d: t('Task deleted.'), r: t('Task restored.'), f: [['title', t('Task')], ['status', t('Status'), TS], ['prio', t('Priority'), PR], ['due', t('Due date'), 'date'], ['checks', t('Checklist'), 'checks'], ['assignee', t('Assignee'), () => whoOpts()], ['sub', t('Sub-project'), () => subOpts()], ['note', t('Note'), 'area']] },
  decisions: { t: t('Decision'), n: t('New decision'), d: t('Decision deleted.'), r: t('Decision restored.'), f: [['title', t('Decision')], ['why', t('Why'), 'area'], ['date', t('Date'), 'date'], ['sub', t('Sub-project'), () => subOpts()]] },
  subs: { t: t('Sub-project'), n: t('New sub-project'), f: [['name', t('Name (Front ECU, Master, Rear ECU…)')], ['status', t('Status'), DS], ['desc', t('Description'), 'area']] },
  notes: { t: t('Note'), n: t('New note'), d: t('Note deleted.'), r: t('Note restored.'), f: [['title', t('Title')], ['text', t('Note'), 'area'], ['sub', t('Sub-project'), () => subOpts()]] },
};
const empty = () => ({ parts: [], tasks: [], decisions: [], notes: [], subs: [], firms: [], comments: [], links: [] });
const hooks = { boards: () => [], openBoard() {}, sub() {}, subs() {}, members: () => [] };
const whoOpts = () => ({ '': t('Nobody'), ...Object.fromEntries(hooks.members().map(m => [m.id, m.name])) }), whoName = t => hooks.members().find(m => m.id === t.assignee)?.name;
export const people = () => { if (pid) draw(); }; // members changed
export const on = x => Object.assign(hooks, x);
export const subOpts = () => ({ '': t('General'), ...Object.fromEntries(S.subs.map(x => [x.id, x.name])) }), subId = p => S.subs.some(x => x.id === p.sub) ? p.sub : '';
export const subNow = () => sub;
export function setSub(id) { sub = id; draw(); hooks.sub(); }
let sub = null; // null: all, '': unassigned, otherwise the sub-project id
let pid = '', pname = '', S = empty(), seen = new Map(), buffer = null, load = 0;
const url = (p, k, id) => `/api/projeler/${encodeURIComponent(p)}/kayitlar/${k}/${encodeURIComponent(id)}`;
const fd = s => /^\d{4}-\d\d-\d\d$/.test(s || '') ? new Date(s + 'T00:00').toLocaleDateString(loc, { day: '2-digit', month: '2-digit', year: 'numeric' }) : '';

/* ---- data ---- */
// Only a version newer than the known one is applied; a late event cannot roll back or revive a deleted record.
function apply(e) {
  const k = e.kind, id = e.rec?.id ?? e.id, v = e.rec?.version ?? e.version, key = k + ' ' + id;
  if (v <= (seen.get(key) || 0)) return;
  seen.set(key, v);
  const a = S[k], i = a.findIndex(x => x.id === id);
  if (!e.rec) { if (i >= 0) a.splice(i, 1); } else if (i >= 0) a[i] = e.rec; else { a.push(e.rec); a.sort((x, y) => x.at - y.at); }
}
export function event(e) {
  if (e.pid !== pid) return;
  if (e.t === 'recs') { const a = e.recs.map(rec => ({ t: 'rec', kind: e.kind, rec })); if (buffer) buffer.push(...a); else { a.forEach(apply); draw(); } return; }
  if (buffer) buffer.push(e); else { apply(e); draw(); } }
export async function sync() {
  const p = pid, n = ++load; buffer ??= [];
  try {
    const d = await api('GET', `/api/projeler/${encodeURIComponent(p)}/kayitlar`); if (n !== load) return;
    S = { ...empty(), ...d }; seen = new Map(Object.entries(d).flatMap(([k, a]) => a.map(r => [k + ' ' + r.id, r.version])));
  } catch (e) { if (n !== load) return; if (e.status !== 401) toast(e.message); }
  const b = buffer; buffer = null; b.forEach(apply); draw(); if (wanted) show(...wanted);
}
// Arrived from search: open the record dialog once it has loaded.
let wanted = null;
export function show(kind, id) { wanted = [kind, id]; if (buffer) return; wanted = null; const r = S[kind]?.find(x => x.id === id); if (r) form(kind, r); else toast(t('Record not found. It may have been deleted.')); }
export function open(p, name) { pname = name; if (p === pid) return; pid = p; wanted = null; sub = null; S = empty(); seen = new Map(); buffer = []; draw(); hooks.sub(); sync(); }
export function close() { pid = ''; load++; S = empty(); buffer = null; draw(); }
async function save(p, k, rec, data) {
  const r = await api('PUT', url(p, k, rec.id), { version: rec.version || 0, data });
  event({ t: 'rec', pid: p, kind: k, rec: r });
}
// Quick successive changes to the same record are queued; each is written on top of the record's latest state.
const line = new Map();
const quick = (k, r, change) => {
  const p = pid, key = k + ' ' + r.id, run = () => {
    if (p !== pid) return;
    const { id, at, version, by, byId, editor, editedAt, ...o } = S[k].find(x => x.id === r.id) || r;
    return save(p, k, { id, version }, { ...o, ...change }).catch(e => { toast(e.message); draw(); if (e.status === 409) sync(); });
  };
  const q = (line.get(key) || Promise.resolve()).then(run); line.set(key, q); q.then(() => line.get(key) === q && line.delete(key));
};

const when = x => new Date(x).toLocaleString(loc, { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
function who(r, kind) {
  const v = { name: r.by, time: when(r.at) }, a = r.by && (kind === 'decisions' ? t('Decision added by {name}, {time}', v) : t('Added by {name}, {time}', v)), e = { name: r.editor, time: when(r.editedAt) }, b = r.editor && (a ? t('last edited by {name}, {time}##continues after "Added by …"', e) : t('Last edited by {name}, {time}', e));
  return [a, b].filter(Boolean).join(' · ');
}

/* ---- form ---- */
export function form(kind, rec, pre) {
  const K = KIND[kind], v = pre || rec || {}, p = pid, target = rec || { id: uid() }, el = {};
  const fields = K.f.map(([n, l, t]) => {
    const x = v[n] ?? (n === 'date' && !rec ? today() : n === 'sub' && sub && !rec ? sub : ''); if (typeof t === 'function') t = t();
    if (t === 'firm') { const f = firmInput(x); el[n] = f.input; return h('div', { class: 'alan' }, l, f.box); }
    if (t === 'checks') { el[n] = checkList(Array.isArray(x) ? x : []); return h('div', { class: 'alan' }, l, el[n]); }
    el[n] = t === 'area' ? h('textarea', { rows: 3, value: x, maxlength: 20000 }) : t === 'url' ? h('input', { type: 'url', value: x, maxlength: 1000, placeholder: 'https://…' })
      : t && typeof t === 'object' ? h('select', {}, Object.entries(t).map(([k, o]) => h('option', { value: k }, o)))
        : h('input', { type: t || 'text', value: x, maxlength: t ? null : 300 });
    if (t && typeof t === 'object') el[n].value = t[x] ? x : Object.keys(t)[0];
    return h('label', { hidden: n === 'sub' && !S.subs.length }, l, el[n]); // no sub-projects: do not offer the choice
  });
  const ok = h('button', { class: 'hot' }, t('Save'));
  const act = async f => { ok.disabled = true; try { await f(); closeDlg(); } catch (e) { toast(e.message); if (e.status === 409) sync(); } ok.disabled = false; };
  const del = rec && h('button', {
    type: 'button', class: 'kir', onclick: e => {
      const b = e.currentTarget; if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = kind === 'subs' ? t('Its contents move to General. Press again to delete') : t('Delete? Press again'); return; }
      act(async () => {
        const { id, at, version, by, byId, editor, editedAt, ...data } = rec, links = S.links.filter(l => same(l.a, kind, id) || same(l.b, kind, id)), mine = notesOf(kind, id).filter(c => c.byId === hooks.me?.());
        await api('DELETE', url(p, kind, rec.id) + '?version=' + rec.version); if (p === pid) sync();
        if (THREAD[kind]) toast(K.d, [t('Undo'), async () => { // the record, its links and the person's own notes come back
          try { await save(p, kind, { id }, data); for (const l of links) await save(p, 'links', { id: l.id }, { a: l.a, b: l.b }).catch(() => {}); for (const c of mine) await save(p, 'comments', { id: c.id }, { kind, to: id, text: c.text }).catch(() => {}); toast(K.r); }
          catch (x) { toast(x.message); }
        }]);
      });
    },
  }, t('Delete'));
  const first = () => K.f.map(([n]) => el[n].value).join('\0'), was = first(), more = rec && THREAD[kind] && extras(kind, rec, () => first() !== was);
  openDlg(...[h('form', {
    onsubmit: e => {
      e.preventDefault(); const o = Object.fromEntries(K.f.map(([n, , t]) => [n, t === 'checks' ? JSON.parse(el[n].value) : el[n].value.trim()])), f = K.f[0];
      if (!o[f[0]]) { el[f[0]].focus(); return toast(t('{field} cannot be empty.', { field: f[1] })); }
      act(() => save(p, kind, target, o));
    },
  }, h('h3', {}, rec ? K.t : K.n), fields, rec && who(rec, kind) && h('small', { class: 'none' }, who(rec, kind)),
  h('div', { class: 'end' }, del, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Cancel')), ok)), more?.box].filter(Boolean));
  panel = more;
}
$('dlg').addEventListener('close', () => panel = null);
document.addEventListener('click', e => { const a = e.target.closest('[data-add]'); if (a && pid) form(a.dataset.add); });

/* ---- checklist: the steps of a task. Its value is JSON text so the form's "has it changed" check works ---- */
function checkList(items) {
  let a = items.map(c => ({ t: c.t, done: !!c.done })); const list = h('div'), add = h('input', { maxlength: 300, placeholder: t('Add a step, press Enter'), 'aria-label': t('Add a step to the checklist') }), box = h('div', { class: 'adimlar' }, list, add);
  const paint = () => list.replaceChildren(...a.map((c, i) => { const ck = h('input', { type: 'checkbox', 'aria-label': c.t, onchange: e => { c.done = e.currentTarget.checked; } }); ck.checked = c.done;
    return h('div', {}, ck, h('input', { value: c.t, maxlength: 300, 'aria-label': t('Step'), oninput: e => { c.t = e.currentTarget.value; } }), h('button', { type: 'button', class: 'x', 'aria-label': t('Delete step'), onclick: () => { a.splice(i, 1); paint(); } }, '×')); }));
  const push = () => { const s = add.value.trim(); if (!s) return false; if (a.length >= 60) { toast(t('A checklist can have at most 60 steps.')); return true; } a.push({ t: s, done: false }); add.value = ''; paint(); return true; };
  add.onkeydown = e => { if (e.key === 'Enter' && add.value.trim()) { e.preventDefault(); push(); } };
  Object.defineProperty(box, 'value', { get: () => { push(); return JSON.stringify(a.map(c => ({ t: c.t.trim(), done: c.done })).filter(c => c.t)); } });
  box.focus = () => add.focus(); paint(); return box;
}

const SEP = (1.5).toLocaleString(loc).includes(',') ? ';' : ','; // CSV: in locales with a decimal comma Excel expects ';'
/* ---- money: reads input like "12,50", "1.250,00 TL", "3 $" ---- */
export function parseMoney(s) {
  const m = String(s ?? '').match(/\d[\d.,]*/); if (!m) return null; let n = m[0].replace(/[.,]+$/, '');
  if (/,\d{1,2}$/.test(n)) n = n.replace(/\./g, '').replace(',', '.'); else if (/\.\d{3}(\D|$)/.test(n) && !/\.\d{1,2}$/.test(n)) n = n.replace(/[.,]/g, ''); else n = n.replace(/,/g, '');
  const v = parseFloat(n), c = String(s).replace(m[0], '').trim().toLocaleUpperCase(loc); if (!isFinite(v)) return null;
  // A number without a unit is in the locale's currency (₺ in Turkish); Turkish names are recognised in every language.
  return { v, c: !c ? t('$##default currency symbol') : /^(\$|USD|DOLAR|DOLLARS?)$/.test(c) ? '$' : /^(€|EUR|EUROS?|AVRO)$/.test(c) ? '€' : /^(₺|TL|TRY|L[İI]RA)$/.test(c) ? '₺' : c.slice(0, 6) };
}
const qtyOf = x => { const m = String(x ?? '').match(/\d+(?:[.,]\d+)?/); return m ? parseFloat(m[0].replace(',', '.')) : 1; };
const fmt = (v, c) => v.toLocaleString(loc, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' ' + c;
const cost = p => { const f = parseMoney(p.price); return f && { v: f.v * qtyOf(p.qty), c: f.c, f }; };
function total(parts) { const m = new Map(); for (const p of parts) { const t = cost(p); if (t) m.set(t.c, (m.get(t.c) || 0) + t.v); } return [...m].map(([c, v]) => fmt(v, c)).join(' + '); }

/* ---- supplier: suggests while typing, × removes from the list, a newly typed one is saved with the part ---- */
function firmInput(value) {
  const input = h('input', { value, maxlength: 300, autocomplete: 'off', role: 'combobox', 'aria-label': t('Supplier / vendor'), 'aria-expanded': 'false', placeholder: t('Type or pick from the list') }), list = h('div', { class: 'oneri', role: 'listbox', hidden: true });
  let hi = -1, typed = false; const low = x => x.trim().toLocaleLowerCase(loc), p = pid;
  const found = () => S.firms.filter(f => !typed || low(f.name).includes(low(input.value))).sort((a, b) => a.name.localeCompare(b.name, loc));
  const hide = () => { list.hidden = true; hi = -1; input.setAttribute('aria-expanded', 'false'); }, choose = f => { input.value = f.name; hide(); };
  const show = () => {
    const a = found(), isNew = input.value.trim() && !S.firms.some(f => low(f.name) === low(input.value)); hi = Math.min(hi, a.length - 1);
    list.replaceChildren(...a.map((f, i) => h('div', { role: 'option', 'aria-selected': String(i === hi) }, h('button', { type: 'button', tabindex: -1, onclick: () => choose(f) }, f.name),
      h('button', { type: 'button', tabindex: -1, class: 'x', 'aria-label': t('Remove {name} from the list', { name: f.name }), title: t('Remove from the list'), onclick: async () => { try { await api('DELETE', url(p, 'firms', f.id) + '?version=' + f.version); if (p === pid) event({ t: 'rec_del', pid: p, kind: 'firms', id: f.id, version: f.version + 1 }); show(); } catch (e) { toast(e.message); } } }, '×'))),
    ...(isNew ? [h('small', {}, t('"{name}" is a new supplier. It will be saved with the part.', { name: input.value.trim() }))] : []));
    list.hidden = !list.children.length; input.setAttribute('aria-expanded', String(!list.hidden));
  };
  list.onpointerdown = e => e.preventDefault(); // keep focus in the input
  input.onfocus = () => { typed = false; show(); }; input.onclick = () => list.hidden && show(); input.oninput = () => { typed = true; hi = -1; show(); }; input.onblur = hide;
  input.onkeydown = e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = found().length; hi = n ? (hi + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : -1; show(); }
    else if (e.key === 'Enter' && hi >= 0) { e.preventDefault(); choose(found()[hi]); } else if (e.key === 'Escape' && !list.hidden) { e.preventDefault(); e.stopPropagation(); hide(); }
  };
  return { input, box: h('div', { class: 'firma' }, input, list) };
}

/* ---- below the record: notes and links ---- */
const THREAD = { tasks: t('Tasks'), parts: t('Parts'), decisions: t('Decisions'), notes: t('Notes') }, BOARDS = t('Drawings');
let panel = null;
const same = (r, kind, id) => r.kind === kind && r.id === id, nameOf = x => x.name || x.title;
const target = r => r.kind === 'boards' ? hooks.boards().find(b => b.id === r.id) : S[r.kind]?.find(x => x.id === r.id);
const linked = (kind, id) => S.links.flatMap(l => { const o = same(l.a, kind, id) ? l.b : same(l.b, kind, id) ? l.a : null, t = o && target(o); return t ? [{ l, ref: o, t }] : []; });
const notesOf = (kind, id) => S.comments.filter(c => c.kind === kind && c.to === id);
const drop = async (k, r) => { const p = pid; try { await api('DELETE', url(p, k, r.id) + '?version=' + r.version); event({ t: 'rec_del', pid: p, kind: k, id: r.id, version: r.version + 1 }); } catch (e) { toast(e.message); } };
const say = c => h('div', { class: 'yorum' }, h('small', {}, h('b', {}, c.by || t('Old record')), ' ', when(c.at)), h('div', {}, c.text));
function extras(kind, rec, dirty) {
  const notes = h('div'), links = h('div'), text = h('input', { maxlength: 5000, placeholder: t('Write a note…'), 'aria-label': t('Write a note') }), send = h('button', { class: 'line' }, t('Send')), p = pid;
  const pick = h('select', { 'aria-label': t('Link a record'), onchange: async () => { const [k, id] = pick.value.split('\n'); if (!k) return; try { await save(p, 'links', { id: uid() }, { a: { kind, id: rec.id }, b: { kind: k, id } }); } catch (e) { toast(e.message); refresh(); } } });
  const go = ref => { if (dirty()) return toast(t('Save or discard your changes first.')); if (ref.kind === 'boards') { closeDlg(); hooks.openBoard(ref.id); } else form(ref.kind, target(ref)); };
  function refresh() {
    notes.replaceChildren(...notesOf(kind, rec.id).map(c => { const e = say(c); if (c.byId === hooks.me?.() || hooks.owner?.()) e.append(h('button', { type: 'button', class: 'x', 'aria-label': t('Delete note'), onclick: b => { const x = b.currentTarget; if (x.dataset.sure) drop('comments', c); else { x.dataset.sure = 1; x.textContent = t('Delete this note?'); } } }, '×')); return e; }));
    const have = linked(kind, rec.id); links.replaceChildren(...have.map(({ l, ref, t: rec2 }) => h('span', { class: 'bag' }, h('button', { type: 'button', onclick: () => go(ref) }, h('small', {}, (THREAD[ref.kind] || BOARDS) + ' '), nameOf(rec2)), h('button', { type: 'button', class: 'x', 'aria-label': t('Remove link'), onclick: () => drop('links', l) }, '×'))));
    pick.replaceChildren(h('option', { value: '' }, t('Link a record…')), ...[...Object.entries(THREAD).map(([k, l]) => [k, l, S[k]]), ['boards', BOARDS, hooks.boards()]].map(([k, l, a]) => {
      const o = a.filter(x => !(k === kind && x.id === rec.id) && !have.some(q => same(q.ref, k, x.id))); return o.length ? h('optgroup', { label: l }, o.map(x => h('option', { value: k + '\n' + x.id }, nameOf(x)))) : null; }).filter(Boolean));
  }
  refresh();
  return { refresh, focus: () => text.focus(), box: h('div', { class: 'ek' }, h('h4', {}, t('Related records')), links, pick, h('h4', {}, t('Notes')), notes,
    h('form', { class: 'yaz', onsubmit: async e => { e.preventDefault(); const s = text.value.trim(); if (!s) return; send.disabled = true; try { await save(p, 'comments', { id: uid() }, { kind, to: rec.id, text: s }); text.value = ''; } catch (x) { toast(x.message); } send.disabled = false; } }, text, send)) };
}

/* ---- screen ---- */
const NEXT = { todo: ['doing', t('Start')], doing: ['done', t('Finish')], waiting: ['doing', t('Resume')], done: ['todo', t('Reopen')] };
const none = x => h('p', { class: 'none' }, buffer ? t('Loading…') : x);
const inSub = x => sub === null || subId(x) === sub, tag = x => sub === null && subId(x) && h('small', { class: 'by' }, subOpts()[subId(x)]);
const extra = (k, x) => { const a = linked(k, x.id).map(q => nameOf(q.t)), n = k === 'decisions' ? 0 : notesOf(k, x.id).length, s = [a.length && t('Related: {list}', { list: a.join(', ') }), n && tn('{n} note', '{n} notes', n)].filter(Boolean).join(' · '); return s && h('small', { class: 'by' }, s); };
let subsWas = '';
function draw() {
  if (sub && !S.subs.some(x => x.id === sub) && !buffer) sub = null;
  const all = ['tasks', 'parts', 'decisions', 'notes'].flatMap(k => S[k]), count = id => all.filter(x => id === null || subId(x) === id).length, cur = S.subs.find(x => x.id === sub);
  $('subs').replaceChildren(...[[null, t('All')], ...S.subs.map(x => [x.id, x.name, x.status || 'active']), ...(S.subs.length ? [['', t('General')]] : [])].map(([id, l, st]) =>
    h('button', { class: 'line', 'aria-pressed': String(sub === id), title: id && sub === id ? t('Click to change its name, status or description') : st ? DS[st] : null, onclick: () => id && sub === id ? form('subs', cur) : setSub(id) }, st && h('i', { class: 'nokta', 'data-d': tone(st) }), l + ' ', h('small', {}, String(count(id))), id && sub === id && ' ✎')),
  ...(pid ? [h('button', { onclick: () => form('subs') }, t('+ Sub-project'))] : []), ...(cur ? [h('p', {}, h('span', { class: 'rozet', 'data-d': tone(cur.status || 'active') }, DS[cur.status || 'active']), ' ', cur.desc || '')] : []));
  const key = JSON.stringify(S.subs.map(x => [x.id, x.name])); if (key !== subsWas) { subsWas = key; hooks.subs(); }
  panel?.refresh();

  const ms = hooks.members(), tf = $('tf'), key2 = JSON.stringify(ms.map(m => [m.id, m.name]));
  if (tf.dataset.k !== key2) { const v = tf.value; tf.dataset.k = key2; tf.replaceChildren(h('option', { value: '' }, t('Everyone’s tasks')), ...ms.map(m => h('option', { value: m.id }, m.name)), h('option', { value: '-' }, t('Unassigned'))); tf.value = ms.some(m => m.id === v) || v === '-' ? v : ''; }
  tf.hidden = ms.length < 2 && !S.tasks.some(t => t.assignee);
  const mine = t => !tf.value || (tf.value === '-' ? !whoName(t) : t.assignee === tf.value);
  const rank = t => t.prio === 'high' ? 0 : t.prio === 'low' ? 2 : 1;
  const tasks = S.tasks.filter(inSub).filter(mine).sort((a, b) => rank(a) - rank(b) || (a.due || '9').localeCompare(b.due || '9') || a.at - b.at), by = x => tasks.filter(t => (TS[t.status] ? t.status : 'todo') === x);
  $('kan').replaceChildren(...Object.entries(TS).map(([x, l]) => h('section', { 'data-s': x }, h('h4', { 'data-d': tone(x) }, l, h('span', {}, String(by(x).length))),
    by(x).map(w => h('div', { class: 'card', 'data-d': tone(x), 'data-id': w.id }, h('button', { onclick: () => form('tasks', w) }, w.prio === 'high' && h('i', { class: 'onc', title: t('High priority'), role: 'img', 'aria-label': t('High priority') }, '!'), w.title,
      whoName(w) && h('small', { class: 'kimde' }, whoName(w)), w.checks?.length ? h('small', { class: 'adim' }, `☑ ${w.checks.filter(c => c.done).length}/${w.checks.length}`) : null, w.prio === 'low' && h('small', {}, t('Low priority')), w.due && h('small', { class: x !== 'done' && w.due < today() ? 'late' : '' }, fd(w.due)), w.note && h('small', {}, w.note), tag(w), extra('tasks', w)),
    h('button', { class: 'nx', onclick: () => quick('tasks', w, { status: NEXT[x][0] }) }, NEXT[x][1]))),
    !by(x).length && none(t('Empty##column')))));
  $('tprog').style.width = tasks.length ? 100 * by('done').length / tasks.length + '%' : 0;

  const q = $('pq').value.toLocaleLowerCase(loc), f = $('pf').value, g = new Map(), order = ['', ...S.subs.map(x => x.id)], opts = subOpts();
  for (const p of S.parts) {
    if (sub !== null && subId(p) !== sub || f && p.status !== f || q && ![p.name, p.box, p.where, p.note, p.code, opts[subId(p)]].join(' ').toLocaleLowerCase(loc).includes(q)) continue;
    const k = subId(p), b = p.box || t('General'); if (!g.has(k)) g.set(k, new Map()); const m = g.get(k); if (!m.has(b)) m.set(b, []); m.get(b).push(p);
  }
  const pick = (v, o, label, save, p = {}) => { const e = h('select', { 'aria-label': label, onchange: x => save(x.currentTarget.value), ...p }, Object.entries(o).map(([k, l]) => h('option', { value: k }, l))); e.value = v; return e; };
  const row = p => { const info = [p.code, p.where, p.note].filter(Boolean).join(' · '), m = cost(p);
    return h('div', { class: 'row' + (S.subs.length ? ' alt' : '') }, h('div', { class: 'ad' }, h('button', { onclick: () => form('parts', p) }, p.name, info && h('small', {}, info), m && h('small', { class: 'fiyat' }, qtyOf(p.qty) !== 1 ? `${fmt(m.f.v, m.c)} × ${qtyOf(p.qty).toLocaleString(loc)} = ${fmt(m.v, m.c)}` : fmt(m.v, m.c)), extra('parts', p), p.by && h('small', { class: 'by' }, p.by)),
      /^https?:\/\//.test(p.url || '') && h('a', { href: p.url, target: '_blank', rel: 'noopener noreferrer', title: p.url, 'aria-label': t('Open the link for {name}', { name: p.name }) }, '↗')), h('span', {}, p.qty || ''),
      S.subs.length > 0 && pick(subId(p), opts, t('Sub-project of {name}', { name: p.name }), v => quick('parts', p, { sub: v }), { class: 'sb' }), pick(p.status, PS, t('Status of {name}', { name: p.name }), v => quick('parts', p, { status: v }), { 'data-d': tone(p.status) })); };
  $('parts').replaceChildren(...order.filter(k => g.has(k)).reverse().sort((a, b) => !a - !b || order.indexOf(a) - order.indexOf(b)).flatMap(k => [
    S.subs.length && sub === null && h('h3', { class: 'altp' }, k ? opts[k] : t('General')), ...[...g.get(k)].flatMap(([b, a]) => [h('h3', { class: 'grp' }, b), ...a.map(row)])].filter(Boolean)));
  if (!g.size) $('parts').append(none(t('No parts in this list.')));
  const shown = [...g.values()].flatMap(m => [...m.values()].flat()), all2 = total(shown), buy = total(shown.filter(p => p.status === 'buy')), noPrice = shown.filter(p => !parseMoney(p.price)).length;
  $('ptop').hidden = !all2; $('ptop').textContent = all2 ? [t('Total {sum}', { sum: all2 }), buy && t('to buy {sum}', { sum: buy }), noPrice && tn('{n} part has no price', '{n} parts have no price', noPrice)].filter(Boolean).join(' · ') : '';

  const li = (k, b) => S[k].filter(inSub).reverse().map(x => h('div', { class: 'kart' }, h('button', { class: 'it', onclick: () => form(k, x) }, x.title,
    h('small', {}, [x[b], fd(x.date)].filter(Boolean).join(' · ')), tag(x), extra(k, x), who(x, k) && h('small', { class: 'by' }, who(x, k))),
  k === 'decisions' && [...notesOf(k, x.id).map(say), h('button', { class: 'notyaz', onclick: () => { form(k, x); panel?.focus(); } }, t('Write a note'))]));
  for (const [box, k, b] of [['decs', 'decisions', 'why'], ['nots', 'notes', 'text']]) { const a = li(k, b); $(box).replaceChildren(...(a.length ? a : [none(t('Nothing yet.'))])); }
}
// Drag a task card to another column with the mouse: the status changes. On touch screens the buttons on the card are used.
let drag = null;
$('kan').addEventListener('pointerdown', e => { const c = e.target.closest('.card'); if (c && e.pointerType === 'mouse' && e.button === 0 && !e.target.closest('.nx')) drag = { id: c.dataset.id, x: e.clientX, y: e.clientY, c }; });
addEventListener('pointermove', e => {
  if (!drag) return; if (!drag.g) { if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 8) return; drag.g = drag.c.cloneNode(true); drag.g.classList.add('tasinan'); drag.g.style.width = drag.c.offsetWidth + 'px'; document.body.append(drag.g); getSelection()?.removeAllRanges(); }
  drag.g.style.left = e.clientX + 8 + 'px'; drag.g.style.top = e.clientY + 8 + 'px';
  const to = document.elementFromPoint(e.clientX, e.clientY)?.closest('#kan section'); for (const x of $('kan').children) x.classList.toggle('birak', x === to);
});
const dropCard = e => {
  const d = drag; drag = null; if (!d?.g) return; d.g.remove(); for (const x of $('kan').children) x.classList.remove('birak');
  const block = x => { x.stopPropagation(); x.preventDefault(); }; addEventListener('click', block, { capture: true, once: true }); setTimeout(() => removeEventListener('click', block, true), 80); // do not open the card dialog when the drag ends
  const to = e.type === 'pointerup' && document.elementFromPoint(e.clientX, e.clientY)?.closest('#kan section')?.dataset.s, t = S.tasks.find(q => q.id === d.id);
  if (to && t && (TS[t.status] ? t.status : 'todo') !== to) quick('tasks', t, { status: to });
};
addEventListener('pointerup', dropCard); addEventListener('pointercancel', dropCard);
$('pf').append(...Object.entries(PS).map(([k, l]) => h('option', { value: k }, l)));
$('pq').oninput = $('pf').onchange = $('tf').onchange = draw;
$('csv').onclick = () => {
  // If a cell starts with =, +, -, @, keep Excel from treating it as a formula.
  const cell = c => '"' + String(c ?? '').replace(/^[=+@\-\t\r]/, "'$&").replace(/"/g, '""') + '"';
  const opts = subOpts(), a = S.parts.filter(p => sub === null || subId(p) === sub), title = sub === null ? pname : pname + ' ' + opts[sub];
  const num = v => v == null ? '' : v.toLocaleString(loc, { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false });
  const rows = [[t('Part'), t('Qty'), t('Status'), t('Sub-project'), t('Section'), t('Supplier'), t('Note'), t('Added by'), t('Code'), t('Unit price'), t('Amount'), t('Currency'), t('Link')], ...a.map(p => { const m = cost(p); return [p.name, p.qty, PS[p.status], subId(p) && opts[subId(p)], p.box, p.where, p.note, p.by, p.code, num(m?.f.v), num(m?.v), m?.c, p.url]; })];
  download(t('{name} parts list.csv', { name: fileName(title) }), new Blob(['\ufeff' + rows.map(r => r.map(cell).join(SEP)).join('\r\n')], { type: 'text/csv' }));
};
// From a drawing to the parts list: one with the same name in the same sub-project is skipped. Returns the number of parts added.
export async function addParts(list, k, note) {
  const p = pid, low = x => x.toLocaleLowerCase(loc), fresh = list.filter(n => !S.parts.some(x => subId(x) === k && low(x.name) === low(n.name))); if (!p || !fresh.length) return 0;
  event({ t: 'recs', pid: p, kind: 'parts', recs: await api('POST', `/api/projeler/${encodeURIComponent(p)}/parcalar/toplu`, { parts: fresh.map(n => ({ id: uid(), data: { name: n.name.slice(0, 300), qty: String(n.qty), status: 'buy', sub: S.subs.some(x => x.id === k) ? k : '', note } })) }) });
  return fresh.length;
}
$('tcsv').onclick = () => {
  const cell = c => '"' + String(c ?? '').replace(/^[=+@\-\t\r]/, "'$&").replace(/"/g, '""') + '"', opts = subOpts(), a = S.tasks.filter(t => sub === null || subId(t) === sub);
  const rows = [[t('Task'), t('Status'), t('Priority'), t('Due date'), t('Assignee'), t('Sub-project'), t('Checklist'), t('Note')], ...a.map(w => [w.title, TS[w.status] || TS.todo, PR[w.prio || ''], fd(w.due), whoName(w), subId(w) && opts[subId(w)], (w.checks || []).map(c => (c.done ? '[x] ' : '[ ] ') + c.t).join('\n'), w.note])];
  download(t('{name} tasks.csv', { name: fileName(sub === null ? pname : pname + ' ' + opts[sub]) }), new Blob(['\ufeff' + rows.map(r => r.map(cell).join(SEP)).join('\r\n')], { type: 'text/csv' }));
};
$('bom').onclick = () => pid && !buffer && bomForm({
  subs: subOpts(), sub: sub || '', has: (name, k) => S.parts.some(p => subId(p) === k && p.name.toLocaleLowerCase(loc) === name.toLocaleLowerCase(loc)),
  save: (p => async parts => event({ t: 'recs', pid: p, kind: 'parts', recs: await api('POST', `/api/projeler/${encodeURIComponent(p)}/parcalar/toplu`, { parts }) }))(pid),
});
