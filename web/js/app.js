import { t, loc, picker } from './i18n.js';
import { $, h, toast, LS, openDlg, closeDlg, download, fileName } from './dom.js';
import { api, live, setLogout } from './api.js';
import * as chat from './chat.js';
import * as records from './records.js';
import * as drawing from './drawing.js';
import { History } from './history.js';
import { DS, tone } from './status.js';
import * as notify from './notify.js';

const ERR = {
  izin: t('This Google account is not on the access list. Try the right account or ask the admin to add it.'),
  durum: t('Sign-in was interrupted or expired. Try again.'), eposta: t('Google reports this email as unverified.'),
  google: t('Google sign-in could not be verified. Try again.'), vazgecildi: t('Sign-in was not completed.'), ayar: '',
};
let me = null, projects = [], pid = '', stop = null, first = true, buffer = null, load = 0;
const cur = () => projects.find(p => p.id === pid);
const roleOf = p => p?.members.find(m => m.id === me.id)?.role || '';

/* ---- sign-in ---- */
async function loginView() {
  stop?.(); stop = null; me = null; if ($('dlg').open) closeDlg();
  $('app').hidden = true; $('giris').hidden = false;
  const q = new URLSearchParams(location.search).get('hata'); if (location.search) history.replaceState(null, '', '/');
  const s = await fetch('/api/ayar').then(r => r.json()).catch(() => null);
  $('google').hidden = !s?.google;
  $('girismsg').textContent = !s ? t('Cannot reach the server. Reload the page.') : !s.google ? t('Google sign-in is not set up yet.') : ERR[q] || t('Sign in to continue.');
}
setLogout(() => { if (me) loginView(); });
$('out').onclick = async () => { try { await drawing.flush(); await notify.forget(); await api('POST', '/auth/cikis'); location.replace('/'); } catch (e) { toast(e.message); } };

