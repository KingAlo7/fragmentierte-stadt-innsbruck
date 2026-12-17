// Ansicht Wohnen (Phase F): Marktmiete, Kaufpreis, Bodenwert, Baujahr, Eigentümer, Leerstand und Straßenlärm je Wohngebäude;
// Umzüge eines Jahres als Linien; Inspektor mit den Wohnungen (Rechtsverhältnis, Miete, Mietdauer; Wohnungen mit lokalem Server).
import type { ExpressionSpecification, GeoJSONSourceSpecification, MapLayerMouseEvent } from 'maplibre-gl';
import { modellPfad, absolut, laden, serverDa, type ModellMeta } from '../daten';
import { BLAU5, UNERREICHT } from '../farben';
import { titel as gebaeudeTitel } from '../gebaeude';
import { type Ansicht, quelle, entfernen, unterBeschriftung, auswahl, esc } from './basis';

interface Markt {
  wohnungen: number; bewohnt: number; leer: number; leerstand_prozent: number;
  rechtsverhaeltnis_prozent: Record<string, number>; miete_m2_mittel: Record<string, number>;
  marktmiete_m2_median: number; preis_m2_median: number;
  stufen: Record<string, number[]>; baujahr_quelle?: Record<string, number>;
  bodenwert_gegen_baugrund?: { rangkorrelation: number; median_verhaeltnis: number; mittlere_abweichung_prozent: number; gemeinden: { gemeinde: string; bodenwert_sim: number; baugrund_amtlich: number }[] };
  miete_gegen_zensus?: { korrelation: number; mittlere_abweichung_prozent: number; zellen: number };
  umzuege?: { simuliert_je_1000: Record<string, number>; amtlich?: { je_1000: Record<string, number>; quelle: string }; jahre: { jahr: number; umzuege: number; marktmiete_mittel: number }[] };
  umzuege_linien?: [number, number, number, number, number][];
}

const RV: [string, string, string][] = [   // Schlüssel, Titel, Farbe (Kategorienpalette)
  ['hauseigentum', 'Hauseigentum', '#257de0'], ['wohnungseigentum', 'Wohnungseigentum', '#6a4ce2'], ['miete', 'private Miete', '#f47230'],
  ['genossenschaft', 'Genossenschaft', '#00b894'], ['gemeinde', 'Gemeindewohnung', '#008a17'], ['sonstige', 'sonstige', '#f2a600']];
const EIGENTUEMER: [string, string, string][] = [['gemeinde', 'Gemeinde', '#008a17'], ['genossenschaft', 'Genossenschaft', '#00b894'], ['privat', 'privat', '#c9c9c9']];
const zahl = (x: number, d = 0) => x.toLocaleString('de-AT', { maximumFractionDigits: d, minimumFractionDigits: d });
const euro = (x: number, d = 0) => `${zahl(x, d)} €`;

interface Mass { titel: string; feld: string; einheit: string; grenzen: (m: Markt) => number[]; text: (x: number) => string }
const MASSE: Record<string, Mass> = {
  marktmiete_m2: { titel: 'Marktmiete (Neuvertrag)', feld: 'marktmiete_m2', einheit: '€ je m² und Monat, netto', grenzen: (m) => m.stufen.marktmiete_m2 ?? [], text: (x) => zahl(x, 2) },
  preis_m2: { titel: 'Kaufpreis', feld: 'preis_m2', einheit: '€ je m² Wohnfläche', grenzen: (m) => m.stufen.preis_m2 ?? [], text: (x) => zahl(x) },
  bodenwert_m2: { titel: 'Bodenwert', feld: 'bodenwert_m2', einheit: '€ je m² Grund', grenzen: (m) => m.stufen.bodenwert_m2 ?? [], text: (x) => zahl(x) },
  baujahr: { titel: 'Baujahr', feld: 'baujahr', einheit: 'Jahr (Österreich: geschätzt)', grenzen: () => [1919, 1961, 1991, 2011], text: (x) => String(x) },
  laerm_db: { titel: 'Straßenlärm', feld: 'laerm_db', einheit: 'dB (Lden, aus der Verkehrssimulation)', grenzen: () => [45, 55, 60, 65], text: (x) => String(x) },
  leer: { titel: 'Leerstand', feld: 'leer', einheit: 'Wohnungen ohne Haushalt (Nebenwohnsitz, leer)', grenzen: () => [1, 2, 4, 8], text: (x) => String(x) },
};

