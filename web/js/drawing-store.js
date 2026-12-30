// The drawing's data: per-item saving, conflicts and undo. Nothing to do with the screen.
//   base   : the state the server confirmed (with its version)
//   shadow : the last local state, for undo
// What to save is found from the difference between the on-screen state and base.
import { api } from './api.js';
import { t } from './i18n.js';

const TAB = crypto.randomUUID();
export function canon(v) { // text independent of field order (the database reorders fields)
  if (Array.isArray(v)) return '[' + v.map(canon).join(',') + ']';
  if (v && typeof v === 'object') return '{' + Object.keys(v).filter(k => v[k] !== undefined).sort().map(k => JSON.stringify(k) + ':' + canon(v[k])).join(',') + '}';
  return JSON.stringify(v ?? null);
}
const bare = ({ id, ...o }) => o, split = k => [k[0] === 'i' ? 'item' : 'wire', k.slice(2)];
const keyOf = e => (e.kind === 'item' ? 'i:' : 'w:') + e.id;

export class Board {
  constructor(pid, b) {
    Object.assign(this, { pid, id: b.id, name: b.name, baseName: b.name, sub: b.sub || '', baseSub: b.sub || '', at: b.at || 0, version: b.version || 0,
      items: [], wires: [], base: new Map(), shadow: new Map(), ord: new Map(), by: new Map(), hist: [], fut: [] });
  }
  list(key) { return key[0] === 'i' ? this.items : this.wires; }
  now(key) { const o = this.list(key).find(x => x.id === key.slice(2)); return o ? canon(bare(o)) : null; }
  state() { return new Map([...this.items.map(o => ['i:' + o.id, canon(bare(o))]), ...this.wires.map(o => ['w:' + o.id, canon(bare(o))])]); }
  put(key, data) {
    const a = this.list(key), id = key.slice(2), i = a.findIndex(x => x.id === id);
    if (!data) { if (i >= 0) a.splice(i, 1); return; }
    if (i >= 0) { const o = a[i]; for (const k of Object.keys(o)) if (k !== 'id') delete o[k]; Object.assign(o, structuredClone(data)); return; }
    const n = this.ord.get(key) ?? 0, at = a.findIndex(x => (this.ord.get(key[0] + ':' + x.id) ?? 0) > n);
    a.splice(at < 0 ? a.length : at, 0, { id, ...structuredClone(data) });
  }
  // An item arriving from the server. If the same item has an unsaved change, the server's wins and true is returned.
  remote(key, version, data, ord, force) {
    const b = this.base.get(key); if (b && !force && version <= b.v) return false;
    const mine = this.now(key), was = b?.j ?? null, j = data ? canon(data) : null;
    this.base.set(key, { v: version, j }); if (ord != null) this.ord.set(key, ord);
    if (mine !== j) this.put(key, data);
    if (j) this.shadow.set(key, j); else this.shadow.delete(key);
    return mine !== j && mine !== was;
  }
  ops() {
    const st = this.state(), out = [];
    for (const key of new Set([...st.keys(), ...this.base.keys()])) {
      const j = st.get(key) ?? null, b = this.base.get(key); if (j === (b?.j ?? null)) continue;
      const [kind, id] = split(key);
      out.push({ kind, id, version: b?.j ? b.v : 0, ord: this.ord.get(key) ?? 0, data: j && JSON.parse(j) });
    }
    return out.sort((a, b) => (a.kind === 'wire') - (b.kind === 'wire'));
  }
  // Turns what changed since the last commit into one step. The same tag (typing into the same box) merges into one step.
  commit(tag) {
    const st = this.state(), ch = new Map();
    for (const key of new Set([...st.keys(), ...this.shadow.keys()])) {
      const a = this.shadow.get(key) ?? null, z = st.get(key) ?? null; if (a !== z) ch.set(key, [a, z]);
      if (!this.ord.has(key)) this.ord.set(key, Math.max(-1, ...this.ord.values()) + 1);
    }
    this.shadow = st; if (!ch.size) return;
    const top = this.hist.at(-1);
    if (tag && top?.tag === tag) for (const [k, [a, z]] of ch) top.ch.set(k, [top.ch.has(k) ? top.ch.get(k)[0] : a, z]);
    else { this.hist.push({ tag, ch }); if (this.hist.length > 80) this.hist.shift(); }
    this.fut = []; mark(this);
  }
  // Undoes only your own change; skips the item if someone else has touched it since.
  step(back) {
    const [from, to] = back ? [this.hist, this.fut] : [this.fut, this.hist], e = from.pop(); if (!e) return 0;
    let skipped = 0; const done = new Map();
    for (const [k, [a, z]] of e.ch) {
      const want = back ? a : z, expect = back ? z : a;
      if (this.now(k) !== expect) { skipped++; continue; }
      this.put(k, want && JSON.parse(want)); done.set(k, [a, z]);
    }
    this.wires = this.wires.filter(w => this.items.some(i => i.id === w.a.i) && this.items.some(i => i.id === w.b.i));
    if (done.size) to.push({ ch: done });
    this.shadow = this.state(); mark(this); return skipped;
  }
  dirty() { return !this.version || this.name !== this.baseName || this.sub !== this.baseSub || this.ops().length > 0; }
}