/* ---- project list ---- */
function when(p) {
  if (p.archived) return t('archived'); if (!p.lastAt) return '';
  const d = new Date(p.lastAt);
  return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString(loc, { day: '2-digit', month: '2-digit' });
}
const unread = p => p.lastAt > (p.readAt || 0);
// If the chat is on screen, count it as seen; the person's other devices are told too.
function seen() {
  const p = cur(); if (!p || !unread(p) || document.hidden || !$('chat').offsetParent) return;
  p.readAt = p.lastAt; rail(); api('POST', `/api/projeler/${encodeURIComponent(p.id)}/okundu`).catch(() => {});
}
document.addEventListener('visibilitychange', seen);
function rail() {
  const s = [...projects].sort((a, b) => a.archived - b.archived || b.lastAt - a.lastAt), p = cur();
  $('plist').replaceChildren(...s.flatMap(p => [h('button', { 'aria-current': String(p.id === pid && !records.subNow()), onclick: () => { open(p.id); records.setSub(null); } },
    h('b', {}, h('span', {}, unread(p) && h('i', { class: 'yeni', role: 'img', 'aria-label': t('Unread messages') }), p.name), h('time', {}, when(p))), h('span', {}, p.last || p.desc),
    h('span', { class: 'drm' }, h('i', { class: 'rozet', 'data-d': tone(p.status) }, DS[p.status]), p.tasks.total ? ' ' + t('{done}/{total} tasks done', { done: p.tasks.done, total: p.tasks.total }) : '')),
  ...(p.archived ? [] : p.subs.map(x => h('button', { class: 'alt', 'aria-current': String(p.id === pid && records.subNow() === x.id), title: DS[x.status], onclick: () => { open(p.id); records.setSub(x.id); if (!['tasks', 'parts', 'log'].includes(shown())) tab('tasks'); } },
    h('i', { class: 'nokta', 'data-d': tone(x.status) }), h('span', {}, x.name), h('small', {}, x.total ? `${x.done}/${x.total}` : DS[x.status]))))]));
  $('main').hidden = !p; $('empty').hidden = !!p; $('empty').textContent = projects.length ? t('Pick a project on the left or start a new one.') : t('No projects yet. Start your first one with "+ New" on the left.');
  const n = projects.filter(unread).length; document.title = (n ? `(${n}) ` : '') + 'Loomboard';
  if (p) {
    if (!$('pname').dataset.ed) $('pname').textContent = p.name; if (!$('pdesc').dataset.ed) { $('pdesc').textContent = p.desc || t('Add a description'); }
    $('pstat').value = p.status; $('pstat').dataset.d = tone(p.status);
  }
}
/* click the name or description to edit; status from the list */
$('pstat').append(...Object.entries(DS).map(([k, l]) => h('option', { value: k }, l)));
let changes = Promise.resolve(); // back-to-back changes go in order, each uses the latest version
const change = (id, o) => changes = changes.then(() => changeNow(id, o));
async function changeNow(id, o) {
  const p = projects.find(x => x.id === id); if (!p) return;
  try { put(await api('PUT', '/api/projeler/' + encodeURIComponent(id), { name: p.name, desc: p.desc, rules: p.rules, archived: p.archived, version: p.version, ...o })); }
  catch (e) { toast(e.message); rail(); if (e.status === 409) sync(); }
}
$('pstat').onchange = e => change(pid, { status: e.currentTarget.value });
function editable(el, key, max, label) {
  el.tabIndex = 0; el.setAttribute('role', 'button'); el.title = t('Click to edit');
  const start = () => {
    if (el.dataset.ed || !cur()) return; const id = pid, old = cur()[key], i = h('input', { value: old, maxlength: max, 'aria-label': label }); el.dataset.ed = 1; el.replaceChildren(i); i.focus(); i.select();
    const end = keep => { if (!el.dataset.ed) return; delete el.dataset.ed; const v = i.value.trim(); rail(); if (keep && v !== old && (v || key !== 'name')) change(id, { [key]: v }); };
    i.onblur = () => end(true); i.onkeydown = e => { e.stopPropagation(); if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); };
  };
  el.onclick = start; el.onkeydown = e => { if (e.key === 'Enter' && e.target === el) { e.preventDefault(); start(); } };
}
editable($('pname'), 'name', 120, t('Project name')); editable($('pdesc'), 'desc', 300, t('Project description'));
records.on({ boards: drawing.list, openBoard: id => { tab('draw'); drawing.openBoard(id); }, sub: () => rail(), subs: () => drawing.options(), me: () => me?.id, owner: () => roleOf(cur()) === 'owner', members: () => cur()?.members || [] });
const log = new History($('gliste'));
function open(id) {
  pid = id; LS.s('pid', id); $('app').dataset.view = 'project'; rail(); tab();
  chat.open(id, roleOf(cur())); records.open(id, cur().name); drawing.open(id); seen();
}
const wide = matchMedia('(min-width:1180px)'), TABS = ['tasks', 'parts', 'log', 'draw', 'gecmis'];
let curTab = LS.g('tab') || 'chat';
const shown = () => wide.matches && curTab === 'chat' ? 'draw' : curTab;
function tab(t) {
  if (t) { curTab = t; LS.s('tab', t); }
  const w = shown();
  for (const b of $('tabs').children) b.setAttribute('aria-selected', b.dataset.t === w);
  $('chat').hidden = !wide.matches && w !== 'chat'; $('work').hidden = w === 'chat';
  for (const k of TABS) $('p-' + k).hidden = k !== w;
  $('subs').hidden = w === 'draw' || w === 'gecmis';
  if (w === 'gecmis' && pid) log.open(`/api/projeler/${encodeURIComponent(pid)}/gecmis`); else log.close();
  if (w === 'draw') drawing.shown();
  if (!$('chat').hidden) chat.draw(true);
  seen();
}
wide.onchange = () => tab();
$('tabs').onclick = e => { const b = e.target.closest('button'); if (b) tab(b.dataset.t); };
function leave(id, deleted) {
  projects = projects.filter(p => p.id !== id);
  if (id === pid) { pid = ''; LS.s('pid', ''); chat.closeChat(); records.close(); drawing.close(); log.close(); $('app').dataset.view = 'list'; if ($('dlg').open) closeDlg(); toast(deleted ? t('Project deleted.') : t('You no longer have access to this project.')); }
  rail();
}
function put(p) {
  // readAt is per person: it is not in the event the server sends to everyone, the local one is kept.
  const i = projects.findIndex(x => x.id === p.id); p.readAt ??= projects[i]?.readAt ?? 0; if (i < 0) projects.push(p); else projects[i] = p;
  rail(); if (p.id === pid) { chat.setRole(roleOf(p)); records.people(); seen(); }
}
function apply(e) {
  if (e.t === 'project') put(e.project); else if (e.t === 'project_gone') leave(e.id, e.deleted);
  else if (e.t === 'read') { const p = projects.find(x => x.id === e.pid); if (p && e.readAt > (p.readAt || 0)) { p.readAt = e.readAt; rail(); } }
}
async function sync() {
  const n = ++load; buffer ??= [];
  try {
    const list = await api('GET', '/api/projeler'); if (n !== load) return;
    projects = list;
  } catch (e) { if (n !== load) return; if (e.status !== 401) toast(e.message); }
  const b = buffer; buffer = null; b.forEach(apply);
  if (!me) return;
  if (pid && !cur()) leave(pid); else if (pid) { chat.setRole(roleOf(cur())); chat.sync(); records.sync(); drawing.sync(); }
  if (first && projects.length) {
    first = false; const saved = LS.g('pid'), p = projects.find(x => x.id === saved);
    if (p || !matchMedia('(max-width:759px)').matches) open((p || [...projects].sort((a, b) => b.lastAt - a.lastAt)[0]).id);
  }
  rail();
}
function onEvent(e) {
  if (e.pid === pid || e.project?.id === pid) log.bump();
  if (e.t === 'hazir') sync(); else if (e.t.startsWith('msg') || e.t === 'claude') chat.event(e); else if (e.t.startsWith('rec')) records.event(e);
  else if (e.t === 'board' || e.t === 'board_del' || e.t === 'els') drawing.event(e); else if (e.t === 'sym' || e.t === 'sym_del') drawing.symEvent(e);
  else if (buffer) buffer.push(e); else apply(e);
}
$('back').onclick = () => $('app').dataset.view = 'list';

