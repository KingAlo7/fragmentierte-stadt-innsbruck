// Isochronen entlang des Wegenetzes (wegenetz.bin.gz, Format: stadtsim/wegenetz.py): kürzeste Wege (Dijkstra) zu Fuß, mit
// dem Rad, mit dem Auto (gerichtetes Straßennetz, freie Fahrt) und mit den Öffis (Reisezeiten R5 zwischen den Zonen als
// Startzeiten im Fußwegenetz, von dort zu Fuß weiter). Flächen entstehen nur in einem schmalen Streifen um erreichte Wege:
// kein Auto im Wald, keine Kreise über Wiesen.
import { contours } from 'd3-contour';
import type { Feature, FeatureCollection, MultiPolygon } from 'geojson';
import { modellPfad, type ModellMeta } from './daten';

interface Graph { n: number; x: Float64Array; y: Float64Array; kopf: Int32Array; ziel: Int32Array; kosten: Float32Array;
  index: Map<string, number[]> }
export interface Wegenetz {
  lon0: number; lat0: number; kx: number; ky: number;
  fuss: Graph; rad: Graph; auto: Graph;
  fussKanten: { a: Uint32Array; b: Uint32Array; m: Float32Array; art: Uint8Array };
  autoKanten: { von: Uint32Array; nach: Uint32Array; s: Float32Array; formStart: Uint32Array; fx: Float64Array; fy: Float64Array };
}

const RASTER_INDEX = 250;   // m, Nachbarsuche

function graph(n: number, x: Float64Array, y: Float64Array, a: ArrayLike<number>, b: ArrayLike<number>, kosten: ArrayLike<number>, gerichtet: boolean, filter?: (i: number) => boolean): Graph {
  const grad = new Int32Array(n + 1);
  const m = a.length;
  for (let i = 0; i < m; i++) { if (filter && !filter(i)) continue; grad[a[i] + 1]++; if (!gerichtet) grad[b[i] + 1]++; }
  for (let i = 0; i < n; i++) grad[i + 1] += grad[i];
  const kopf = grad.slice(); const pos = grad.slice(0, n);
  const ziel = new Int32Array(kopf[n]); const k = new Float32Array(kopf[n]);
  for (let i = 0; i < m; i++) {
    if (filter && !filter(i)) continue;
    ziel[pos[a[i]]] = b[i]; k[pos[a[i]]++] = kosten[i];
    if (!gerichtet) { ziel[pos[b[i]]] = a[i]; k[pos[b[i]]++] = kosten[i]; }
  }
  const index = new Map<string, number[]>();
  for (let i = 0; i < n; i++) if (kopf[i + 1] > kopf[i]) {
    const s = `${Math.floor(x[i] / RASTER_INDEX)},${Math.floor(y[i] / RASTER_INDEX)}`;
    (index.get(s) ?? index.set(s, []).get(s)!).push(i);
  }
  return { n, x, y, kopf, ziel, kosten: k, index };
}

/** Knoten im Umkreis (Meter) mit Abstand. */
function nahe(g: Graph, px: number, py: number, r: number): [number, number][] {
  const out: [number, number][] = []; const ex = Math.floor(px / RASTER_INDEX), ey = Math.floor(py / RASTER_INDEX); const w = Math.ceil(r / RASTER_INDEX);
  for (let a = -w; a <= w; a++) for (let b = -w; b <= w; b++) for (const i of g.index.get(`${ex + a},${ey + b}`) ?? []) {
    const d = Math.hypot(g.x[i] - px, g.y[i] - py); if (d <= r) out.push([i, d]);
  }
  return out.sort((p, q) => p[1] - q[1]);
}

