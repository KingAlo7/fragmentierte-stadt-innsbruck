// Isochronen (Linien gleicher Reisezeit) von einem Startpunkt aus, ohne Raster in der Darstellung.
// Grundlage sind die Reisezeiten zwischen den Verkehrszellen (R5). Für jeden Punkt eines feinen Rechengitters gilt:
// Zeit = min über die nahen Zellen (Zeit Start → Zelle + Weg von der Zellmitte zum Punkt); der letzte Weg zu Fuß bzw.
// mit dem Verkehrsmittel. Daraus werden mit d3-contour Flächen „erreichbar in höchstens t Minuten“.
import { contours } from 'd3-contour';
import type { Feature, FeatureCollection, MultiPolygon } from 'geojson';

export interface IsoEingabe {
  zellen: [number, number][];            // Zellmitten [lon, lat]
  zeit: (zelle: number) => number;      // Minuten vom Start bis zur Zellmitte (>= 255: nicht erreichbar)
  start: [number, number];              // [lon, lat]
  stufen: number[];                     // Minuten, aufsteigend
  zugang_m_je_min: number;              // Geschwindigkeit auf dem letzten Stück (m/min Luftlinie)
  direkt_m_je_min?: number;             // vom Start direkt (m/min Luftlinie), Standard 60 = zu Fuß mit Umwegen
  reichweite_m?: number;                // höchstens so weit von einer Zellmitte entfernt
  schritt_m?: number;                   // Rechengitter
}

export function isochronen(e: IsoEingabe): FeatureCollection<MultiPolygon, { t: number }> {
  const lat0 = e.start[1];
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180), ky = 110574;
  const R = e.reichweite_m ?? 900;
  const pts = e.zellen.map(([lo, la]) => [(lo - e.start[0]) * kx, (la - e.start[1]) * ky]);
  const t0 = e.zellen.map((_, i) => e.zeit(i));
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  pts.forEach(([x, y], i) => { if (t0[i] < 255) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); } });
  x0 = Math.min(x0, 0) - R; x1 = Math.max(x1, 0) + R; y0 = Math.min(y0, 0) - R; y1 = Math.max(y1, 0) + R;
  let s = e.schritt_m ?? 60;
  while (((x1 - x0) / s) * ((y1 - y0) / s) > 250_000) s *= 1.25;
  const nx = Math.ceil((x1 - x0) / s) + 1, ny = Math.ceil((y1 - y0) / s) + 1;
  // Zellen in Eimer (Kantenlänge R) für die Nachbarsuche
  const eimer = new Map<string, number[]>();
  const schl = (x: number, y: number) => `${Math.floor(x / R)},${Math.floor(y / R)}`;
  pts.forEach(([x, y], i) => { if (t0[i] < 255) { const k = schl(x, y); (eimer.get(k) ?? eimer.set(k, []).get(k)!).push(i); } });
  const v = e.zugang_m_je_min;
  const werte = new Float64Array(nx * ny);
  for (let j = 0; j < ny; j++) {
    const y = y0 + j * s;
    for (let i = 0; i < nx; i++) {
      const x = x0 + i * s;
      let best = Math.hypot(x, y) / (e.direkt_m_je_min ?? 60);   // vom Start direkt (Luftlinie, Umwege eingerechnet)
      const ex = Math.floor(x / R), ey = Math.floor(y / R);
      for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
        const l = eimer.get(`${ex + a},${ey + b}`); if (!l) continue;
        for (const c of l) {
          const d = Math.hypot(x - pts[c][0], y - pts[c][1]);
          if (d > R) continue;
          const tt = t0[c] + d / v;
          if (tt < best) best = tt;
        }
      }
      werte[j * nx + i] = -best;   // negativ: Flächen „Wert ≥ −t“ = „Zeit ≤ t“
    }
  }
  const gen = contours().size([nx, ny]).thresholds(e.stufen.map((t) => -t));
  const feats: Feature<MultiPolygon, { t: number }>[] = gen(Array.from(werte)).map((c) => ({
    type: 'Feature', properties: { t: -c.value },
    geometry: { type: 'MultiPolygon', coordinates: c.coordinates.map((poly) => poly.map((ring) =>
      ring.map(([gx, gy]) => [e.start[0] + (x0 + gx * s) / kx, e.start[1] + (y0 + gy * s) / ky]))) },
  }));
  feats.sort((a, b) => b.properties.t - a.properties.t);   // große Flächen zuerst zeichnen
  return { type: 'FeatureCollection', features: feats };
}
