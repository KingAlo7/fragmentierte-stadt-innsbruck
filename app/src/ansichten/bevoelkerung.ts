// Ansicht Bevölkerung: synthetische Bevölkerung (Phase B) im 100-m-Raster, Alterspyramide und Haushalte je Gebiet.
import type { MapLayerMouseEvent } from 'maplibre-gl';
import { laden } from '../daten';
import { BLAU5 } from '../farben';
import { type Ansicht, entfernen, quelle, unterBeschriftung, auswahl, esc } from './basis';

interface Auswertung {
  personen: number; haushalte: number; anstalt: number; alter_mittel: number | null;
  pyramide: { m: number[]; w: number[] }; groessen: number[]; typen: Record<string, number>;
}
interface Bev {
  gesamt: Auswertung; gemeinden: Record<string, Auswertung>; stadtteile: Record<string, Auswertung>;
  raster: { spalten: string[]; zellen: [number, number, number, number, number, number][] };
  pruefung?: Record<string, number>;
}

const MANN = '#257de0', FRAU = '#f47230';
const TYPEN: [string, string][] = [['allein', 'Alleinlebend'], ['paar', 'Paar ohne Kinder'], ['paar_kinder', 'Paar mit Kindern'],
  ['alleinerziehend', 'Alleinerziehend'], ['mehrpersonen', 'Mehrpersonen (WG u. a.)']];
const zahl = (x: number) => Math.round(x).toLocaleString('de-AT');
const proz = (x: number) => (100 * x).toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' %';

// Merkmal je Zelle: [Titel, Wert aus der Zelle, Klassengrenzen (5 Klassen), Format]
const MERKMALE: Record<string, [string, (z: number[]) => number, number[], (x: number) => string]> = {
  dichte: ['Einwohner je ha', (z) => z[2], [10, 40, 80, 150], (x) => zahl(x)],
  unter18: ['Anteil unter 18', (z) => z[3] / z[2], [0.1, 0.15, 0.2, 0.25], proz],
  ab65: ['Anteil ab 65', (z) => z[4] / z[2], [0.1, 0.17, 0.24, 0.32], proz],
  alter: ['Durchschnittsalter', (z) => z[5], [36, 40, 44, 48], (x) => x.toLocaleString('de-AT', { maximumFractionDigits: 1 }) + ' J.'],
};

/** Alterspyramide (5-Jahres-Gruppen) als SVG; Männer links, Frauen rechts, gemeinsame Skala. */
function pyramide(a: Auswertung): string {
  const { m, w } = a.pyramide; const n = m.length; const max = Math.max(...m, ...w, 1);
  const B = 300, mitte = B / 2, zeile = 9, hoch = n * zeile + 18, halb = mitte - 22;
  let s = `<svg viewBox="0 0 ${B} ${hoch}" width="100%" role="img" aria-label="Alterspyramide">`;
  for (let i = 0; i < n; i++) {
    const y = hoch - 18 - (i + 1) * zeile; const gruppe = i === n - 1 ? '100+' : `${i * 5}–${i * 5 + 4}`;
    const lm = (m[i] / max) * halb, lw = (w[i] / max) * halb;
    s += `<rect x="${mitte - 20 - lm}" y="${y + 1}" width="${Math.max(lm, 0.5)}" height="${zeile - 2}" rx="2" fill="${MANN}"><title>${gruppe} Jahre, Männer: ${zahl(m[i])}</title></rect>`;
    s += `<rect x="${mitte + 20}" y="${y + 1}" width="${Math.max(lw, 0.5)}" height="${zeile - 2}" rx="2" fill="${FRAU}"><title>${gruppe} Jahre, Frauen: ${zahl(w[i])}</title></rect>`;
    if (i % 2 === 0) s += `<text x="${mitte}" y="${y + zeile - 1.5}" font-size="7.5" text-anchor="middle" fill="#666">${i * 5}</text>`;
  }
  s += `<text x="4" y="${hoch - 4}" font-size="9" fill="#666">Männer ${zahl(m.reduce((x, y) => x + y, 0))}</text>`;
  s += `<text x="${B - 4}" y="${hoch - 4}" font-size="9" text-anchor="end" fill="#666">Frauen ${zahl(w.reduce((x, y) => x + y, 0))}</text></svg>`;
  return s;
}

function balken(eintraege: [string, number][], summe: number): string {
  const max = Math.max(...eintraege.map((e) => e[1]), 1);
  return '<div class="balken">' + eintraege.map(([t, v]) =>
    `<div title="${esc(t)}: ${zahl(v)} (${proz(v / Math.max(summe, 1))})"><span>${esc(t)}</span><b style="width:${(100 * v) / max}%;background:${BLAU5[2]}"></b><em>${proz(v / Math.max(summe, 1))}</em></div>`).join('') + '</div>';
}

function bericht(titel: string, a: Auswertung): string {
  const hh = a.haushalte;
  return `<h4>${esc(titel)}</h4>
    <table class="tab"><tr><td>Personen</td><td>${zahl(a.personen)}</td></tr><tr><td>Haushalte</td><td>${zahl(hh)} (Ø ${(hh ? (a.personen - a.anstalt) / hh : 0).toLocaleString('de-AT', { maximumFractionDigits: 2 })} Pers.)</td></tr>
    <tr><td>in Anstalten</td><td>${zahl(a.anstalt)}</td></tr><tr><td>Durchschnittsalter</td><td>${a.alter_mittel ?? '–'} J.</td></tr></table>
    <h4>Alterspyramide</h4><div class="leg-reihe"><span><i style="background:${MANN}"></i>Männer</span><span><i style="background:${FRAU}"></i>Frauen</span></div>${pyramide(a)}
    <h4>Haushaltsgröße</h4>${balken(a.groessen.map((v, i) => [i === 5 ? '6+ Personen' : `${i + 1} Person${i ? 'en' : ''}`, v] as [string, number]), hh)}
    <h4>Haushaltstyp</h4>${balken(TYPEN.map(([k, t]) => [t, a.typen[k] ?? 0] as [string, number]), hh)}`;
}

