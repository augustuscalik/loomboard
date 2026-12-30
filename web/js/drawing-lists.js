// Lists derived from a drawing: wire list, cutting summary, pin table, check, part count. Nothing to do with the screen.
//   B: { items, wires }   pins(it): [{ n }]   name(it): the item's display name   color(k): the color's name
import { t, loc } from './i18n.js';

const POWER = new Set(['v12', 'v5', 'v33', 'gnd', 'tp']);
const UNCOUNTED = new Set(['node', 'zone', 'note', 'pen', ...POWER]);

// "120", "1,2 m", "1.2 m", "350 mm", "2 metre", "2 meters" -> centimeters; null if unreadable
export function parseLength(t) {
  const m = String(t ?? '').trim().toLowerCase().match(/^(\d+(?:[.,]\d+)?)\s*(mm|cm|m|metres?|meters?|mt)?$/); if (!m) return null;
  const v = parseFloat(m[1].replace(',', '.')); return m[2] === 'mm' ? v / 10 : m[2] && m[2] !== 'cm' ? v * 100 : v;
}
export const fmtLength = cm => cm >= 100 ? (cm / 100).toLocaleString(loc, { maximumFractionDigits: 2 }) + ' m' : cm.toLocaleString(loc, { maximumFractionDigits: 1 }) + ' cm';
export const fmtGauge = g => !g ? '' : /[a-zA-Z²]/.test(g) ? g : g + ' mm²';

export function analyze(B, { pins, name, color }) {
  const item = new Map(B.items.map(i => [i.id, i])), isNode = id => item.get(id)?.type === 'node';
  const nodes = B.items.filter(i => i.type === 'node'), spliceName = new Map(nodes.map((n, i) => [n.id, t('Splice {n}', { n: i + 1 })]));
  const txt = e => isNode(e.i) ? spliceName.get(e.i) : `${name(item.get(e.i))} · ${e.p}`, key = e => isNode(e.i) ? e.i : e.i + '\n' + e.p;
  // nets: wires meeting at junctions or on the same pin are electrically one
  const net = new Map(); let n = 0;
  for (const w of B.wires) {
    if (net.has(w.id)) continue; const ids = new Set([w.id]), keys = new Set([key(w.a), key(w.b)]); let size;
    do { size = ids.size; for (const x of B.wires) if (!ids.has(x.id) && (keys.has(key(x.a)) || keys.has(key(x.b)))) { ids.add(x.id); keys.add(key(x.a)); keys.add(key(x.b)); } } while (ids.size > size);
    const ends = B.wires.filter(x => ids.has(x.id)).flatMap(x => [x.a, x.b]).filter(e => !isNode(e.i)), uniq = [...new Map(ends.map(e => [key(e), e])).values()];
    n++; for (const id of ids) net.set(id, { n, ends: uniq });
  }
  const rows = B.wires.filter(w => item.has(w.a.i) && item.has(w.b.i)).map((w, i) => ({ id: w.id, no: i + 1, a: txt(w.a), b: txt(w.b), ai: w.a.i, bi: w.b.i, color: color(w.color), gauge: fmtGauge(w.gauge), len: w.len || '', cm: parseLength(w.len), label: w.label || '', net: net.get(w.id).n }));
  // cutting summary: count and total length by color and cross-section
  const cut = new Map();
  for (const r of rows) { const k = r.color + '\n' + r.gauge, c = cut.get(k) || { color: r.color, gauge: r.gauge, n: 0, cm: 0, missing: 0 }; c.n++; if (r.cm == null) c.missing++; else c.cm += r.cm; cut.set(k, c); }
  // unconnected pins and the pin table
  const used = new Set(B.wires.flatMap(w => [key(w.a), key(w.b)])), free = [], pinout = [];
  for (const it of B.items) {
    if (UNCOUNTED.has(it.type) && !POWER.has(it.type)) continue; const P = pins(it);
    for (const p of P) if (!used.has(it.id + '\n' + p.n)) free.push({ i: it.id, name: name(it), pin: p.n });
    if (it.type !== 'box' && it.type !== 'conn') continue;
    pinout.push({ i: it.id, name: name(it), pins: P.map(p => {
      const ws = B.wires.filter(w => key(w.a) === it.id + '\n' + p.n || key(w.b) === it.id + '\n' + p.n), nt = ws[0] && net.get(ws[0].id);
      return { pin: p.n, color: [...new Set(ws.map(w => color(w.color)))].join(', '), gauge: [...new Set(ws.map(w => fmtGauge(w.gauge)).filter(Boolean))].join(', '), label: [...new Set(ws.map(w => w.label).filter(Boolean))].join(', '),
        to: nt ? nt.ends.filter(e => !(e.i === it.id && e.p === p.n)).map(txt).join(', ') : '' };
    }) });
  }
  // boxes and connectors sharing a name: the list and pin table get confusing
  const seen = new Map(); for (const it of B.items) if (it.type === 'box' || it.type === 'conn') { const k = name(it); seen.set(k, (seen.get(k) || 0) + 1); }
  const dup = [...seen].filter(([, c]) => c > 1).map(([k, c]) => ({ name: k, n: c }));
  const noGauge = rows.some(r => r.gauge) ? rows.filter(r => !r.gauge).length : 0;
  const total = rows.reduce((s, r) => s + (r.cm || 0), 0);
  // part count: same-named ones are summed; power terminals, text and zones are not counted
  const count = new Map(); for (const it of B.items) if (!UNCOUNTED.has(it.type)) { const k = name(it); count.set(k, (count.get(k) || 0) + 1); }
  return { rows, cut: [...cut.values()], free, pinout, dup, noGauge, total, parts: [...count].map(([k, c]) => ({ name: k, qty: c })) };
}
const cell = c => '"' + String(c ?? '').replace(/^[=+@\-\t\r]/, "'$&").replace(/"/g, '""') + '"';
// In languages with a decimal comma Excel separates fields with ';', in the others with ','.
const DEC = (1.5).toLocaleString(loc).replace(/\d/g, '') === ',' ? ',' : '.', SEP = DEC === ',' ? ';' : ',';
const csv = rows => '\ufeff' + rows.map(r => r.map(cell).join(SEP)).join('\r\n');
export function wireCsv(A) {
  return csv([[t('No.'), t('From'), t('To'), t('Color'), t('Cross-section'), t('Length'), t('Label'), t('Net')], ...A.rows.map(r => [r.no, r.a, r.b, r.color, r.gauge, r.len, r.label, r.net]), [],
    [t('Cutting summary')], [t('Color'), t('Cross-section'), t('Qty'), t('Total length (cm)'), t('Without length')], ...A.cut.map(c => [c.color, c.gauge, c.n, c.cm ? String(c.cm).replace('.', DEC) : '', c.missing || ''])]);
}
export function pinCsv(A) {
  return csv([[t('Box / connector'), t('Pin##wiring'), t('Color'), t('Cross-section'), t('Label'), t('Connected to')], ...A.pinout.flatMap(b => b.pins.map(p => [b.name, p.pin, p.color, p.gauge, p.label, p.to]))]);
}
