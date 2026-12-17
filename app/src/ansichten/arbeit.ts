// Ansicht Arbeit: Betriebe (Phase C) als Punkte nach Branchengruppe und Größe, Pendlerströme zwischen Gemeinden,
// Kennzahlen je Gemeinde. Inspektor Betrieb; mit lokalem Server auch die Beschäftigten.
import type { MapLayerMouseEvent } from 'maplibre-gl';
import { laden, modellPfad, absolut, serverDa } from '../daten';
import { type Ansicht, entfernen, quelle, auswahl, esc } from './basis';
import { bilanzHtml, herleitungLaden } from '../bilanz';

interface GemArbeit {
  arbeitsplaetze: number; betriebe: number; betriebe_osm: number; branchen: Record<string, number>;
  erwerbstaetige: number; binnen: number; auspendler_im_gebiet: number; auspendler_nach_aussen: number;
  einpendler_im_gebiet: number; einpendler_von_aussen: number; status: Record<string, number>;
}
interface Arbeit {
  gemeinden: Record<string, GemArbeit>; mitte: Record<string, [number, number]>;
  stroeme: { von: string; nach: string; personen: number }[];
  gesamt: { erwerbstaetige: number; arbeitsplaetze: number; einpendler_von_aussen: number; auspendler_nach_aussen: number;
    arbeitsweg_km_median: number; status: Record<string, number> };
  branchen: Record<string, number>; betriebe: number;
}

// Branchengruppen (ÖNACE/WZ A*10 zusammengefasst), Farben: erste fünf Plätze der Kategorienpalette, geprüft
const GRUPPEN: { id: string; titel: string; farbe: string; branchen: string[] }[] = [
  { id: 'prod', titel: 'Produktion, Bau, Landwirtschaft', farbe: '#257de0', branchen: ['A', 'B-E', 'F'] },
  { id: 'handel', titel: 'Handel, Verkehr, Gastgewerbe', farbe: '#f47230', branchen: ['G-I'] },
  { id: 'wissen', titel: 'Wissen, Finanzen, Dienstleistungen', farbe: '#00b894', branchen: ['J', 'K', 'L', 'M-N'] },
  { id: 'oeff', titel: 'Verwaltung, Bildung, Gesundheit', farbe: '#f2a600', branchen: ['O-Q'] },
  { id: 'sonst', titel: 'Kultur, Freizeit, Sonstiges', farbe: '#ee7fac', branchen: ['R-U'] },
];
const BRANCHE: Record<string, string> = {
  A: 'Land- und Forstwirtschaft', 'B-E': 'Industrie, Energie', F: 'Bau', 'G-I': 'Handel, Verkehr, Gastgewerbe', J: 'Information, Kommunikation',
  K: 'Finanzen, Versicherungen', L: 'Grundstücks- und Wohnungswesen', 'M-N': 'Freiberufliche und sonstige Dienstleistungen',
  'O-Q': 'Verwaltung, Bildung, Gesundheit', 'R-U': 'Kunst, Freizeit, sonstige Dienstleistungen',
};
const STATUS: [string, string][] = [['erwerbstaetig', 'erwerbstätig'], ['arbeitslos', 'arbeitslos'], ['pension', 'in Pension'], ['student', 'studierend'],
  ['schueler', 'Schüler/in'], ['kindergarten', 'Kindergarten'], ['kleinkind', 'Kleinkind'], ['haushalt', 'Haushalt, sonstige']];
const gruppeVon = (b: string) => GRUPPEN.find((g) => g.branchen.includes(b)) ?? GRUPPEN[4];
const zahl = (x: number) => Math.round(x).toLocaleString('de-AT');
const proz = (x: number) => (100 * x).toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' %';

function balken(eintraege: [string, number, string][], summe: number): string {
  const max = Math.max(...eintraege.map((e) => e[1]), 1);
  return '<div class="balken">' + eintraege.map(([t, v, f]) =>
    `<div title="${esc(t)}: ${zahl(v)} (${proz(v / Math.max(summe, 1))})"><span>${esc(t)}</span><b style="width:${(100 * v) / max}%;background:${f}"></b><em>${zahl(v)}</em></div>`).join('') + '</div>';
}