/* ---- save queue ---- */
let chain = Promise.resolve(), timer;
const waiting = new Set(), hooks = { changed() {}, conflict() {}, error() {} };
export const on = h => Object.assign(hooks, h);
export function mark(b) { waiting.add(b); clearTimeout(timer); timer = setTimeout(flush, 400); }
export const forget = b => waiting.delete(b); // drawing was deleted
export const unsaved = () => [...waiting].some(b => b.dirty());
export const run = f => chain = chain.then(f, f);
export function flush() { clearTimeout(timer); return run(async () => { for (const b of [...waiting]) await push(b); }); }

async function push(b) {
  waiting.delete(b);
  const root = `/api/projeler/${encodeURIComponent(b.pid)}/cizimler/${encodeURIComponent(b.id)}`;
  try {
    if (!b.version || b.name !== b.baseName || b.sub !== b.baseSub) {
      const name = b.name, sub = b.sub;
      try { const r = await api('PUT', root, { name, sub, version: b.version }); if (r.version > b.version) { b.version = r.version; b.baseName = r.name; b.baseSub = r.sub; } }
      catch (e) { if (e.status !== 409) throw e; b.name = b.baseName; b.sub = b.baseSub; hooks.error(e.message); hooks.changed(b); }
    }
    for (let n = 0; n < 100; n++) {
      const all = b.ops(), ops = []; let size = 0;
      for (const o of all) { size += JSON.stringify(o).length; if (ops.length && (ops.length >= 500 || size > 800000)) break; ops.push(o); }
      if (!ops.length) return;
      const r = await api('POST', root + '/ogeler', { src: TAB, ops });
      const sent = new Map(ops.map(o => [keyOf(o), o])); let lost = 0;
      for (const e of r.saved) {
        b.by.set(keyOf(e), e.by);
        const k = keyOf(e), c = b.base.get(k);
        if (sent.has(k)) { if (!c || e.version > c.v) b.base.set(k, { v: e.version, j: canon(e.data) }); } else b.remote(k, e.version, e.data, e.ord);
      }
      for (const e of r.gone) {
        const k = keyOf(e), c = b.base.get(k);
        if (sent.has(k)) { if (!c || e.version > c.v) b.base.set(k, { v: e.version, j: null }); } else b.remote(k, e.version, null);
      }
      for (const e of r.conflicts) if (b.remote(keyOf(e), e.version, e.data, e.data ? e.ord : null, e.version >= (b.base.get(keyOf(e))?.v || 0))) lost++;
      if (r.conflicts.length || r.gone.length) hooks.changed(b);
      if (lost) hooks.conflict();
    }
  } catch (e) {
    if (!e.status || e.status >= 500 || e.status === 401) { waiting.add(b); clearTimeout(timer); timer = setTimeout(flush, 5000); if (e.status !== 401) hooks.error(t('Could not save the drawing; will retry.')); return; }
    // The server refused: revert the screen to the server's state, otherwise it would look saved.
    for (const o of b.ops()) { const k = keyOf(o), j = b.base.get(k)?.j; b.put(k, j ? JSON.parse(j) : null); }
    b.shadow = b.state(); b.hist = []; b.fut = []; hooks.error(e.message); hooks.changed(b);
  }
}

export function receive(b, e) {
  if (e.src === TAB) return; // the POST already handled the reply to our own write
  let lost = false;
  for (const x of e.set) b.by.set(keyOf(x), x.by);
  for (const x of e.set) lost = b.remote(keyOf(x), x.version, x.data, x.ord) || lost;
  for (const x of e.del) lost = b.remote(keyOf(x), x.version, null) || lost;
  if (lost) hooks.conflict();
}
export function rename(b, d) { // name or subproject changed on the server
  if (d.version <= b.version) return;
  if (b.name === b.baseName) b.name = d.name; if (b.sub === b.baseSub) b.sub = d.sub; b.baseName = d.name; b.baseSub = d.sub; b.version = d.version;
}
export function merge(b, d) { // full resync
  const have = new Set(); let lost = false;
  rename(b, d);
  for (const e of d.els) { const k = keyOf(e); have.add(k); b.by.set(k, e.by); lost = b.remote(k, e.version, e.data, e.ord) || lost; }
  for (const [k, x] of [...b.base]) if (x.j && !have.has(k)) lost = b.remote(k, x.v, null, null, true) || lost;
  if (lost) hooks.conflict();
}
