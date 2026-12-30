// BOM (bill of materials) import: Excel file, CSV or paste from Excel.
import { $, h, toast, openDlg, closeDlg, uid } from './dom.js';
import { readXlsx } from './xlsx.js';
import { PS } from './status.js';
import { t, tn, loc } from './i18n.js';

const FIELDS = { '': t('Ignore##column'), name: t('Part'), qty: t('Qty'), status: t('Status'), box: t('Section'), where: t('Supplier'), code: t('Code'), price: t('Unit price'), url: t('Link'), note: t('Note') };
const low = x => String(x).toLocaleLowerCase('tr').replace(/i̇/g, 'i').trim(); // 'tr' on purpose: the patterns below match the ı/i pair accordingly
// A header that fits no pattern is that field if it matches the field name in the selected language (this app's own CSV).
const byLabel = x => Object.keys(FIELDS).find(k => k && low(FIELDS[k]) === low(x)) || '';
// Order matters: exact-match headers first. Because of the "ı/i" difference English names are matched in both spellings.
const GUESS = [
  ['qty', /^(adet|miktar|qty|quant[iı]ty|quantity per pcb|count|say[ıi]|adet \/ miktar)\b/], ['status', /^(durum|status)$/], ['box', /^(bölüm|bolum|grup|group|section|sect[ıi]on)$/],
  ['price', /^(fiyat|birim fiyat[ıi]?|fiyat[ıi]|price|un[ıi]t pr[ıi]ce|un[ıi]t cost|birim maliyet)\b/], ['url', /^(link|url|bağlant[ıi]|datasheet|ürün sayfas[ıi]|product (link|url|page))$/], ['code', /^(mpn|manufacturer part.*|mfr\.? ?(part|p\/?n).*|part ?number|üretici kodu|parça kodu|kod|kodu)$/],
  ['where', /^(nereden|firma|tedarikçi|tedarikci|sat[ıi]c[ıi]|suppl[ıi]er|vendor|mağaza)/], ['name', /^(parça|parca|parça ad[ıi]|malzeme|ürün|ad[ıi]?|isim|ürün ad[ıi]|malzeme ad[ıi]|name|part|part name|component|value|değer|comment)$/],
  ['note', /^(not|note|notes|açıklama|aciklama|descr[ıi]pt[ıi]on|ref|refs|reference|references|des[ıi]gnators?|footpr[ıi]nt|package|k[ıi]l[ıi]f|mpn|manufacturer part.*|part ?number|üretici kodu|(lcsc|jlcpcb|mouser|d[ıi]g[ıi]key|stok|ürün|parça|sipariş|tedarikçi).*(kod|no|part|pn|sku|#).*|sku|kod|kodu|lcsc)$/],
];
const STATUS = { buy: /^(al[ıi]nacak|yok|buy)/, ordered: /^(s[ıi]par[ıi][şs]|ordered)/, have: /^(elde|var|have|stok)/, fitted: /^(tak[ıi]l[ıi]|fitted)/ };

export function parse(text) {
  text = text.replace(/^\ufeff/, '').replace(/^sep=.\r?\n/i, ''); const first = text.split('\n').find(l => l.trim()) || '';
  const sep = ['\t', ';', ','].map(c => [c, first.split(c).length]).sort((a, b) => b[1] - a[1])[0]; const d = first.includes('\t') || sep[1] < 2 ? '\t' : sep[0];
  const rows = []; let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += c; i++; } else q = false; } else cell += c; }
    else if (c === '"' && !cell) q = true; else if (c === d) { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell); rows.push(row); row = []; cell = ''; } else if (c !== '\r') cell += c;
  }
  row.push(cell); rows.push(row);
  return even(rows.map(x => x.map(c => c.trim())).filter(x => x.some(Boolean)));
}
const even = r => { const w = r.reduce((m, x) => Math.max(m, x.length), 0); return r.map(x => [...x, ...Array(w - x.length).fill('')]); };
// Skip rows above the header such as company name or date.
const trimTop = r => { const i = r.slice(0, 20).findIndex(x => { const g = guess(x); return g.includes('name') && g.filter(Boolean).length > 1; }); return i > 0 ? r.slice(i) : r; };
const SHOP = /lcsc|jlcpcb|mouser|digi-?key/i, SHOPS = { lcsc: 'LCSC', jlcpcb: 'JLCPCB', mouser: 'Mouser', digikey: 'DigiKey' };
const shopIn = head => { const m = head.join(' ').match(SHOP); return m ? SHOPS[m[0].toLowerCase().replace('-', '')] : ''; };
export function guess(head) {
  const got = head.map(c => GUESS.find(([, r]) => r.test(low(c)))?.[0] || byLabel(c)), seen = new Set();
  // If the same field appears twice (like Value and Comment) the first wins, the rest go to the note.
  return got.map(f => { if (!f || f === 'note') return f; if (seen.has(f)) return f === 'name' ? 'note' : ''; seen.add(f); return f; });
}
export function build(rows, map, heads) {
  return rows.map(r => {
    const o = { name: '', qty: '', status: 'buy', box: '', where: '', note: '', code: '', price: '', url: '' }, notes = [];
    map.forEach((f, i) => { const v = r[i]; if (!f || !v) return; if (f === 'note') notes.push(heads?.[i] && !/^(not|note|notes|açıklama|description)$/.test(low(heads[i])) && low(heads[i]) !== low(FIELDS.note) ? `${heads[i]}: ${v}` : v); else if (f === 'status') o.status = Object.keys(STATUS).find(k => STATUS[k].test(low(v))) || Object.keys(PS).find(k => low(PS[k]) === low(v)) || 'buy'; else if (f === 'url') { if (/^https?:\/\/\S+$/.test(v) && v.length <= 1000) o.url = v; else notes.push(v); } else o[f] = v.slice(0, 300); });
    o.note = notes.join('\n').slice(0, 20000); return o;
  }).filter(o => o.name);
}