function stufenFarbe(feld: string, g: number[]): ExpressionSpecification {
  return ['case', ['<=', ['coalesce', ['get', feld], 0], 0], UNERREICHT,
    ['step', ['get', feld], BLAU5[0], g[0], BLAU5[1], g[1], BLAU5[2], g[2], BLAU5[3], g[3], BLAU5[4]]] as unknown as ExpressionSpecification;
}

function legende(el: HTMLElement, titel: string, eintraege: [string, string][], notiz: string) {
  el.innerHTML = `<div><b>${esc(titel)}</b></div><div class="leg-reihe">${eintraege.map(([f, t]) => `<span><i style="background:${f}"></i>${esc(t)}</span>`).join('')}</div>`
    + `<div class="leg-notiz">${notiz}</div>`;
}

function balken(eintraege: [string, number, string][]): string {
  const max = Math.max(...eintraege.map((e) => e[1]), 1);
  return '<div class="balken">' + eintraege.map(([t, v, f]) =>
    `<div title="${esc(t)}: ${zahl(v, 1)} %"><span>${esc(t)}</span><b style="width:${(100 * v) / max}%;background:${f}"></b><em>${zahl(v, 1)} %</em></div>`).join('') + '</div>';
}

function bericht(m: Markt): string {
  const rv = RV.filter(([k]) => m.rechtsverhaeltnis_prozent[k] != null).map(([k, t, f]) => [t, m.rechtsverhaeltnis_prozent[k], f] as [string, number, string]);
  const mm = m.miete_m2_mittel;
  let html = `<table class="tab">
    <tr><td>Wohnungen</td><td class="zahl">${zahl(m.wohnungen)}</td></tr>
    <tr><td>ohne Haushalt</td><td class="zahl">${zahl(m.leerstand_prozent, 1)} %</td></tr>
    <tr><td>Marktmiete (Median)</td><td class="zahl">${euro(m.marktmiete_m2_median, 2)}/m²</td></tr>
    <tr><td>Kaufpreis (Median)</td><td class="zahl">${euro(m.preis_m2_median)}/m²</td></tr></table>
    <h4>Rechtsverhältnis der Haushalte</h4>${balken(rv)}
    <h4>Bezahlte Nettomiete je m²</h4><table class="tab">${Object.entries(mm).map(([k, v]) => `<tr><td>${esc(RV.find((r) => r[0] === k)?.[1] ?? k)}</td><td class="zahl">${euro(v, 2)}</td></tr>`).join('')}</table>`;
  const bw = m.bodenwert_gegen_baugrund;
  if (bw) html += `<h4>Prüfung Bodenwert</h4><p class="klein">Gegen die Baugrundpreise je Gemeinde (Statistik Austria, nicht im Modell):
    Rangkorrelation ${zahl(bw.rangkorrelation, 2)}, Median simuliert/amtlich ${zahl(bw.median_verhaeltnis, 2)}, mittlere Abweichung ${zahl(bw.mittlere_abweichung_prozent)} %.</p>`;
  const mz = m.miete_gegen_zensus;
  if (mz) html += `<h4>Prüfung Mieten</h4><p class="klein">Je 100-m-Zelle gegen die Zensus-Nettokaltmiete: Korrelation ${zahl(mz.korrelation, 2)},
    mittlere Abweichung ${zahl(mz.mittlere_abweichung_prozent)} % (${zahl(mz.zellen)} Zellen).</p>`;
  const u = m.umzuege;
  if (u) {
    const a = u.amtlich?.je_1000;
    const z = (k: string, t: string) => `<tr><td>${t}</td><td class="zahl">${zahl(u.simuliert_je_1000[k], 1)}</td><td class="zahl">${a ? zahl(a[k], 1) : '–'}</td></tr>`;
    html += `<h4>Umzüge je 1 000 Einwohner und Jahr</h4><table class="tab"><tr><th></th><th class="zahl">simuliert</th><th class="zahl">amtlich</th></tr>
      ${z('innerhalb_gemeinde', 'in der Gemeinde')}${z('zwischen_gemeinden_im_gebiet', 'zwischen Gemeinden')}${z('weg_aus_dem_gebiet', 'Wegzug (angenommen)')}</table>
      <p class="klein">${u.jahre.length} simulierte Jahre im Rechenkern; Marktmiete im Mittel ${euro(u.jahre[0].marktmiete_mittel, 2)} → ${euro(u.jahre[u.jahre.length - 1].marktmiete_mittel, 2)} je m².
      ${a ? 'Amtlich: ' + esc(u.amtlich!.quelle) + '.' : ''}</p>`;
  }
  return html;
}

