// Ansicht Erreichbarkeit: von einem gewählten Gebäude (oder Kartenpunkt) aus, wie lange man zu Fuß, mit dem Rad, den Öffis
// oder dem Auto in jede Verkehrszelle braucht, und welche Einrichtungen (Supermarkt, Volksschule, Arzt …) am nächsten sind.
// Daten: reisezeiten.bin.gz (Format: stadtsim/erreichbarkeit_export.py).
import type { MapMouseEvent, GeoJSONSource } from 'maplibre-gl';
import { modellPfad, absolut, type ModellMeta } from '../daten';
import { BLAU5 } from '../farben';
import { titel as gebaeudeTitel } from '../gebaeude';
import { type Ansicht, quelle, entfernen, unterBeschriftung, legendeKategorien, knoepfe, esc } from './basis';
import { isochronen, wegenetzLaden, type Wegenetz } from '../isochronen';

interface Reisezeiten {
  zellen: [number, number][]; quadrate?: [number, number][][]; raster_m: number; stichtag: string; modi: [string, string][];
  binnen_min: Record<string, number>; einrichtungen: [string, string, number, number, number][];
  matrix: Record<string, Uint8Array>;
}
const STUFEN = [5, 10, 15, 20, 30, 45];
const BLAU6 = ['#b7d4f7', ...BLAU5];
const NIE = 255;

const cache = new Map<string, Promise<Reisezeiten>>();
function reisezeiten(m: ModellMeta): Promise<Reisezeiten> {
  if (!cache.has(m.id)) cache.set(m.id, (async () => {
    const r = await fetch(modellPfad(m.id, 'reisezeiten.bin.gz'));
    if (!r.ok) throw new Error(`reisezeiten.bin.gz: ${r.status}`);
    let buf = await r.arrayBuffer();
    // Der Server liefert .gz teils schon entpackt aus (Content-Encoding), sonst hier entpacken
    if (new TextDecoder().decode(new Uint8Array(buf, 0, 4)) !== 'SSR1')
      buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    const kl = new DataView(buf).getUint32(4, true);
    const kopf = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, kl))) as Omit<Reisezeiten, 'matrix'>;
    let o = 8 + kl + ((4 - (kl % 4)) % 4); const n = kopf.zellen.length; const matrix: Record<string, Uint8Array> = {};
    for (const [k] of kopf.modi) { matrix[k] = new Uint8Array(buf, o, n * n); o += n * n; }
    return { ...kopf, matrix };
  })());
  return cache.get(m.id)!;
}

/** Minuten von Zelle a nach Zelle b; innerhalb einer Zelle die pauschale Binnenzeit. */
const minuten = (d: Reisezeiten, modus: string, a: number, b: number) =>
  a === b ? d.binnen_min[modus] ?? 5 : d.matrix[modus][a * d.zellen.length + b];

const zeit = (v: number) => (v >= NIE ? '–' : v >= 254 ? '> 4 h' : `${v} min`);