export const bevoelkerung: Ansicht = {
  id: 'bevoelkerung', titel: 'Bevölkerung', ebenen: ['bevoelkerung'],
  verfuegbar: (m) => m.ebenen.some((e) => e.id === 'bevoelkerung'),
  async an(k) {
    const b = await laden<Bev>(k.m, 'bevoelkerung.json');
    const kacheln = b.raster.zellen.map((z) => {
      const dy = 50 / 111320, dx = 50 / (111320 * Math.cos((z[1] * Math.PI) / 180));
      return { type: 'Feature' as const, properties: { z: JSON.stringify(z) }, geometry: { type: 'Polygon' as const,
        coordinates: [[[z[0] - dx, z[1] - dy], [z[0] + dx, z[1] - dy], [z[0] + dx, z[1] + dy], [z[0] - dx, z[1] + dy], [z[0] - dx, z[1] - dy]]] } };
    });
    let merkmal = 'dichte';
    const zeigen = () => {
      const [titel, wert, grenzen, fmt] = MERKMALE[merkmal];
      for (const f of kacheln) { const z = JSON.parse(f.properties.z); (f.properties as Record<string, unknown>).v = z[2] >= 5 || merkmal === 'dichte' ? wert(z) : null; }
      entfernen(k.karte, 'ans-bev');
      quelle(k.karte, 'ans-bev', { type: 'geojson', data: { type: 'FeatureCollection', features: kacheln } });
      k.karte.addLayer({ id: 'ans-bev', type: 'fill', source: 'ans-bev', filter: ['!=', ['get', 'v'], null],
        paint: { 'fill-color': ['step', ['get', 'v'], BLAU5[0], grenzen[0], BLAU5[1], grenzen[1], BLAU5[2], grenzen[2], BLAU5[3], grenzen[3], BLAU5[4]] as never,
          'fill-opacity': 0.8, 'fill-outline-color': 'rgba(255,255,255,0.6)' } }, unterBeschriftung(k.karte));
      const st = ['< ' + fmt(grenzen[0]), ...grenzen.slice(0, 3).map((g, i) => `${fmt(g)}–${fmt(grenzen[i + 1])}`), '≥ ' + fmt(grenzen[3])];
      k.legende.innerHTML = `<div><b>${esc(titel)}</b> je 100-m-Zelle</div><div class="leg-reihe">${st.map((t, i) => `<span><i style="background:${BLAU5[i]}"></i>${esc(t)}</span>`).join('')}</div>
        <div class="leg-notiz">Synthetische Bevölkerung (Startzustand der Simulation), aus amtlichem 100-m-Raster und Gemeindestatistik.${merkmal !== 'dichte' ? ' Zellen unter 5 Personen ausgeblendet.' : ''}</div>`;
    };
    k.steuerung.appendChild(auswahl('Merkmal', Object.entries(MERKMALE).map(([id, v]) => [id, v[0]] as [string, string]), merkmal, (v) => { merkmal = v; zeigen(); }));
    const panel = document.createElement('div');
    const gebiete: [string, string][] = [['gesamt', 'Ganzes Gebiet'], ...Object.keys(b.gemeinden).map((n) => ['g:' + n, 'Gemeinde ' + n] as [string, string]),
      ...Object.keys(b.stadtteile).map((n) => ['s:' + n, 'Stadtteil ' + n] as [string, string])];
    const gebiet = (v: string) => {
      const a = v === 'gesamt' ? b.gesamt : v.startsWith('g:') ? b.gemeinden[v.slice(2)] : b.stadtteile[v.slice(2)];
      panel.innerHTML = bericht(gebiete.find((g) => g[0] === v)?.[1] ?? '', a)
        + (b.pruefung && v === 'gesamt' ? `<p class="klein">Abweichung von den amtlichen Zielen: Alter × Geschlecht ${proz(b.pruefung.alter_geschlecht_abweichung)}, Haushaltsgrößen ${proz(b.pruefung.groessen_abweichung)}, Personen je Gebäude ${proz(b.pruefung.personen_je_gebaeude_abweichung)}.</p>` : '');
    };
    k.steuerung.appendChild(auswahl('Gebiet', gebiete, 'gesamt', gebiet));
    k.steuerung.appendChild(panel);
    gebiet('gesamt'); zeigen();
    k.karte.on('click', 'ans-bev', (e: MapLayerMouseEvent) => {
      const z = JSON.parse(String(e.features?.[0]?.properties?.z ?? 'null')); if (!z) return;
      k.inspektor('100-m-Zelle', `<table class="tab"><tr><td>Einwohner</td><td>${zahl(z[2])}</td></tr><tr><td>unter 18</td><td>${zahl(z[3])} (${proz(z[3] / z[2])})</td></tr>
        <tr><td>ab 65</td><td>${zahl(z[4])} (${proz(z[4] / z[2])})</td></tr><tr><td>Durchschnittsalter</td><td>${z[5]} J.</td></tr></table>
        <p class="klein">Für Haushalte und Personen einzelner Gebäude die Ebene „Gebäude (3D)“ einschalten und ein Gebäude anklicken.</p>`);
    });
  },
  aus(k) { entfernen(k.karte, 'ans-bev'); },
};