function bericht(titel: string, g: GemArbeit): string {
  const grp = GRUPPEN.map((x) => [x.titel, x.branchen.reduce((s, b) => s + (g.branchen[b] ?? 0), 0), x.farbe] as [string, number, string]);
  const st = STATUS.map(([k, t]) => [t, g.status[k] ?? 0, '#257de0'] as [string, number, string]);
  const ew = Object.values(g.status).reduce((a, b) => a + b, 0);
  return `<h4>${esc(titel)}</h4><table class="tab">
    <tr><td>Arbeitsplätze</td><td>${zahl(g.arbeitsplaetze)} in ${zahl(g.betriebe)} Betrieben (${zahl(g.betriebe_osm)} aus OSM)</td></tr>
    <tr><td>Erwerbstätige (Wohnort)</td><td>${zahl(g.erwerbstaetige)}</td></tr>
    <tr><td>arbeiten in der Gemeinde</td><td>${zahl(g.binnen)} (${proz(g.binnen / Math.max(g.erwerbstaetige, 1))})</td></tr>
    <tr><td>Auspendler</td><td>${zahl(g.auspendler_im_gebiet)} ins Gebiet, ${zahl(g.auspendler_nach_aussen)} nach außen</td></tr>
    <tr><td>Einpendler</td><td>${zahl(g.einpendler_im_gebiet)} aus dem Gebiet, ${zahl(g.einpendler_von_aussen)} von außen</td></tr></table>
    <h4>Arbeitsplätze nach Branchengruppe</h4>${balken(grp, g.arbeitsplaetze)}
    <h4>Bevölkerung nach Erwerbsstatus</h4>${balken(st, ew)}`;
}

