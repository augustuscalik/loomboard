// Small .xlsx reader: takes cell texts from the XML files inside the zip. No external library, the file never leaves the browser.
import { t } from './i18n.js';
const LIMIT = 40e6; // uncompressed size limit: a broken or malicious file must not freeze the tab
const kids = (e, n) => [...e.getElementsByTagNameNS('*', n)];

async function unzip(buf) {
  const v = new DataView(buf), n = buf.byteLength; let e = n - 22;
  while (e >= 0 && e > n - 65558 && v.getUint32(e, true) !== 0x06054b50) e--;
  if (e < 0 || v.getUint32(e, true) !== 0x06054b50) throw Error('not a zip');
  const files = new Map(); let p = v.getUint32(e + 16, true), left = LIMIT;
  for (let i = v.getUint16(e + 10, true); i > 0; i--) {
    if (v.getUint32(p, true) !== 0x02014b50) throw Error('corrupt zip');
    const name = new TextDecoder().decode(new Uint8Array(buf, p + 46, v.getUint16(p + 28, true)));
    files.set(name.replace(/^\//, ''), { how: v.getUint16(p + 10, true), size: v.getUint32(p + 20, true), at: v.getUint32(p + 42, true) });
    p += 46 + v.getUint16(p + 28, true) + v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
  }
  return async name => {
    const f = files.get(name); if (!f) return null;
    const raw = new Uint8Array(buf, f.at + 30 + v.getUint16(f.at + 26, true) + v.getUint16(f.at + 28, true), f.size);
    if (f.how !== 0 && f.how !== 8) throw Error('compression method');
    const s = f.how ? new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw')) : new Blob([raw]).stream(), parts = [], r = s.getReader();
    for (let c; !(c = await r.read()).done;) { left -= c.value.length; if (left < 0) { r.cancel(); throw Error('too large'); } parts.push(c.value); }
    const doc = new DOMParser().parseFromString(await new Blob(parts).text(), 'application/xml');
    if (doc.getElementsByTagName('parsererror').length) throw Error('corrupt xml'); return doc;
  };
}
const text = e => kids(e, 't').filter(t => t.parentNode.localName !== 'rPh').map(t => t.textContent).join('');
const column = r => { let n = 0; for (const c of r.match(/^[A-Z]+/)?.[0] || '') n = n * 26 + c.charCodeAt(0) - 64; return n - 1; };

// Returns [{name, rows: [[text]]}]; hidden sheets are skipped.
export async function readXlsx(buf) {
  const get = await unzip(buf), book = await get('xl/workbook.xml'), rels = await get('xl/_rels/workbook.xml.rels'); if (!book || !rels) throw Error('no workbook');
  const to = new Map(kids(rels, 'Relationship').map(r => [r.getAttribute('Id'), r.getAttribute('Target')])), shared = await get('xl/sharedStrings.xml'), strings = shared ? kids(shared, 'si').map(text) : [], out = [];
  for (const s of kids(book, 'sheet')) {
    if ((s.getAttribute('state') || 'visible') !== 'visible') continue;
    const id = [...s.attributes].find(a => a.localName === 'id' && a.name !== 'id')?.value, tg = to.get(id) || ''; if (!/worksheets\//.test(tg)) continue;
    const doc = await get(tg.startsWith('/') ? tg.slice(1) : 'xl/' + tg); if (!doc) continue;
    const rows = kids(doc, 'row').slice(0, 5000).map(r => {
      const row = []; let next = 0;
      for (const c of kids(r, 'c')) {
        const ref = c.getAttribute('r'), i = ref ? column(ref) : next, k = c.getAttribute('t'), v = kids(c, 'v')[0]?.textContent ?? ''; next = i + 1; if (i < 0 || i > 60) continue;
        // Tails like 0.30000000000000004 in numbers become what Excel shows.
        row[i] = (k === 's' ? strings[+v] ?? '' : k === 'inlineStr' ? text(c) : k === 'e' ? '' : k === 'b' ? (v === '1' ? t('yes') : t('no')) : k === 'str' || k === 'd' || v === '' || isNaN(v) ? v : String(+Number(v).toPrecision(15))).trim();
      }
      return Array.from(row, x => x ?? '');
    }).filter(r => r.some(Boolean));
    if (rows.length) out.push({ name: s.getAttribute('name') || t('Sheet'), rows });
  }
  return out;
}