interface WohnungInfo { id: number; flaeche_m2: number; haushalt: number; rechtsverhaeltnis: string; mietdauer: number | null; miete_m2: number | null; marktmiete_m2: number; preis_m2: number }

async function inspektor(k: Parameters<Ansicht['an']>[0], m: Markt, p: Record<string, unknown>) {
  const t = gebaeudeTitel(p);
  const wert = (f: string) => Number(p[f] ?? 0);
  const eig = EIGENTUEMER.find(([x]) => x === p.eigentuemer)?.[1] ?? '–';
  const kopf = `<table class="tab">
    <tr><td>Baujahr</td><td>${wert('baujahr') || '–'}${m.baujahr_quelle?.mikrozensus && p.baujahr ? ' <span class="klein">(geschätzt)</span>' : ''}</td></tr>
    <tr><td>Eigentümer</td><td>${esc(eig)}</td></tr>
    <tr><td>Marktmiete</td><td>${wert('marktmiete_m2') ? euro(wert('marktmiete_m2'), 2) + '/m²' : '–'}</td></tr>
    <tr><td>Kaufpreis</td><td>${wert('preis_m2') ? euro(wert('preis_m2')) + '/m²' : '–'}</td></tr>
    <tr><td>Bodenwert</td><td>${wert('bodenwert_m2') ? euro(wert('bodenwert_m2')) + '/m² Grund' : '–'}</td></tr>
    <tr><td>Straßenlärm</td><td>${wert('laerm_db') ? wert('laerm_db') + ' dB' : '–'}</td></tr>
    <tr><td>Wohnungen</td><td>${wert('wohnungen')}, davon ohne Haushalt ${wert('leer')}</td></tr></table>`;
  k.inspektor(t, kopf + '<p class="klein">Wohnungen werden geladen …</p>');
  let liste = '<p class="klein">Die einzelnen Wohnungen zeigt die App mit dem lokalen Server (stadtsim-server).</p>';
  if (await serverDa()) {
    const r = await fetch(`api/gebaeude/${encodeURIComponent(k.m.id)}/${p.id}`);
    const w: WohnungInfo[] = r.ok ? (await r.json()).wohnungen ?? [] : [];
    if (w.length) {
      const name = (rv: string) => RV.find(([x]) => x === rv)?.[1] ?? (rv === 'leer' ? 'ohne Haushalt' : rv);
      liste = `<h4>Wohnungen</h4><table class="tab erreich"><tr><th>Fläche</th><th>Rechtsverhältnis</th><th>Miete/m²</th><th>seit</th></tr>` +
        w.sort((a, b) => b.flaeche_m2 - a.flaeche_m2).slice(0, 60).map((x) => `<tr><td class="zahl">${zahl(x.flaeche_m2)} m²</td><td>${esc(name(x.rechtsverhaeltnis))}</td>
          <td class="zahl">${x.miete_m2 != null ? euro(x.miete_m2, 2) : '–'}</td><td class="zahl">${x.mietdauer != null ? zahl(x.mietdauer, 0) + ' J.' : '–'}</td></tr>`).join('') +
        `</table>${w.length > 60 ? `<p class="klein">… und ${w.length - 60} weitere.</p>` : ''}<p class="klein">Miete = bezahlte Nettomiete; „seit“ = Mietdauer in Jahren.</p>`;
    }
  }
  k.inspektor(t, kopf + liste);
}