/* ---- dialogs ---- */
const field = (label, el) => h('label', {}, label, el);
const end = (...b) => h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Close')), ...b.filter(Boolean));
const run = f => async e => {
  e?.preventDefault(); const b = e?.submitter || e?.currentTarget; if (b) b.disabled = true;
  try { await f(e); } catch (x) { if (x.status !== 401) toast(x.message); } finally { if (b) b.disabled = false; }
};
async function projectForm(p) {
  const owner = roleOf(p) === 'owner', name = h('input', { value: p?.name ?? '', maxlength: 120, required: true }), desc = h('input', { value: p?.desc ?? '', maxlength: 300 }),
    rules = h('textarea', { rows: 4, maxlength: 8000, value: p?.rules ?? '' }), arch = h('input', { type: 'checkbox' });
  arch.checked = !!p?.archived;
  const list = h('div'), form = h('form', {
    onsubmit: run(async () => {
      const body = { name: name.value, desc: desc.value, rules: rules.value };
      const r = p ? await api('PUT', '/api/projeler/' + encodeURIComponent(p.id), { ...body, archived: arch.checked, version: p.version }) : await api('POST', '/api/projeler', body);
      put(r); closeDlg(); if (!p) open(r.id);
    }),
  }, h('h3', {}, p ? t('Project') : t('New project')), field(t('Project name'), name), field(t('Short description'), desc), field(t('What should Claude follow in this project?'), rules),
    owner && h('label', { class: 'ck' }, arch, t('Move to archive')), p && h('h4', {}, t('Members')), p && list,
    owner && p.archived && h('button', { type: 'button', class: 'kir sola', onclick: e => {
      const b = e.currentTarget; if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = t('Chat, records and drawings cannot be recovered. Press again to delete'); return; }
      run(async () => { await api('DELETE', '/api/projeler/' + encodeURIComponent(p.id)); leave(p.id, true); rail(); })(e);
    } }, t('Delete project permanently')), end(p && h('button', { type: 'button', class: 'line', onclick: run(async () => {
      await drawing.flush();
      download(t('{name} backup.json', { name: fileName(p.name) }), new Blob([JSON.stringify(await api('GET', `/api/projeler/${encodeURIComponent(p.id)}/yedek`), null, 1)], { type: 'application/json' }));
    }) }, t('Download backup')), h('button', { class: 'hot' }, t('Save'))));
  openDlg(form); if (!p) return;
  let all = [];
  const url = u => `/api/projeler/${encodeURIComponent(p.id)}/uyeler/${u}`;
  const members = ms => {
    const others = owner ? all.filter(a => !ms.some(m => m.id === a.id)) : [];
    const change = (method, id) => run(async () => { const r = await api(method, url(id)); put(r); members(r.members); });
    list.replaceChildren(...ms.map(m => h('div', { class: 'per' }, h('div', {}, m.name, m.role === 'owner' && h('small', {}, t('Project owner'))),
      owner && m.role !== 'owner' && h('button', { type: 'button', onclick: change('DELETE', m.id) }, t('Remove')))),
      ...others.map(a => h('div', { class: 'per' }, h('div', {}, a.name, h('small', {}, t('Not a member'))), h('button', { type: 'button', onclick: change('PUT', a.id) }, t('Add')))));
  };
  members(p.members);
  if (owner) run(async () => { all = await api('GET', '/api/kisiler'); members(cur()?.members || p.members); })();
}
/* ---- search (Ctrl+K): projects, messages, records, drawings ---- */
const KIND = { tasks: t('Task'), parts: t('Part'), decisions: t('Decision'), notes: t('Note'), boards: t('Drawing'), msg: t('Message'), proje: t('Project') }, TABOF = { tasks: 'tasks', parts: 'parts', decisions: 'log', notes: 'log' };
function go(r) {
  closeDlg(); if (!projects.some(p => p.id === r.pid)) return; open(r.pid); records.setSub(null);
  if (r.t === 'msg') { if (!wide.matches) tab('chat'); chat.jump(r.id); }
  else if (r.t === 'boards') { tab('draw'); drawing.openBoard(r.id, r.el); }
  else if (r.t !== 'proje') { tab(TABOF[r.t]); records.show(r.t, r.id); }
}
function searchForm() {
  if (!me) return; const q = h('input', { type: 'search', maxlength: 80, placeholder: t('Project, message, task, part, decision, note, drawing…'), 'aria-label': t('Search'), autocomplete: 'off' }), box = h('div', { class: 'bulunan', role: 'listbox' });
  const low = t => String(t).toLocaleLowerCase(loc); let n = 0, timer, rows = [], hi = 0;
  const paint = () => { box.replaceChildren(...(rows.length ? rows.map((r, i) => h('button', { type: 'button', role: 'option', 'aria-selected': String(i === hi), onclick: () => go(r) },
    h('small', {}, [KIND[r.t], r.t !== 'proje' && projects.find(p => p.id === r.pid)?.name, r.t === 'msg' && new Date(r.at).toLocaleDateString(loc)].filter(Boolean).join(' · ')), h('b', {}, r.title), r.text && h('span', {}, r.text))) : [h('p', { class: 'none' }, q.value.trim().length < 2 ? t('Start typing. At least two letters.') : t('Nothing found.'))])); box.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' }); };
  const local = () => { const t = low(q.value.trim()); return projects.filter(p => !t || low(p.name).includes(t)).sort((a, b) => a.archived - b.archived || b.lastAt - a.lastAt).map(p => ({ pid: p.id, t: 'proje', title: p.name, text: p.desc })); };
  const find = async () => {
    const t = q.value.trim(), k = ++n; rows = local(); hi = 0; paint(); if (t.length < 2) return;
    try { const d = await api('GET', '/api/ara?q=' + encodeURIComponent(t)); if (k === n) { rows = [...local(), ...d]; paint(); } } catch (e) { if (k === n) toast(e.message); }
  };
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(find, 200); };
  q.onkeydown = e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (rows.length) { hi = (hi + (e.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length; paint(); } } else if (e.key === 'Enter') { e.preventDefault(); if (rows[hi]) go(rows[hi]); } };
  openDlg(h('h3', {}, t('Search')), q, box, end()); rows = local(); paint(); q.focus();
}
$('find').onclick = searchForm;
const KEYS = [[t('Everywhere'), [['Ctrl+K', t('Search: project, message, task, part, drawing')], ['?', t('This window')], ['Enter', t('Send message (Shift+Enter: new line)')]]],
  [t('In a drawing'), [[t('Drag'), t('On empty space: pan · from a pin: draw a wire')], [t('Shift+drag'), t('Select an area')], [t('Shift+click'), t('Add to or remove from selection')], ['Ctrl+A', t('Select all')], ['Ctrl+C / X / V', t('Copy, cut, paste (into another drawing too)')], ['Ctrl+D', t('Duplicate')],
    ['Ctrl+Z / Ctrl+Y', t('Undo, redo')], ['Ctrl+F', t('Find in drawing')], ['R / F', t('Rotate, mirror')], [t('Arrow keys'), t('Move selection')], ['Delete', t('Delete')], [t('D B Y G P O W##wire color shortcut keys'), t('Wire color (A: automatic)')], [t('Double-click'), t('Edit text')], [t('Right-click'), t('Menu')], ['Esc', t('Deselect')]]]];