export const arbeit: Ansicht = {
  id: 'arbeit', titel: 'Arbeit', ebenen: ['arbeit'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'arbeit'),
  async an(k) {
    const a = await laden<Arbeit>(k.m, 'arbeit.json');
    const herl = await herleitungLaden(k.m);
    // Pendlerströme als Linien zwischen den Schwerpunkten der Arbeitsplätze
    const linien = a.stroeme.filter((s) => a.mitte[s.von] && a.mitte[s.nach]).map((s) => ({ type: 'Feature' as const,
      properties: { personen: s.personen, text: `${s.von} → ${s.nach}: ${zahl(s.personen)}` },
      geometry: { type: 'LineString' as const, coordinates: [a.mitte[s.von], a.mitte[s.nach]] } }));
    quelle(k.karte, 'ans-arb-str', { type: 'geojson', data: { type: 'FeatureCollection', features: linien } });
    const max = Math.max(...a.stroeme.map((s) => s.personen), 1);
    k.karte.addLayer({ id: 'ans-arb-str', type: 'line', source: 'ans-arb-str', layout: { 'line-cap': 'round' },
      paint: { 'line-color': '#5b6670', 'line-opacity': 0.45, 'line-width': ['interpolate', ['linear'], ['get', 'personen'], 10, 1, max, 14] } });
    k.karte.addSource('ans-arb-b', { type: 'vector', url: 'pmtiles://' + absolut(modellPfad(k.m.id, 'betriebe.pmtiles')) });
    const farbe = ['match', ['get', 'branche'], ...GRUPPEN.flatMap((g) => g.branchen.flatMap((b) => [b, g.farbe])), '#999'];
    k.karte.addLayer({ id: 'ans-arb-b', type: 'circle', source: 'ans-arb-b', 'source-layer': 'betriebe',
      paint: { 'circle-color': farbe as never, 'circle-opacity': 0.85, 'circle-stroke-color': '#fff', 'circle-stroke-width': 0.8,
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 11, ['interpolate', ['linear'], ['sqrt', ['get', 'arbeitsplaetze']], 1, 1.5, 30, 9],
          16, ['interpolate', ['linear'], ['sqrt', ['get', 'arbeitsplaetze']], 1, 4, 30, 24]] as never } });
    k.legende.innerHTML = `<div><b>Betriebe</b> nach Branchengruppe, Fläche ∝ Arbeitsplätze; Linien: Pendler zwischen Gemeinden (ab 10)</div>
      <div class="leg-reihe">${GRUPPEN.map((g) => `<span><i style="background:${g.farbe}"></i>${esc(g.titel)}</span>`).join('')}</div>
      <div class="leg-notiz">Betriebe aus OSM und synthetisch auf der Nichtwohnfläche; Arbeitsplätze je Gemeinde ${k.m.land === 'AT' ? 'amtlich' : 'geschätzt'}.</div>`;
    const panel = document.createElement('div');
    const gesamt: GemArbeit = Object.values(a.gemeinden).reduce((s, g) => {
      for (const key of ['arbeitsplaetze', 'betriebe', 'betriebe_osm', 'erwerbstaetige', 'binnen', 'auspendler_im_gebiet', 'auspendler_nach_aussen',
        'einpendler_im_gebiet', 'einpendler_von_aussen'] as const) s[key] += g[key];
      for (const [b, v] of Object.entries(g.branchen)) s.branchen[b] = (s.branchen[b] ?? 0) + v;
      for (const [b, v] of Object.entries(g.status)) s.status[b] = (s.status[b] ?? 0) + v;
      return s;
    }, { arbeitsplaetze: 0, betriebe: 0, betriebe_osm: 0, erwerbstaetige: 0, binnen: 0, auspendler_im_gebiet: 0, auspendler_nach_aussen: 0,
      einpendler_im_gebiet: 0, einpendler_von_aussen: 0, branchen: {}, status: {} } as GemArbeit);
    const zeigen = (v: string) => {
      panel.innerHTML = v === 'gesamt' ? bericht('Ganzes Gebiet', gesamt) + `<p class="klein">Arbeitsweg (Luftlinie) Median ${a.gesamt.arbeitsweg_km_median.toLocaleString('de-AT')} km.</p>`
        : bericht('Gemeinde ' + v, a.gemeinden[v]);
    };
    k.steuerung.appendChild(auswahl('Gebiet', [['gesamt', 'Ganzes Gebiet'], ...Object.keys(a.gemeinden).sort().map((n) => [n, n] as [string, string])], 'gesamt', zeigen));
    k.steuerung.appendChild(panel); zeigen('gesamt');
    k.karte.on('click', 'ans-arb-b', async (e: MapLayerMouseEvent) => {
      const p = e.features?.[0]?.properties; if (!p) return;
      const kopf = `<p class="lage">${esc(p.typ)}${p.name ? ' · ' + esc(p.name) : ''}</p><table class="tab">
        <tr><td>Branche</td><td><span style="color:${gruppeVon(p.branche).farbe}">●</span> ${esc(BRANCHE[p.branche] ?? p.branche)} (${esc(p.branche)})</td></tr>
        <tr><td>Arbeitsplätze</td><td>${p.arbeitsplaetze}: ${p.besetzt} aus dem Gebiet, ${p.einpendler} Einpendler von außen</td></tr>
        ${p.oeffnungszeiten ? `<tr><td>Öffnungszeiten</td><td>${esc(p.oeffnungszeiten)}</td></tr>` : ''}
        <tr><td>Gemeinde</td><td>${esc(p.gemeinde)}</td></tr><tr><td>Herkunft</td><td>${p.quelle === 'osm' ? 'OpenStreetMap' : 'synthetisch (Nichtwohnfläche)'}</td></tr></table>`
        + bilanzHtml(p, herl);
      k.inspektor(p.name || p.typ, kopf);
      if (!(await serverDa())) { k.inspektor(p.name || p.typ, kopf + '<p class="klein">Die Beschäftigten zeigt die App mit dem lokalen Server (stadtsim-server).</p>'); return; }
      const r = await fetch(`api/betrieb/${encodeURIComponent(k.m.id)}/${p.id}`);
      if (!r.ok) return;
      const d = await r.json() as { beschaeftigte: { alter: number; geschlecht: number }[] };
      const al = d.beschaeftigte.map((x) => x.alter);
      const mittel = al.length ? al.reduce((s, x) => s + x, 0) / al.length : 0;
      k.inspektor(p.name || p.typ, kopf + `<h4>Beschäftigte aus dem Gebiet (synthetisch)</h4><p>${d.beschaeftigte.length} Personen, ${d.beschaeftigte.filter((x) => x.geschlecht === 2).length} Frauen, `
        + `Durchschnittsalter ${mittel.toLocaleString('de-AT', { maximumFractionDigits: 1 })} J.</p><div class="klein">${d.beschaeftigte.slice(0, 60)
          .map((x) => `${x.geschlecht === 2 ? '♀' : '♂'} ${x.alter}`).join(' · ')}${d.beschaeftigte.length > 60 ? ' …' : ''}</div>`);
    });
    k.karte.on('click', 'ans-arb-str', (e: MapLayerMouseEvent) => {
      const p = e.features?.[0]?.properties; if (p) k.inspektor('Pendlerstrom', `<p>${esc(p.text)} Personen (synthetisch)</p>`);
    });
  },
  aus(k) { entfernen(k.karte, 'ans-arb'); },
};