export const wohnen: Ansicht = {
  id: 'wohnungsmarkt', titel: 'Wohnen', ebenen: ['wohnungsmarkt'],
  verfuegbar: (m: ModellMeta) => m.ebenen.some((e) => e.id === 'wohnungsmarkt'),
  async an(k) {
    const m = await laden<Markt>(k.m, 'wohnungsmarkt.json');
    const vor = unterBeschriftung(k.karte);
    k.karte.addSource('ans-wm', { type: 'vector', url: 'pmtiles://' + absolut(modellPfad(k.m.id, 'gebaeude.pmtiles')) });
    k.karte.addLayer({ id: 'ans-wm-sonst', type: 'fill', source: 'ans-wm', 'source-layer': 'gebaeude', minzoom: 12,
      filter: ['<=', ['coalesce', ['get', 'wohnungen'], 0], 0], paint: { 'fill-color': '#e4e2dd', 'fill-opacity': 0.8 } }, vor);
    k.karte.addLayer({ id: 'ans-wm', type: 'fill', source: 'ans-wm', 'source-layer': 'gebaeude', minzoom: 12,
      filter: ['>', ['coalesce', ['get', 'wohnungen'], 0], 0], paint: { 'fill-color': UNERREICHT, 'fill-opacity': 0.9, 'fill-outline-color': 'rgba(255,255,255,0.5)' } }, vor);
    const linien: GeoJSONSourceSpecification = { type: 'geojson', data: { type: 'FeatureCollection', features: (m.umzuege_linien ?? []).map(([a, b, c, d, p]) =>
      ({ type: 'Feature' as const, properties: { p }, geometry: { type: 'LineString' as const, coordinates: [[a, b], [c, d]] } })) } };
    quelle(k.karte, 'ans-wm-umzug', linien);
    k.karte.addLayer({ id: 'ans-wm-umzug', type: 'line', source: 'ans-wm-umzug', layout: { visibility: 'none' },
      paint: { 'line-color': '#ec4647', 'line-opacity': 0.18, 'line-width': ['interpolate', ['linear'], ['get', 'p'], 1, 0.5, 5, 1.6] } });
    if (k.karte.getPitch() > 10) k.karte.easeTo({ pitch: 0 });
    if (k.karte.getZoom() < 12.5) k.karte.easeTo({ zoom: 13, center: k.m.mitte });

    const setzen = (was: string) => {
      if (was === 'eigentuemer') {
        k.karte.setPaintProperty('ans-wm', 'fill-color', ['match', ['get', 'eigentuemer'], ...EIGENTUEMER.flatMap(([x, , f]) => [x, f]), UNERREICHT] as never);
        legende(k.legende, 'Eigentümer der Wohngebäude', EIGENTUEMER.map(([, t, f]) => [f, t]),
          'Gemeinde- und Genossenschaftshäuser nach Mikrozensus und Bauperiode zugeordnet (Österreich); Deutschland ohne Aufteilung.');
        return;
      }
      const ms = MASSE[was]; const g = ms.grenzen(m);
      k.karte.setPaintProperty('ans-wm', 'fill-color', stufenFarbe(ms.feld, g) as never);
      const t = ms.text;
      legende(k.legende, `${ms.titel}: ${ms.einheit}`, [[BLAU5[0], `unter ${t(g[0])}`], [BLAU5[1], `${t(g[0])}–${t(g[1])}`], [BLAU5[2], `${t(g[1])}–${t(g[2])}`],
        [BLAU5[3], `${t(g[2])}–${t(g[3])}`], [BLAU5[4], `ab ${t(g[3])}`], [UNERREICHT, 'kein Wert']],
        was === 'baujahr' ? 'Österreich: Verteilung je Gemeinde aus dem Mikrozensus, welches Gebäude alt ist, nur geschätzt. Deutschland: Zensus-Gitter.'
          : was === 'laerm_db' ? 'Einfache Ausbreitung von allen simulierten Straßen; noch nicht gegen amtliche Lärmkarten geprüft.'
            : 'Klassen: Fünftel der Wohngebäude. Werte je Gebäude = Mittel seiner Wohnungen; amtliches Niveau, Lage nach dem Lagemodell.');
    };
    const optionen: [string, string][] = [...Object.entries(MASSE).map(([k_, v]) => [k_, v.titel] as [string, string]), ['eigentuemer', 'Eigentümer']];
    k.steuerung.appendChild(auswahl('Zeigen', optionen, 'marktmiete_m2', setzen));
    const um = document.createElement('label'); um.className = 'schalter';
    um.innerHTML = `<input type="checkbox"><span>Umzüge im 1. Jahr (Stichprobe ${zahl(m.umzuege_linien?.length ?? 0)})</span>`;
    um.querySelector('input')!.onchange = (e) => k.karte.setLayoutProperty('ans-wm-umzug', 'visibility', (e.target as HTMLInputElement).checked ? 'visible' : 'none');
    if (m.umzuege_linien?.length) k.steuerung.appendChild(um);
    const info = document.createElement('div'); info.innerHTML = bericht(m);
    k.steuerung.appendChild(info);
    k.karte.on('click', 'ans-wm', (e: MapLayerMouseEvent) => { const p = e.features?.[0]?.properties; if (p) inspektor(k, m, p as Record<string, unknown>); });
    k.karte.on('mouseenter', 'ans-wm', () => (k.karte.getCanvas().style.cursor = 'pointer'));
    k.karte.on('mouseleave', 'ans-wm', () => (k.karte.getCanvas().style.cursor = ''));
    setzen('marktmiete_m2');
  },
  aus(k) { entfernen(k.karte, 'ans-wm'); },
};