const cache = new Map<string, Promise<Wegenetz>>();
export function wegenetzLaden(m: ModellMeta): Promise<Wegenetz> {
  if (!cache.has(m.id)) cache.set(m.id, (async () => {
    const r = await fetch(modellPfad(m.id, 'wegenetz.bin.gz'));
    if (!r.ok) throw new Error(`wegenetz.bin.gz: ${r.status}`);
    let buf = await r.arrayBuffer();
    if (new TextDecoder().decode(new Uint8Array(buf, 0, 4)) !== 'SSW1')
      buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    const kl = new DataView(buf).getUint32(4, true);
    const k = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, kl)));
    let o = 8 + kl + ((4 - (kl % 4)) % 4);
    const nimm = <T>(C: new (b: ArrayBuffer, o: number, n: number) => T, n: number, bytes: number): T => { const t = new C(buf, o, n); o += n * bytes; o += (4 - (o % 4)) % 4; return t; };
    const flon = nimm(Int32Array, k.fuss_knoten, 4), flat = nimm(Int32Array, k.fuss_knoten, 4);
    const fa = nimm(Uint32Array, k.fuss_kanten, 4), fb = nimm(Uint32Array, k.fuss_kanten, 4), fm = nimm(Float32Array, k.fuss_kanten, 4), fart = nimm(Uint8Array, k.fuss_kanten, 1);
    const alon = nimm(Int32Array, k.auto_knoten, 4), alat = nimm(Int32Array, k.auto_knoten, 4);
    const av = nimm(Uint32Array, k.auto_kanten, 4), an = nimm(Uint32Array, k.auto_kanten, 4), as_ = nimm(Float32Array, k.auto_kanten, 4);
    const fs = nimm(Uint32Array, k.auto_kanten + 1, 4), fol = nimm(Int32Array, k.auto_form, 4), fol2 = nimm(Int32Array, k.auto_form, 4);
    const lat0 = flat[0] / 1e6, lon0 = flon[0] / 1e6;
    const kx = 111320 * Math.cos((lat0 * Math.PI) / 180), ky = 110574;
    const proj = (lo: Int32Array) => { const x = new Float64Array(lo.length); return x; };
    const fx = proj(flon), fy = proj(flat);
    for (let i = 0; i < flon.length; i++) { fx[i] = (flon[i] / 1e6 - lon0) * kx; fy[i] = (flat[i] / 1e6 - lat0) * ky; }
    const ax = new Float64Array(alon.length), ay = new Float64Array(alon.length);
    for (let i = 0; i < alon.length; i++) { ax[i] = (alon[i] / 1e6 - lon0) * kx; ay[i] = (alat[i] / 1e6 - lat0) * ky; }
    const gx = new Float64Array(fol.length), gy = new Float64Array(fol.length);
    for (let i = 0; i < fol.length; i++) { gx[i] = (fol[i] / 1e6 - lon0) * kx; gy[i] = (fol2[i] / 1e6 - lat0) * ky; }
    const minuten = (v_m_min: number) => Float32Array.from(fm, (x) => x / v_m_min);
    return {
      lon0, lat0, kx, ky,
      fuss: graph(k.fuss_knoten, fx, fy, fa, fb, minuten(GESCHWINDIGKEIT.fuss), false, (i) => (fart[i] & 1) > 0),
      rad: graph(k.fuss_knoten, fx, fy, fa, fb, minuten(GESCHWINDIGKEIT.rad), false, (i) => (fart[i] & 2) > 0),
      auto: graph(k.auto_knoten, ax, ay, av, an, Float32Array.from(as_, (s) => s / 60), true),
      fussKanten: { a: fa, b: fb, m: fm, art: fart },
      autoKanten: { von: av, nach: an, s: as_, formStart: fs, fx: gx, fy: gy },
    };
  })());
  return cache.get(m.id)!;
}

/** m/min auf dem Netz (zu Fuß 4,8 km/h, Rad 15 km/h; Höhenunterschiede nicht berücksichtigt). */
export const GESCHWINDIGKEIT = { fuss: 80, rad: 250 };
const ABSEITS = 70;          // m, so weit reicht eine Fläche neben einem erreichten Weg
const PARKEN_MIN = 1;        // Minuten zum Auto bzw. vom Parkplatz (je einmal am Anfang und am Ende)

function dijkstra(g: Graph, start: [number, number][], max: number): Float64Array {
  const t = new Float64Array(g.n).fill(Infinity);   // doppelte Genauigkeit: sonst verwirft der Vergleich d > t[i] nach Rundung fast alle Knoten
  const heap: [number, number][] = [];
  const push = (d: number, i: number) => { heap.push([d, i]); let c = heap.length - 1;
    while (c > 0) { const p = (c - 1) >> 1; if (heap[p][0] <= heap[c][0]) break; [heap[p], heap[c]] = [heap[c], heap[p]]; c = p; } };
  const pop = () => { const top = heap[0]; const last = heap.pop()!; if (heap.length) { heap[0] = last; let c = 0;
    for (;;) { const l = 2 * c + 1, r = l + 1; let m = c; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === c) break; [heap[m], heap[c]] = [heap[c], heap[m]]; c = m; } } return top; };
  for (const [i, d] of start) if (d < t[i]) { t[i] = d; push(d, i); }
  while (heap.length) {
    const [d, i] = pop(); if (d > t[i] || d > max) continue;
    for (let e = g.kopf[i]; e < g.kopf[i + 1]; e++) { const j = g.ziel[e], nd = d + g.kosten[e]; if (nd < t[j]) { t[j] = nd; push(nd, j); } }
  }
  return t;
}

export interface IsoAufgabe {
  modus: 'fuss' | 'rad' | 'auto' | 'oev'; start: [number, number]; stufen: number[];
  zonen?: { zellen: [number, number][]; zeit: (c: number) => number };   // Öffis: Minuten vom Start bis zur Zonenmitte
}

