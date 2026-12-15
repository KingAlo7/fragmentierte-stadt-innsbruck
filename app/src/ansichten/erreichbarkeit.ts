import { laden } from '../daten';
import { KAT, BLAU5, UNERREICHT } from '../farben';
import { type Ansicht, quelle, entfernen, unterBeschriftung, legendeKategorien, auswahl, knoepfe, esc } from './basis';

interface Erreich {
  raster_m: number; kategorien: string[]; max_min: number; zellen: [number, number][]; gtfs: string[];
  stichtage: Record<string, string> | null; werte: Record<string, Record<string, Record<string, (number | null)[]>>>;
}
const MODI: [string, string][] = [['WALK', 'Zu Fuß'], ['BICYCLE', 'Rad'], ['CAR', 'Auto'], ['TRANSIT', 'Öffis']];
const STUFEN = [10, 20, 30, 45, 90];
const FARBE = ['case', ['<', ['coalesce', ['feature-state', 'v'], -1], 0], UNERREICHT,
  ['step', ['feature-state', 'v'], BLAU5[0], STUFEN[0] + 0.5, BLAU5[1], STUFEN[1] + 0.5, BLAU5[2], STUFEN[2] + 0.5, BLAU5[3], STUFEN[3] + 0.5, BLAU5[4]]];

export const erreichbarkeit: Ansicht = {
  id: 'erreichbarkeit', titel: 'Erreichbarkeit', ebenen: ['erreichbarkeit'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'erreichbarkeit'),
  async an(k) {
    const d = await laden<Erreich>(k.m, 'erreichbarkeit.json');
    const h = d.raster_m / 2 * 0.94;
    const feats = d.zellen.map(([la, lo], i) => {
      const dy = h / 111320, dx = h / (111320 * Math.cos(la * Math.PI / 180));
      return { type: 'Feature' as const, id: i, properties: { i }, geometry: { type: 'Polygon' as const, coordinates: [[[lo - dx, la - dy], [lo + dx, la - dy], [lo + dx, la + dy], [lo - dx, la + dy], [lo - dx, la - dy]]] } };
    });
    quelle(k.karte, 'ans-er', { type: 'geojson', data: { type: 'FeatureCollection', features: feats } });
    k.karte.addLayer({ id: 'ans-er', type: 'fill', source: 'ans-er', paint: { 'fill-color': FARBE as never, 'fill-opacity': 0.85 } }, unterBeschriftung(k.karte));
    let kat = d.kategorien[0], modus = 'WALK';
    const zeiten = Object.keys(d.werte.TRANSIT ?? {});
    let zeit = zeiten[1] ?? zeiten[0] ?? '';
    const zeitFeld = auswahl('Abfahrt (Fahrplan)', zeiten.map((z) => [z, z.replace('werktag', 'Werktag').replace('sonntag', 'Sonntag')]), zeit, (v) => { zeit = v; setzen(); });
    const setzen = () => {
      const w = d.werte[modus]?.[modus === 'TRANSIT' ? zeit : 'immer']?.[kat] ?? [];
      w.forEach((v, i) => k.karte.setFeatureState({ source: 'ans-er', id: i }, { v: v ?? -1 }));
      zeitFeld.style.display = modus === 'TRANSIT' ? '' : 'none';
    };
    k.steuerung.append(
      auswahl('Ziel: nächste Insel', d.kategorien.map((c) => [c, KAT[c]?.titel ?? c]), kat, (v) => { kat = v; setzen(); }),
      knoepfe(MODI.map(([m, t]) => [m, t, !d.werte[m]]), modus, (v) => { modus = v; setzen(); }), zeitFeld);
    k.karte.on('click', 'ans-er', (ev) => {
      const i = ev.features?.[0]?.properties?.i as number;
      const zeilen = MODI.filter(([m]) => d.werte[m]).map(([m, t]) => {
        const v = d.werte[m][m === 'TRANSIT' ? zeit : 'immer'][kat][i];
        return `<tr><td>${t}</td><td>${v == null ? `über ${d.max_min} min` : v + ' min'}</td></tr>`;
      }).join('');
      k.inspektor(`Wohnlage (${d.raster_m}-m-Raster)`, `<p>Zur nächsten Insel „${esc(KAT[kat]?.titel ?? kat)}“:</p><table class="tab">${zeilen}</table>`);
    });
    setzen();
    legendeKategorien(k.legende, [...STUFEN.map((s, i) => [BLAU5[i], `bis ${s}`] as [string, string]), [UNERREICHT, `nicht in ${d.max_min} min`]],
      `Minuten von der Wohnlage bis zur nächsten Insel. R5 auf dem OSM-Netz${d.gtfs.length ? ' und dem Fahrplan (' + esc(d.gtfs.join(', ')) + (d.stichtage ? ', ' + esc(d.stichtage.werktag) + ' / ' + esc(d.stichtage.sonntag) : '') + ')' : ' (ohne Fahrplan)'}. Auto ohne Stau.`);
  },
  aus(k) { entfernen(k.karte, 'ans-er'); },
};