function keysForm() { openDlg(h('h3', {}, t('Keyboard shortcuts')), ...KEYS.flatMap(([t, rows]) => [h('h4', {}, t), h('dl', { class: 'tuslar' }, rows.flatMap(([k, l]) => [h('dt', {}, h('kbd', {}, k)), h('dd', {}, l)]))]), end()); }
$('keys').onclick = keysForm;
document.addEventListener('keydown', e => { if (e.key === '?' && me && !$('dlg').open && !e.ctrlKey && !e.metaKey && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); keysForm(); } });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); searchForm(); } });
$('newp').onclick = () => projectForm(); $('pset').onclick = () => cur() && projectForm(cur());

$('people').onclick = run(async () => {
  const list = h('div'), name = h('input', { maxlength: 120, required: true }), email = h('input', { type: 'email', maxlength: 254, required: true });
  const show = rows => list.replaceChildren(...rows.map(u => h('div', { class: 'per' },
    h('div', {}, u.admin ? t('{name} (admin)', { name: u.name }) : u.name, h('small', {}, u.seen ? u.email : t('{email} · has not signed in yet', { email: u.email }))),
    u.id !== me.id && h('button', {
      type: 'button', onclick: e => {
        const b = e.currentTarget; if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = t('Are you sure?'); return; }
        run(async () => show(await api('DELETE', '/api/izinler/' + u.id)))(e);
      },
    }, t('Remove')))));
  show(await api('GET', '/api/izinler'));
  openDlg(h('form', { onsubmit: run(async () => { show(await api('POST', '/api/izinler', { name: name.value, email: email.value })); name.value = email.value = ''; }) },
    h('h3', {}, t('People allowed to sign in')), list, h('h4', {}, t('Add a person')), field(t('Name'), name), field(t('Google email'), email), end(h('button', { type: 'button', class: 'line', onclick: () => { const b = h('div'), g = new History(b); g.open('/api/gecmis'); openDlg(h('h3', {}, t('Sign-in log')), b, end()); } }, t('Sign-in log')), h('button', { class: 'hot' }, t('Add')))));
});