export function isochronen(w: Wegenetz, a: IsoAufgabe): FeatureCollection<MultiPolygon, { t: number }> {
  const max = Math.max(...a.stufen);
  const sx = (a.start[0] - w.lon0) * w.kx, sy = (a.start[1] - w.lat0) * w.ky;
  const proben: number[] = [];   // x, y, t
  const zuFuss = GESCHWINDIGKEIT.fuss;
  if (a.modus === 'auto') {
    const s = nahe(w.auto, sx, sy, 400).slice(0, 4).map(([i, d]) => [i, d / zuFuss + PARKEN_MIN] as [number, number]);
    const t = dijkstra(w.auto, s, max);
    const k = w.autoKanten;
    for (let e = 0; e < k.von.length; e++) {
      const t0 = t[k.von[e]]; if (!(t0 < max)) continue;
      const f0 = k.formStart[e], f1 = k.formStart[e + 1]; let laenge = 0;
      for (let f = f0 + 1; f < f1; f++) laenge += Math.hypot(k.fx[f] - k.fx[f - 1], k.fy[f] - k.fy[f - 1]);
      let s_ = 0;
      for (let f = f0; f < f1; f++) {
        if (f > f0) s_ += Math.hypot(k.fx[f] - k.fx[f - 1], k.fy[f] - k.fy[f - 1]);
        proben.push(k.fx[f], k.fy[f], t0 + (laenge > 0 ? (s_ / laenge) * (k.s[e] / 60) : 0) + PARKEN_MIN);
      }
    }
  } else {
    const g = a.modus === 'rad' ? w.rad : w.fuss;
    const v = a.modus === 'rad' ? GESCHWINDIGKEIT.rad : zuFuss;
    const start: [number, number][] = nahe(g, sx, sy, 300).slice(0, 4).map(([i, d]) => [i, d / zuFuss]);
    if (a.modus === 'oev' && a.zonen) {   // Öffi-Zeit bis zur Zonenmitte, dann zu Fuß weiter
      a.zonen.zellen.forEach(([lo, la], c) => {
        const tz = a.zonen!.zeit(c); if (!(tz < max)) return;
        const n0 = nahe(g, (lo - w.lon0) * w.kx, (la - w.lat0) * w.ky, 300)[0];
        if (n0) start.push([n0[0], tz + n0[1] / zuFuss]);
      });
    }
    const t = dijkstra(g, start, max);
    const k = w.fussKanten; const bit = a.modus === 'rad' ? 2 : 1;
    for (let e = 0; e < k.a.length; e++) {
      if (!(k.art[e] & bit)) continue;
      const ta = t[k.a[e]], tb = t[k.b[e]]; if (!(ta < max) && !(tb < max)) continue;
      const xa = g.x[k.a[e]], ya = g.y[k.a[e]], xb = g.x[k.b[e]], yb = g.y[k.b[e]];
      const n = Math.max(1, Math.ceil(k.m[e] / 30));
      for (let j = 0; j <= n; j++) {
        const f = j / n; const d = k.m[e] * f;
        proben.push(xa + (xb - xa) * f, ya + (yb - ya) * f, Math.min(ta + d / v, tb + (k.m[e] - d) / v));
      }
    }
  }
  if (!proben.length) return { type: 'FeatureCollection', features: [] };
  // Rechengitter um die erreichten Wege; je Probe ein Streifen von ABSEITS Metern (zu Fuß vom Weg weg)
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let i = 0; i < proben.length; i += 3) if (proben[i + 2] < max) {
    x0 = Math.min(x0, proben[i]); x1 = Math.max(x1, proben[i]); y0 = Math.min(y0, proben[i + 1]); y1 = Math.max(y1, proben[i + 1]); }
  x0 -= 2 * ABSEITS; y0 -= 2 * ABSEITS; x1 += 2 * ABSEITS; y1 += 2 * ABSEITS;
  let s = 20; while (((x1 - x0) / s) * ((y1 - y0) / s) > 1_500_000) s *= 1.2;
  const nx = Math.ceil((x1 - x0) / s) + 1, ny = Math.ceil((y1 - y0) / s) + 1;
  const werte = new Float64Array(nx * ny).fill(-1e9);
  const r = Math.ceil(ABSEITS / s);
  for (let p = 0; p < proben.length; p += 3) {
    const tp = proben[p + 2]; if (!(tp < max)) continue;
    const ci = Math.round((proben[p] - x0) / s), cj = Math.round((proben[p + 1] - y0) / s);
    for (let dj = -r; dj <= r; dj++) for (let di = -r; di <= r; di++) {
      const i = ci + di, j = cj + dj; if (i < 0 || j < 0 || i >= nx || j >= ny) continue;
      const d = Math.hypot(di * s, dj * s); if (d > ABSEITS) continue;
      const v = -(tp + d / zuFuss); const q = j * nx + i; if (v > werte[q]) werte[q] = v;
    }
  }
  const gen = contours().size([nx, ny]).thresholds(a.stufen.map((t) => -t));
  const feats: Feature<MultiPolygon, { t: number }>[] = gen(Array.from(werte)).map((c) => ({
    type: 'Feature', properties: { t: -c.value },
    geometry: { type: 'MultiPolygon', coordinates: c.coordinates.map((poly) => poly.map((ring) =>
      ring.map(([gx, gy]) => [w.lon0 + (x0 + gx * s) / w.kx, w.lat0 + (y0 + gy * s) / w.ky]))) },
  }));
  feats.sort((p, q) => q.properties.t - p.properties.t);
  return { type: 'FeatureCollection', features: feats };
}
