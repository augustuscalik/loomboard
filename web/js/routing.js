// Wire path: a right-angled line between two ends. Nothing to do with the screen.
export const D = { l: [-1, 0], r: [1, 0], t: [0, -1], b: [0, 1] };

// The v1 path; if mid is given the middle segment passes through it.
function base(a, da, b, db, n, mid, form) {
  const A = D[da], Z = D[db], qa = a.d ? 14 : 0, qb = b.d ? 14 : 0, o = a.d && b.d ? ((n * 3) % 7 - 3) * 6 : 0;
  const x1 = a.x + A[0] * qa, y1 = a.y + A[1] * qa, x2 = b.x + Z[0] * qb, y2 = b.y + Z[1] * qb, P = [[a.x, a.y], [x1, y1]];
  const vh = m => P.push([x1, m], [x2, m]), hv = m => P.push([m, y1], [m, y2]), my = (y1 + y2) / 2 + o, mx = (x1 + x2) / 2 + o;
  if (form) (form === 'vh' ? vh : hv)(mid);
  else if (A[0] && Z[0]) { if (A[0] !== Z[0] && (x2 - x1) * A[0] >= 0) hv(mx); else if (A[0] === Z[0]) hv((A[0] > 0 ? Math.max(x1, x2) : Math.min(x1, x2)) + A[0] * Math.abs(o)); else vh(my); }
  else if (A[1] && Z[1]) { if (A[1] !== Z[1] && (y2 - y1) * A[1] >= 0) vh(my); else if (A[1] === Z[1]) vh((A[1] > 0 ? Math.max(y1, y2) : Math.min(y1, y2)) + A[1] * Math.abs(o)); else hv(mx); }
  else if (A[0]) (x2 - x1) * A[0] >= 0 ? P.push([x2, y1]) : P.push([x1, y2]);
  else (y2 - y1) * A[1] >= 0 ? P.push([x1, y2]) : P.push([x2, y1]);
  P.push([x2, y2], [b.x, b.y]); return P.filter((p, i) => !i || p[0] !== P[i - 1][0] || p[1] !== P[i - 1][1]);
}
function hits(P, obs) {
  let n = 0;
  for (let i = 1; i < P.length; i++) {
    const l = Math.min(P[i][0], P[i - 1][0]), r = Math.max(P[i][0], P[i - 1][0]), t = Math.min(P[i][1], P[i - 1][1]), b = Math.max(P[i][1], P[i - 1][1]);
    for (const o of obs) if (l < o[2] && r > o[0] && t < o[3] && b > o[1]) n++;
  }
  return n;
}
// Length running on top of other wires. The first 14 units of wires leaving the same pin are naturally shared.
export function overlap(P, segs) {
  let n = 0;
  for (let i = 1; i < P.length; i++) {
    const v = P[i][0] === P[i - 1][0], c = P[i][v ? 0 : 1], l = Math.min(P[i][v ? 1 : 0], P[i - 1][v ? 1 : 0]), h = Math.max(P[i][v ? 1 : 0], P[i - 1][v ? 1 : 0]);
    for (const s of segs) if (s.v === v && Math.abs(s.c - c) < 4) n += Math.max(0, Math.min(h, s.h) - Math.max(l, s.l));
  }
  return Math.max(0, n - 15);
}
export const segments = P => P.slice(1).map((p, i) => { const q = P[i], v = p[0] === q[0], k = v ? 1 : 0; return { v, c: p[v ? 0 : 1], l: Math.min(p[k], q[k]), h: Math.max(p[k], q[k]) }; });
function cost(P, obs, segs) {
  let len = 0, bend = 0;
  for (let i = 1; i < P.length; i++) {
    const dx = P[i][0] - P[i - 1][0], dy = P[i][1] - P[i - 1][1]; len += Math.abs(dx) + Math.abs(dy);
    if (i > 1) { const ex = P[i - 1][0] - P[i - 2][0], ey = P[i - 1][1] - P[i - 2][1]; if (dx * ex + dy * ey < 0) bend += 20; else if (dx * ey !== dy * ex) bend++; }
  }
  return hits(P, obs) * 1e6 + overlap(P, segs) * 1e3 + len + bend * 30;
}
// a, b: {x, y, d}. Without d (junction, free end) the direction is chosen automatically.
// obs: rectangles not to cross [left, top, right, bottom]. segs: wire segments not to overlap.
export function route(a, b, n, obs, segs = []) {
  const da = a.d ? [a.d] : ['l', 'r', 't', 'b'], db = b.d ? [b.d] : ['l', 'r', 't', 'b'];
  let best = null, low = Infinity; const look = P => { const c = cost(P, obs, segs); if (c < low) { low = c; best = P; } };
  for (const p of da) for (const q of db) look(base(a, p, b, q, n));
  if (!best || obs.length > 150 || segs.length > 1200 || !hits(best, obs) && !overlap(best, segs)) return best;
  // A box or another wire is in the way: try paths that shift sideways and go around the boxes.
  const shift = (n % 4) * 5 + 12, xs = new Set(), ys = new Set();
  for (const o of obs) { xs.add(o[0] - shift); xs.add(o[2] + shift); ys.add(o[1] - shift); ys.add(o[3] + shift); }
  for (const k of [-40, -30, -20, -10, 10, 20, 30, 40]) { xs.add((a.x + b.x) / 2 + k); ys.add((a.y + b.y) / 2 + k); }
  for (const e of [a, b]) for (const k of [-34, -24, 24, 34]) { xs.add(e.x + k); ys.add(e.y + k); }
  for (const p of da) for (const q of db) { for (const x of xs) look(base(a, p, b, q, n, x, 'hv')); for (const y of ys) look(base(a, p, b, q, n, y, 'vh')); }
  return best;
}
// The spot on the path nearest to the point: {x, y, m: distance}. Snaps to the grid along the line's direction.
export function nearest(P, x, y) {
  let r = null; const grid = (v, l, h) => { const g = Math.round(v / 10) * 10; return g > l && g < h ? g : Math.min(h, Math.max(l, v)); };
  for (let i = 1; i < P.length; i++) {
    const [ax, ay] = P[i - 1], [bx, by] = P[i], l = Math.min(ax, bx), R = Math.max(ax, bx), t = Math.min(ay, by), b = Math.max(ay, by);
    const m = Math.hypot(x - Math.min(R, Math.max(l, x)), y - Math.min(b, Math.max(t, y)));
    if (!r || m < r.m) r = { x: grid(x, l, R), y: grid(y, t, b), m };
  }
  return r;
}