/* ---- start ---- */
// If we came from a notification or a shortcut, that project opens.
for (const i of ['giris', 'kilit', 'who']) $(i).append(picker());
{ const [a, b] = t('Get a key at {site}.').split('{site}'); $('kilitnot').replaceChildren(a, h('b', {}, 'console.anthropic.com'), b ?? ''); }
const want = new URLSearchParams(location.search).get('p'); if (want) { LS.s('pid', want); history.replaceState(null, '', '/'); }
function goTo(id) { if (id && projects.some(p => p.id === id)) { open(id); if (!wide.matches) tab('chat'); } }
const cfg = await fetch('/api/ayar', { signal: AbortSignal.timeout(15000) }).then(x => x.json()).catch(() => null);
const r = cfg && cfg.claude !== 'ok' ? null : await fetch('/api/ben', { signal: AbortSignal.timeout(15000) }).catch(() => null);
if (cfg && cfg.claude !== 'ok') { // Claude API key missing or invalid: the app does not open
  $('kilit').hidden = false; $('kilitmsg').textContent = cfg.kilit;
  setInterval(() => fetch('/api/ayar').then(x => x.json()).then(s => s.claude === 'ok' && location.reload()).catch(() => {}), 20000);
} else if (!r || r.status >= 500) { // server unreachable: waiting screen, not the sign-in screen
  $('yok').hidden = false; const again = () => location.reload();
  $('yine').onclick = again; addEventListener('online', again); setInterval(() => fetch('/api/saglik').then(x => x.ok && again()).catch(() => {}), 15000);
} else if (!r.ok) loginView();
else {
  me = await r.json(); chat.setMe(me, () => drawing.current());
  $('myname').textContent = me.name; $('people').hidden = !me.admin; $('app').hidden = false;
  notify.start(goTo);
  stop = live(onEvent, ok => { $('stat').textContent = ok ? t('Live connection is on') : t('Connection lost, reconnecting…'); $('stat').classList.toggle('off', !ok); });
}