export const erreichbarkeit: Ansicht = {
  id: 'erreichbarkeit', titel: 'Erreichbarkeit', ebenen: ['reisezeiten'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'reisezeiten'),
  async an(k) {
    const d = await reisezeiten(k.m);
    const vor = unterBeschriftung(k.karte);
    // Isochronen: Flächen „erreichbar in höchstens t Minuten“, innen dunkler; dazu die Linien mit Beschriftung
    quelle(k.karte, 'ans-er', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    const farbe = ['step', ['get', 't'], BLAU6[5], STUFEN[0] + 0.5, BLAU6[4], STUFEN[1] + 0.5, BLAU6[3], STUFEN[2] + 0.5, BLAU6[2], STUFEN[3] + 0.5, BLAU6[1], STUFEN[4] + 0.5, BLAU6[0]];
    k.karte.addLayer({ id: 'ans-er', type: 'fill', source: 'ans-er', paint: { 'fill-color': farbe as never, 'fill-opacity': 0.32 } }, vor);
    k.karte.addLayer({ id: 'ans-er-linie', type: 'line', source: 'ans-er', paint: { 'line-color': farbe as never, 'line-width': 1.6, 'line-opacity': 0.9 } }, vor);
    k.karte.addLayer({ id: 'ans-er-text', type: 'symbol', source: 'ans-er', layout: { 'symbol-placement': 'line', 'text-field': ['concat', ['to-string', ['get', 't']], ' min'],
      'text-size': 11, 'symbol-spacing': 320 }, paint: { 'text-color': '#0e3d7e', 'text-halo-color': '#ffffff', 'text-halo-width': 1.5 } });
    // Gebäude flach zum Anklicken (Adresse als Ausgangspunkt)
    k.karte.addSource('ans-er-geb', { type: 'vector', url: 'pmtiles://' + absolut(modellPfad(k.m.id, 'gebaeude.pmtiles')) });
    k.karte.addLayer({ id: 'ans-er-geb', type: 'fill', source: 'ans-er-geb', 'source-layer': 'gebaeude', minzoom: 14,
      paint: { 'fill-color': '#ffffff', 'fill-opacity': 0.35, 'fill-outline-color': '#6b6b6b' } }, vor);
    quelle(k.karte, 'ans-er-pkt', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    k.karte.addLayer({ id: 'ans-er-pkt', type: 'circle', source: 'ans-er-pkt', paint: {
      'circle-radius': ['match', ['get', 'art'], 'start', 8, 5], 'circle-color': ['match', ['get', 'art'], 'start', '#ec4647', '#ffffff'],
      'circle-stroke-color': ['match', ['get', 'art'], 'start', '#ffffff', '#0e3d7e'], 'circle-stroke-width': 2 } });
    if (k.karte.getPitch() > 10) k.karte.easeTo({ pitch: 0 });

    const modi = d.modi.map(([m]) => m);
    let modus = modi.includes('oev') ? 'oev' : modi[0];
    let start: { zelle: number; lon: number; lat: number; titel: string } | null = null;
    const reihenfolge = [...new Set(d.einrichtungen.map((e) => e[0]))];

    const naechste = (z: number, md: string) => {
      const best = new Map<string, [number, number]>();   // Kategorie → [Minuten, Index]
      d.einrichtungen.forEach((e, j) => {
        const v = minuten(d, md, z, e[4]); const b = best.get(e[0]);
        if (!b || v < b[0]) best.set(e[0], [v, j]);
      });
      return best;
    };

    // Luftlinien-Geschwindigkeiten (m/min) auf dem letzten Stück und direkt vom Start: Netzgeschwindigkeit / Umwegfaktor 1,3
    // Wegenetz (zu Fuß, Rad, Auto) für die Isochronen; Öffis: Zeiten zwischen den Zonen (R5), dann zu Fuß weiter
    let netz: Wegenetz | null = null;
    wegenetzLaden(k.m).then((n) => { netz = n; setzen(); }).catch(() => { netz = null; });
    const setzen = () => {
      if (!start) return;
      const s0 = start;
      if (netz) {
        const iso = isochronen(netz, { modus: modus as 'fuss' | 'rad' | 'auto' | 'oev', start: [s0.lon, s0.lat], stufen: STUFEN,
          zonen: { zellen: d.zellen, zeit: (c) => (c === s0.zelle ? 255 : d.matrix[modus][s0.zelle * d.zellen.length + c]) } });
        (k.karte.getSource('ans-er') as GeoJSONSource).setData(iso);
      }
      const je = Object.fromEntries(modi.map((md) => [md, naechste(start!.zelle, md)]));
      const pkt = [{ type: 'Feature' as const, properties: { art: 'start' }, geometry: { type: 'Point' as const, coordinates: [start.lon, start.lat] } },
        ...[...je[modus].values()].filter(([v]) => v < NIE).map(([, j]) => ({ type: 'Feature' as const, properties: { art: 'ziel', name: d.einrichtungen[j][1] || d.einrichtungen[j][0] },
          geometry: { type: 'Point' as const, coordinates: [d.einrichtungen[j][2], d.einrichtungen[j][3]] } }))];
      (k.karte.getSource('ans-er-pkt') as GeoJSONSource).setData({ type: 'FeatureCollection', features: pkt });
      const kopf = `<tr><th>Nächste …</th>${d.modi.map(([md, t]) => `<th${md === modus ? ' class="aktiv"' : ''}>${esc(t)}</th>`).join('')}</tr>`;
      const zeilen = reihenfolge.map((kat) => {
        const b = je[modus].get(kat); const name = b ? d.einrichtungen[b[1]][1] : '';
        return `<tr><td>${esc(kat)}${name ? `<div class="klein">${esc(name)}</div>` : ''}</td>${modi.map((md) => `<td class="zahl${md === modus ? ' aktiv' : ''}">${zeit(je[md].get(kat)?.[0] ?? NIE)}</td>`).join('')}</tr>`;
      }).join('');
      k.inspektor(start.titel, `<p class="klein">Reisezeiten von Zellmitte zu Zellmitte (${d.raster_m}-m-Raster), innerhalb der Zelle pauschal; Name und Kartenpunkt gelten für ${esc(d.modi.find(([m]) => m === modus)?.[1] ?? modus)}.</p>
        <table class="tab erreich">${kopf}${zeilen}</table>`);
    };

    const baum = d.zellen;   // wenige hundert Zellen: lineare Suche genügt
    const zelleBei = (lon: number, lat: number) => {
      let bi = -1, bd = Infinity; const c = Math.cos(lat * Math.PI / 180);
      baum.forEach(([x, y], i) => { const dd = ((x - lon) * c) ** 2 + (y - lat) ** 2; if (dd < bd) { bd = dd; bi = i; } });
      return Math.sqrt(bd) * 111320 <= d.raster_m ? bi : -1;
    };
    const klick = (ev: MapMouseEvent) => {
      const { lng, lat } = ev.lngLat; const z = zelleBei(lng, lat);
      if (z < 0) { k.inspektor('Außerhalb des Modells', '<p class="klein">Für diesen Punkt gibt es keine Verkehrszelle. Bitte innerhalb der Stadt klicken.</p>'); return; }
      const g = k.karte.getLayer('ans-er-geb') ? k.karte.queryRenderedFeatures(ev.point, { layers: ['ans-er-geb'] })[0] : undefined;
      start = { zelle: z, lon: lng, lat, titel: g ? gebaeudeTitel(g.properties as Record<string, unknown>) : `Punkt ${lat.toFixed(4)}, ${lng.toFixed(4)}` };
      setzen();
    };
    k.karte.on('click', klick);
    k.karte.on('mouseenter', 'ans-er-geb', () => (k.karte.getCanvas().style.cursor = 'pointer'));
    k.karte.on('mouseleave', 'ans-er-geb', () => (k.karte.getCanvas().style.cursor = ''));

    const hinweis = document.createElement('p'); hinweis.className = 'klein';
    hinweis.textContent = 'Gebäude oder Punkt auf der Karte anklicken: Reisezeiten von dort und die nächsten Einrichtungen.';
    k.steuerung.append(knoepfe(d.modi.map(([m, t]) => [m, t]), modus, (v) => { modus = v; setzen(); }), hinweis);
    legendeKategorien(k.legende, STUFEN.map((s, i) => [BLAU6[5 - i], `bis ${s} min`] as [string, string]),
      `Isochronen entlang der Wege (OSM): erreichbar in höchstens so vielen Minuten vom gewählten Ausgangspunkt, zu Fuß 4,8 km/h, Rad 15 km/h (ohne Steigungen), Auto bei freier Fahrt; Öffis: Reisezeiten zwischen den Zonen (R5${d.stichtag ? ', Fahrplan ' + esc(d.stichtag) : ''}), dann zu Fuß weiter. Flächen nur bis 70 m neben einem erreichten Weg.`);
    erKlick = klick;
    // Startpunkt: Stadtmitte
    const [lo, la] = k.m.mitte; const z0 = zelleBei(lo, la);
    if (z0 >= 0) { start = { zelle: z0, lon: lo, lat: la, titel: 'Stadtmitte' }; setzen(); }
  },
  aus(k) {
    if (erKlick) k.karte.off('click', erKlick); erKlick = null;
    entfernen(k.karte, 'ans-er');
  },
};
let erKlick: ((ev: MapMouseEvent) => void) | null = null;