export function bomForm({ subs, sub, has, save }) {
  const area = h('textarea', { rows: 4, placeholder: t('or copy cells from Excel and paste them here'), 'aria-label': t('BOM text') }), file = h('input', { type: 'file', accept: '.xlsx,.xlsm,.csv,.tsv,.txt' });
  const target = h('select', {}, Object.entries(subs).map(([k, l]) => h('option', { value: k }, l))); target.value = sub;
  const head = h('input', { type: 'checkbox' }), skip = h('input', { type: 'checkbox' }), table = h('div', { class: 'bomt', hidden: true }), info = h('p', { class: 'none' }), ok = h('button', { class: 'hot', disabled: true }, t('Add'));
  const sheet = h('select'), sheetBox = h('label', { hidden: true }, t('Sheet'), sheet), firm = h('input', { maxlength: 300, placeholder: t('optional') }), state = h('select', {}, Object.entries(PS).map(([k, l]) => h('option', { value: k }, l))); let sheets = [];
  skip.checked = true; let rows = [], map = [], sent = null;
  const parts = () => { let a = build(head.checked ? rows.slice(1) : rows, map, head.checked && rows[0]).map(o => ({ ...o, where: o.where || firm.value.trim(), status: map.includes('status') ? o.status : state.value })); const all = a.length; if (skip.checked) a = a.filter(p => !has(p.name, target.value)); return [a, all - a.length]; };
  const stat = () => {
    sent = null; const [a, n] = parts(); ok.disabled = !a.length || a.length > 1000; ok.textContent = a.length ? tn('Add {n} part', 'Add {n} parts', a.length) : t('Add');
    info.textContent = !rows.length ? '' : !map.includes('name') ? t('Choose which column holds the part name.') : a.length > 1000 ? t('You can add at most 1000 parts at a time.') : n ? tn('{n} part is already in the list and will be skipped.', '{n} parts are already in the list and will be skipped.', n) : '';
  };
  const show = () => {
    table.hidden = !rows.length; const body = head.checked ? rows.slice(1) : rows;
    table.replaceChildren(h('table', {}, h('tr', {}, map.map((f, i) => { const s = h('select', { 'aria-label': t('Column {n}', { n: i + 1 }), onchange: e => { map[i] = e.currentTarget.value; stat(); } }, Object.entries(FIELDS).map(([k, l]) => h('option', { value: k }, l))); s.value = f; return h('th', {}, s, head.checked && h('div', {}, rows[0][i])); })),
      body.slice(0, 8).map(r => h('tr', {}, r.map(c => h('td', {}, c)))))); stat();
  };
  const read = given => { rows = trimTop(even(given || parse(area.value))); firm.value = shopIn(rows[0] || []); const g = guess(rows[0] || []); head.checked = g.includes('name') || g.filter(Boolean).length > 1; map = head.checked ? g : (rows[0] || []).map((_, i) => ['name', 'qty', 'note'][i] || ''); show(); };
  area.oninput = () => { sheetBox.hidden = true; read(); }; firm.oninput = state.onchange = stat;
  const useSheet = () => { const r = sheets[sheet.value].rows; area.value = r.map(x => x.map(c => /[\t\n"]/.test(c) ? '"' + c.replaceAll('"', '""') + '"' : c).join('\t')).join('\n'); read(r); };
  sheet.onchange = useSheet; head.onchange = show; target.onchange = skip.onchange = stat;
  file.onchange = async () => {
    const f = file.files[0]; if (!f) return; if (f.size > 1e7) return toast(t('The file is too large.')); const b = await f.arrayBuffer(), sig = new Uint8Array(b); sheetBox.hidden = true;
    if (sig[0] === 0x50 && sig[1] === 0x4b) {
      try { sheets = await readXlsx(b); } catch { return toast(t('This Excel file could not be read. Save it again in Excel, or copy and paste the cells.')); }
      if (!sheets.length) return toast(t('The file has no sheets with data.'));
      sheet.replaceChildren(...sheets.map((x, i) => h('option', { value: i }, x.name))); sheetBox.hidden = sheets.length < 2; return useSheet();
    }
    if (sig[0] === 0xd0 && sig[1] === 0xcf) return toast(t('Old .xls and password-protected files cannot be read. Save the file as .xlsx in Excel.'));
    try { area.value = new TextDecoder('utf-8', { fatal: true }).decode(b); } catch { area.value = new TextDecoder(loc === 'tr' ? 'windows-1254' : 'windows-1252').decode(b); } read();
  };
  $('dlg').classList.add('genis'); $('dlg').addEventListener('close', () => $('dlg').classList.remove('genis'), { once: true });
  openDlg(h('form', {
    onsubmit: async e => {
      e.preventDefault(); if (ok.disabled) return; ok.disabled = true;
      sent ??= parts()[0].map(data => ({ id: uid(), data: { ...data, sub: target.value } })); // a retry sends the same ids, so no duplicate records
      try { await save(sent); closeDlg(); toast(tn('{n} part added.', '{n} parts added.', sent.length)); } catch (x) { toast(x.message); ok.disabled = false; }
    },
  }, h('h3', {}, t('Add a BOM list')), h('label', {}, t('Excel (.xlsx) or CSV file'), file), area, sheetBox,
  h('div', { class: 'uclu' }, h('label', {}, t('Sub-project'), target), h('label', {}, t('Supplier (for all)'), firm), h('label', {}, t('Status (for all)'), state)), table,
  h('label', { class: 'ck' }, head, t('First row is a header')), h('label', { class: 'ck' }, skip, t('Skip parts already in the list')), info,
  h('div', { class: 'end' }, h('button', { type: 'button', class: 'line', onclick: closeDlg }, t('Cancel')), ok)));
}
