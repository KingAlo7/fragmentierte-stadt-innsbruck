import { KAT } from '../farben';
import { laden } from '../daten';
import { type Ansicht, entfernen, unterBeschriftung, legendeKategorien, auswahl } from './basis';

interface Heat { bounds: [[number, number], [number, number]]; w: number; h: number; sigma_m: number; date?: string; cats: Record<string, string> }
const KATS = ['konsum', 'gewerbe', 'wohnen', 'bildung', 'erholung'];
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

/** Raster als Bild: „alle“ mischt die Kategorienfarben (Gewicht v³), die Deckkraft folgt der stärksten Kategorie. */
function bild(heat: Heat, auswahl: string): string {
  const c = document.createElement('canvas'); c.width = heat.w; c.height = heat.h;
  const ctx = c.getContext('2d')!; const img = ctx.createImageData(heat.w, heat.h);
  const ks = auswahl === 'alle' ? KATS : [auswahl];
  const werte = ks.map((k) => Uint8Array.from(atob(heat.cats[k]), (ch) => ch.charCodeAt(0)));
  const farben = ks.map((k) => rgb(KAT[k].farbe));
  for (let i = 0; i < heat.w * heat.h; i++) {
    let sw = 0, r = 0, g = 0, b = 0, mx = 0;
    for (let j = 0; j < ks.length; j++) {
      const v = werte[j][i] / 255; if (v <= 0) continue;
      const w = v * v * v; sw += w; r += w * farben[j][0]; g += w * farben[j][1]; b += w * farben[j][2]; if (v > mx) mx = v;
    }
    if (sw > 0) { img.data.set([r / sw, g / sw, b / sw, Math.round(Math.min(1, mx * 1.15) * 235)], i * 4); }
  }
  ctx.putImageData(img, 0, 0);
  return c.toDataURL();
}

export const heatmap: Ansicht = {
  id: 'heatmap', titel: 'Heatmap', ebenen: ['heatmap'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'heatmap'),
  async an(k) {
    const heat = await laden<Heat>(k.m, 'heat.json');
    const [[S, W], [N, E]] = heat.bounds;
    const zeigen = (a: string) => {
      entfernen(k.karte, 'ans-heat');
      k.karte.addSource('ans-heat', { type: 'image', url: bild(heat, a), coordinates: [[W, N], [E, N], [E, S], [W, S]] });
      k.karte.addLayer({ id: 'ans-heat', type: 'raster', source: 'ans-heat', paint: { 'raster-opacity': 0.85, 'raster-resampling': 'linear' } }, unterBeschriftung(k.karte));
      const ks = a === 'alle' ? KATS : [a];
      legendeKategorien(k.legende, ks.map((c) => [KAT[c].farbe, KAT[c].titel]),
        `Dichte je Kategorie, geglättet (σ ≈ ${heat.sigma_m} m), je Kategorie auf ihr 99,5-%-Perzentil normiert${heat.date ? '; OSM-Stand ' + heat.date : ''}.`);
    };
    k.steuerung.appendChild(auswahl('Kategorie', [['alle', 'Alle Kategorien'], ...KATS.map((c) => [c, KAT[c].titel] as [string, string])], 'alle', zeigen));
    zeigen('alle');
  },
  aus(k) { entfernen(k.karte, 'ans-heat'); },
};
