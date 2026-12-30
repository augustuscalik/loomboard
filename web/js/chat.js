import { t, loc } from './i18n.js';
import { $, h, toast, LS, today, openDlg, closeDlg } from './dom.js';
import { richText } from './richtext.js';
import { api } from './api.js';
import { form } from './records.js';

const phone = matchMedia('(max-width:759px)');
let me = null, pid = '', role = '', msgs = [], pending = [], more = false, buffer = null, load = 0, board = () => null;
let live = null, liveTimer, pics = [], pins = [], reTo = null, picker = '', want = ''; // live: the reply Claude is writing right now; pics: photos to attach to the message

export function setMe(u, openBoard) {
  me = u; board = openBoard;
  $('ask').disabled = $('dq').disabled = $('dgo').disabled = !u.claude; $('ask').checked = u.claude && LS.g('ask') === '1'; $('webl').hidden = !u.claude;
  $('askl').textContent = u.claude ? t('Ask Claude to reply') : t('Claude is off'); $('dq').placeholder = u.claude ? t('Have Claude draw: what should it draw?') : t('Claude is off');
  usage();
}
async function usage() {
  if (!me?.claude) return;
  try { const u = await api('GET', '/api/claude'); $('cuse').textContent = t('This month ${used} / ${limit}', { used: u.used.toFixed(2), limit: u.limit }); $('cuse').title = t('Everyone combined ${used} / ${limit}', { used: u.totalUsed.toFixed(2), limit: u.totalLimit }) + (u.people ? '\n' + u.people.map(p => t('{name}: ${used}', { name: p.name, used: p.used.toFixed(2) })).join('\n') : ''); } catch { /* an indicator, not essential */ }
}
export const setRole = r => { if (r !== role) { role = r; draw(); } };
const near = () => { const m = $('msgs'); return m.scrollHeight - m.scrollTop - m.clientHeight < 140; };
const bottom = () => $('msgs').scrollTop = 1e9;
const time = at => new Date(at).toLocaleString(loc, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

const EMOJI = ['👍', '✅', '❤️', '😂', '❓', '👀'], nameOf = m => m.role === 'claude' ? 'Claude' : m.author || t('Old record');
const murl = m => `/api/projeler/${encodeURIComponent(pid)}/mesajlar/${encodeURIComponent(m.id)}`;
async function react(m, emoji) { picker = ''; try { event({ t: 'msg_edit', pid, msg: await api('POST', murl(m) + '/tepki', { emoji }) }); } catch (e) { toast(e.message); draw(false); } }
async function pin(m) { try { event({ t: 'msg_edit', pid, msg: await api('POST', murl(m) + '/sabit', { on: !m.pin }) }); toast(m.pin ? t('Message unpinned.') : t('Message pinned.')); } catch (e) { toast(e.message); } }
function reply(m) { reTo = m; drawRe(); $('msg').focus(); }
function drawRe() {
  $('re').hidden = !reTo;
  $('re').replaceChildren(...(reTo ? [h('span', {}, h('b', {}, nameOf(reTo) + ': '), reTo.text.replace(/[*#`\s]+/g, ' ').slice(0, 120) || t('Photo')), h('button', { type: 'button', class: 'x', 'aria-label': t('Cancel reply'), onclick: () => { reTo = null; drawRe(); } }, '×')] : []));
}
// Jump to a message: if it is not on screen, older messages are loaded (at most 15 pages).
export async function jump(id) {
  want = id;
  for (let n = 0; n < 15 && want === id && !msgs.some(m => m.id === id) && more && !buffer; n++) await older();
  if (want !== id || buffer) return; want = '';
  const e = [...$('msgs').children].find(x => x.dataset.id === id); if (!e) return toast(t('Message not found. It may have been deleted.'));
  e.scrollIntoView({ block: 'center' }); e.classList.add('vurgu'); setTimeout(() => e.classList.remove('vurgu'), 2500);
}
function drawPins() {
  $('pins').hidden = !pins.length; if (!pins.length) return;
  const last = pins.at(-1);
  $('pins').replaceChildren(...[h('button', { title: t('Go to pinned message'), onclick: () => jump(last.id) }, h('b', {}, '📌 ' + nameOf(last) + ': '), last.text.replace(/[*#`\s]+/g, ' ').slice(0, 140) || t('Photo')),
    pins.length > 1 && h('button', { class: 'line', onclick: () => openDlg(h('h3', {}, t('Pinned messages')), h('div', { class: 'sabitler' }, pins.map(m => h('button', { onclick: () => { closeDlg(); jump(m.id); } }, h('small', {}, `${nameOf(m)} · ${time(m.at)}`), m.text.replace(/[*#`]+/g, '').slice(0, 300) || t('Photo')))),
      h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Close')))) }, t('{n} pinned', { n: pins.length }))].filter(Boolean));
}
const day = at => { const d = new Date(at), n = new Date(), y = new Date(n - 864e5); return d.toDateString() === n.toDateString() ? t('Today') : d.toDateString() === y.toDateString() ? t('Yesterday') : d.toLocaleDateString(loc, { day: 'numeric', month: 'long', year: d.getFullYear() === n.getFullYear() ? undefined : 'numeric', weekday: 'long' }); };
function bubble(m) {
  const mine = m.authorId === me.id;
  return h('div', { class: 'm' + (mine ? ' user' : '') + (m.state ? ' ' + m.state : ''), 'data-id': m.id },
    h('div', { class: 'who' }, nameOf(m), m.pin && h('span', { class: 'igne', title: t('Pinned by {name}', { name: m.pin.by }) }, ' · ' + t('pinned##message badge'))),
    m.re && h('button', { class: 'alinti', title: t('Go to the original message'), onclick: () => jump(m.re.id) }, h('b', {}, m.re.who), ' ', m.re.text),
    m.img?.length ? h('div', { class: 'fotolar' }, m.img.map(i => { const u = m.blobs?.[i] || `/api/projeler/${encodeURIComponent(m.pid || pid)}/dosyalar/${i}`; return h('a', { href: u, target: '_blank', rel: 'noopener' }, h('img', { src: u, alt: t('Photo'), loading: 'lazy' })); })) : null,
    m.text ? richText(m.text) : null,
    (m.src || []).filter(s => /^https?:\/\//.test(s.url)).map(s =>
      h('p', {}, h('a', { href: s.url, target: '_blank', rel: 'noopener noreferrer' }, s.title || s.url))),
    m.acts?.length ? h('div', { class: 'act' }, m.acts.map(a => h('div', {}, String(a)))) : null,
    Object.keys(m.react || {}).length ? h('div', { class: 'tepkiler' }, Object.entries(m.react).map(([e, w]) => h('button', { 'aria-pressed': String(w.some(x => x.id === me.id)), title: w.map(x => x.name).join(', '), 'aria-label': `${e} ${w.map(x => x.name).join(', ')}`, onclick: () => react(m, e) }, e, w.length > 1 && ' ' + w.length))) : null,
    picker === m.id ? h('div', { class: 'tepkisec', role: 'group', 'aria-label': t('Pick a reaction') }, EMOJI.map(e => h('button', { 'aria-label': t('React {emoji}', { emoji: e }), onclick: () => react(m, e) }, e))) : null,
    h('footer', {}, h('span', {}, m.state === 'wait' ? t('Sending…') : m.state === 'err' ? t('Not sent') : time(m.at) + (m.edited ? ' · ' + t('edited') : '')),
      m.state === 'err' ? h('span', {}, h('button', { onclick: () => post(m) }, t('Retry')), h('button', { onclick: () => drop(m) }, t('Discard##unsent message')))
        : !m.state ? h('span', {}, h('button', { class: 'tb', 'aria-label': t('React'), title: t('React'), 'aria-expanded': String(picker === m.id), onclick: () => { picker = picker === m.id ? '' : m.id; draw(false); } }, '☺'),
          h('button', { onclick: () => reply(m) }, t('Reply')),
          h('select', { 'aria-label': t('Save message'), onchange: e => keep(m, e.currentTarget) },
          ...[['', t('Save…')], ['notes', t('Make a note')], ['decisions', t('Make a decision')], ['tasks', t('Make a task')], ['pin', m.pin ? t('Unpin') : t('Pin')]].map(([v, l]) => h('option', { value: v }, l))),
          mine && m.role === 'user' && h('button', { onclick: () => edit(m) }, t('Edit##message')),
          (mine || role === 'owner') && h('button', { onclick: e => del(m, e.currentTarget) }, t('Delete'))) : null));
}
function edit(m) {
  const ta = h('textarea', { rows: 6, maxlength: 20000, 'aria-label': t('Message') }); ta.value = m.text;
  openDlg(h('form', { onsubmit: async e => { e.preventDefault(); const v = ta.value.trim(); if (!v) return; try { event({ t: 'msg_edit', pid, msg: await api('PUT', `/api/projeler/${encodeURIComponent(pid)}/mesajlar/${encodeURIComponent(m.id)}`, { text: v }) }); closeDlg(); } catch (x) { toast(x.message); } } },
    h('h3', {}, t('Edit message')), ta, h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Cancel')), h('button', { class: 'hot' }, t('Save')))));
  ta.focus();
}
function keep(m, el) {
  const k = el.value; el.value = ''; if (!k) return; if (k === 'pin') return pin(m);
  const t = m.text.replace(/[*#`]/g, ''), b = t.split('\n')[0].slice(0, 90), rest = t.length > b.length ? t : '';
  form(k, null, k === 'notes' ? { title: b, text: t } : k === 'decisions' ? { title: b, why: rest, date: today() } : { title: b, status: 'todo', note: rest });
}
export function draw(stick = near()) {
  if (!me) return;
  const box = $('msgs'), fromEnd = box.scrollHeight - box.scrollTop, all = [...msgs, ...pending.filter(p => p.pid === pid)];
  box.replaceChildren(...(more ? [h('button', { id: 'older', class: 'line', onclick: older }, t('Older messages'))] : []),
    ...(all.length || live ? all.flatMap((m, i) => [(!i || day(m.at) !== day(all[i - 1].at)) && h('div', { class: 'gun' }, day(m.at)), bubble(m)].filter(Boolean)) : [h('p', { class: 'none' }, buffer ? t('Loading…') : t('This chat is empty. Write the first message.'))]),
    ...(live ? [h('div', { class: 'm canli' }, h('div', { class: 'who' }, 'Claude'), live.text ? richText(live.text) : null,
      h('div', { class: 'durum' }, live.tool === 'edit_drawing' ? t('Drawing…') : live.tool === 'web_search' ? t('Searching the web…') : live.tool ? t('Saving to the board…') : live.text ? t('Writing…') : t('Thinking…')))] : []));
  if (stick) bottom(); else box.scrollTop = box.scrollHeight - fromEnd;
  drawPins();
}
const sort = () => msgs.sort((a, b) => a.at - b.at || a.seq - b.seq);
function claude(e) { // live reply: start, write, tool, end, error
  clearTimeout(liveTimer);
  if (e.state === 'end' || e.state === 'error') { live = null; usage(); if (e.state === 'error') toast(e.text); return; }
  live = { id: e.id, text: e.text ?? live?.text ?? '', tool: e.state === 'tool' ? e.tool : '' };
  liveTimer = setTimeout(() => { live = null; draw(); }, 200000); // do not hang if the end event is missed
}
function apply(e) {
  if (e.t === 'claude') return claude(e);
  if (e.t === 'msg_edit') { const i = msgs.findIndex(m => m.id === e.msg.id); if (i >= 0) msgs[i] = e.msg; pins = pins.filter(m => m.id !== e.msg.id); if (e.msg.pin) { pins.push(e.msg); pins.sort((a, b) => a.at - b.at || a.seq - b.seq); } return; }
  if (e.t === 'msg') { if (e.msg.id === live?.id) { live = null; clearTimeout(liveTimer); } pending = pending.filter(p => p.id !== e.msg.id); if (!msgs.some(m => m.id === e.msg.id)) { msgs.push(e.msg); sort(); } }
  else { msgs = msgs.filter(m => m.id !== e.id); pins = pins.filter(m => m.id !== e.id); if (reTo?.id === e.id) { reTo = null; drawRe(); } }
}
export function event(e) {
  if (e.pid !== pid) return;
  // An event that arrives while the list is loading must not be lost: hold it, apply once the list is in.
  if (buffer) buffer.push(e); else { apply(e); draw(); }
}
export async function sync(first) {
  const p = pid, n = ++load, stick = first || near(); buffer ??= [];
  try {
    const d = await api('GET', `/api/projeler/${encodeURIComponent(p)}/mesajlar`);
    if (n !== load) return;
    msgs = d.msgs; more = d.more; pins = d.pins || []; pending = pending.filter(x => !msgs.some(m => m.id === x.id));
  } catch (e) { if (n !== load) return; if (e.status !== 401) toast(e.message); }
  const b = buffer; buffer = null; b.forEach(apply); draw(stick); usage(); if (want) jump(want);
}
export function open(id, r) {
  if (id === pid) return;
  pid = id; role = r; msgs = []; pins = []; reTo = null; picker = ''; want = ''; drawRe(); more = false; buffer = []; live = null; clearPics(); draw(true);
  $('msg').value = LS.g('d-' + id); size(); sync(true);
}
export function closeChat() { pid = ''; load++; msgs = []; pins = []; reTo = null; want = ''; drawRe(); buffer = null; live = null; clearPics(); }
async function older() {
  const p = pid, n = load, f = msgs[0]; if (!f) return; if ($('older')) $('older').disabled = true;
  try {
    const d = await api('GET', `/api/projeler/${encodeURIComponent(p)}/mesajlar?at=${f.at}&seq=${f.seq}`);
    if (p !== pid || n !== load) return;
    msgs = [...d.msgs.filter(x => !msgs.some(m => m.id === x.id)), ...msgs]; more = d.more; draw(false);
  } catch (e) { toast(e.message); if ($('older')) $('older').disabled = false; }
}
async function post(m) {
  m.state = 'wait'; draw();
  try {
    const r = await api('POST', `/api/projeler/${encodeURIComponent(m.pid)}/mesajlar`, { id: m.id, text: m.text, img: m.img || [], ask: !!m.ask, web: !!m.web, board: m.board || null, re: m.re?.id || null });
    pending = pending.filter(x => x.id !== m.id); event({ t: 'msg', pid: m.pid, msg: r }); if (r.claudeErr) toast(r.claudeErr);
  } catch (e) { if (pending.includes(m)) { m.state = 'err'; draw(); toast(e.message); } }
}
const drop = m => { pending = pending.filter(x => x !== m); draw(); };
async function del(m, b) {
  if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = t('Delete it?'); return; }
  try { await api('DELETE', `/api/projeler/${encodeURIComponent(pid)}/mesajlar/${encodeURIComponent(m.id)}`); }
  catch (e) { toast(e.message); }
}
const size = () => { const m = $('msg'); m.style.height = 'auto'; m.style.height = Math.min(m.scrollHeight + 2, 160) + 'px'; };
$('msg').oninput = () => { size(); LS.s('d-' + pid, $('msg').value); };
$('msg').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !phone.matches) { e.preventDefault(); $('comp').requestSubmit(); } };
/** Sends a message. ask: have Claude reply. */
export function send(text, ask, img = [], blobs = {}, web = false) {
  if (!pid || (!text && !img.length)) return;
  const re = reTo && { id: reTo.id, who: nameOf(reTo), text: reTo.text.replace(/[*#`\s]+/g, ' ').slice(0, 140) || t('Photo') }; reTo = null; drawRe();
  const m = { id: crypto.randomUUID(), pid, text, img, blobs, ask, web, re, board: ask ? board() : null, at: Date.now(), role: 'user', authorId: me.id, author: me.name, state: 'wait' };
  pending.push(m); post(m); draw(true);
}
$('ask').onchange = () => { LS.s('ask', $('ask').checked ? '1' : ''); if (!$('ask').checked) $('web').checked = false; };
$('web').onchange = () => { if ($('web').checked) $('ask').checked = true; }; // web search is for a single message, it does not persist
$('comp').onsubmit = e => {
  e.preventDefault(); const text = $('msg').value.trim(); if ((!text && !pics.length) || !pid) return;
  if (pics.some(p => !p.id)) return toast(t('Photo is still uploading. Try again in a moment.'));
  const web = $('web').checked && me.claude;
  send(text, ($('ask').checked || web) && me.claude, pics.map(p => p.id), Object.fromEntries(pics.map(p => [p.id, p.url])), web);
  $('web').checked = false; $('ask').checked = LS.g('ask') === '1' && me.claude; pics = []; drawPics(); $('msg').value = ''; LS.s('d-' + pid, ''); size();
};

/* ---- photo: shrunk in the browser, then uploaded ---- */
function clearPics() { pics = []; drawPics(); }
function drawPics() {
  $('pics').hidden = !pics.length;
  $('pics').replaceChildren(...pics.map(p => h('figure', { class: p.id ? '' : 'wait' }, h('img', { src: p.url, alt: t('Photo to attach') }),
    h('button', { type: 'button', 'aria-label': t('Remove photo'), onclick: () => { pics = pics.filter(x => x !== p); drawPics(); } }, '×'))));
}
async function shrink(file) { // long edge at most 1600: a photo taken on a phone comes down to a few hundred KB
  if (file.type === 'image/gif') return file;
  const bmp = await createImageBitmap(file), k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
  const c = Object.assign(document.createElement('canvas'), { width: Math.round(bmp.width * k), height: Math.round(bmp.height * k) });
  c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
  return new Promise((ok, no) => c.toBlob(b => b ? ok(b) : no(new Error(t('could not be read##image'))), 'image/jpeg', .85));
}
async function addPic(file) {
  if (!pid || !file.type.startsWith('image/')) return;
  if (pics.length >= 4) return toast(t('A message can have at most 4 photos.'));
  const p = { url: '', id: '' }, at = pid; pics.push(p);
  try {
    const blob = await shrink(file); p.url = URL.createObjectURL(blob); drawPics();
    const r = await fetch(`/api/projeler/${encodeURIComponent(at)}/dosyalar`, { method: 'POST', body: blob, headers: { 'Content-Type': 'application/octet-stream' }, signal: AbortSignal.timeout(60000) });
    const d = await r.json().catch(() => null); if (!r.ok) throw new Error(typeof d?.detail === 'string' ? d.detail : t('Photo upload failed.'));
    p.id = d.id; drawPics();
  } catch (e) { pics = pics.filter(x => x !== p); drawPics(); toast(e.name === 'Error' ? e.message : t('Photo upload failed.')); }
}
$('clip').onclick = () => $('file').click();
$('file').onchange = e => { [...e.target.files].forEach(addPic); e.target.value = ''; };
$('msg').addEventListener('paste', e => { const f = [...e.clipboardData.files].filter(x => x.type.startsWith('image/')); if (f.length) { e.preventDefault(); f.forEach(addPic); } });
$('ask2').onsubmit = e => {
  e.preventDefault(); const q = $('dq').value.trim(); if (!q || !me?.claude) return;
  send(t('Drawing: {text}', { text: q }), true); $('dq').value = ''; toast(t('Sent to Claude. The reply will appear in the chat, the drawing here.'));
};
