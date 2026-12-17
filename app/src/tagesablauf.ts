// Tagesablauf einer Person (nur mit lokalem Server): Aktivitäten, Wege mit Verkehrsmittel, Autofahrten auf ihrer simulierten
// Route. Im Inspektor als Zeitleiste und Liste, auf der Karte als Orte und Wege.
import type { Map as Karte } from 'maplibre-gl';
import { serverDa } from './daten';
import { quelle, entfernen, esc } from './ansichten/basis';

interface Aktivitaet { nr: number; aktivitaet: string; ort: string; lon: number | null; lat: number | null; beginn_min: number; ende_min: number }
interface Weg { nr: number; zweck: string; abfahrt_min: number; dauer_min: number; modus: string; luftlinie_km: number;
  von: [number, number] | null; nach: [number, number] | null; route: [number, number][] | null }
interface Antwort { person: { id: number; alter: number; geschlecht: number; status: string; betrieb: number } | null; plan: Aktivitaet[]; wege: Weg[] }

export const AKTIVITAET: Record<string, string> = { H: 'Wohnung', A: 'Arbeit', B: 'Bildung', E: 'Einkauf', R: 'Erledigung', F: 'Freizeit', V: 'Besuch' };
// Verkehrsmittel: geprüfte Palette, Plätze 1–5 in fester Reihenfolge (Linien: benachbarte Paare)
export const MODUS: Record<string, [string, string]> = {
  auto: ['Auto', '#257de0'], oev: ['Öffis', '#f47230'], rad: ['Rad', '#00b894'], fuss: ['zu Fuß', '#f2a600'], mitfahrer: ['Mitfahrt', '#ee7fac'],
};
const STATUS: Record<string, string> = { erwerbstaetig: 'erwerbstätig', arbeitslos: 'arbeitslos', schueler: 'Schüler/in', student: 'Student/in',
  pension: 'in Pension', haushalt: 'im Haushalt', kindergarten: 'Kindergarten', kleinkind: 'Kleinkind' };
const uhr = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

export async function personLaden(stadt: string, id: number): Promise<Antwort | null> {
  if (!(await serverDa())) return null;
  const r = await fetch(`api/person/${encodeURIComponent(stadt)}/${id}`);
  return r.ok ? ((await r.json()) as Antwort) : null;
}

/** Zeitleiste 0–24 Uhr: Aktivitäten grau mit Kürzel, Wege farbig nach Verkehrsmittel. */
function zeitleiste(a: Antwort): string {
  const B = 300, H = 46, x = (m: number) => 4 + ((B - 8) * Math.min(Math.max(m, 0), 1440)) / 1440;
  let s = `<svg viewBox="0 0 ${B} ${H}" width="100%" role="img" aria-label="Tagesablauf">`;
  for (const p of a.plan) {
    const e = p.ende_min < 0 ? 1440 : p.ende_min; const w = x(e) - x(p.beginn_min);
    s += `<rect x="${x(p.beginn_min)}" y="8" width="${Math.max(w - 1, 0.5)}" height="18" rx="3" fill="${p.aktivitaet === 'H' ? '#e6e6e6' : '#c9c9c9'}"><title>${uhr(p.beginn_min)}–${uhr(e)} ${esc(AKTIVITAET[p.aktivitaet] ?? p.aktivitaet)}</title></rect>`;
    if (w > 14) s += `<text x="${x(p.beginn_min) + w / 2}" y="21" font-size="8.5" text-anchor="middle" fill="#333">${esc(p.aktivitaet)}</text>`;
  }
  for (const w of a.wege) {
    const f = MODUS[w.modus]?.[1] ?? '#666';
    s += `<rect x="${x(w.abfahrt_min)}" y="4" width="${Math.max(x(w.abfahrt_min + w.dauer_min) - x(w.abfahrt_min), 2.5)}" height="26" rx="2" fill="${f}"><title>${uhr(w.abfahrt_min)} ${esc(MODUS[w.modus]?.[0] ?? w.modus)}, ${w.dauer_min} min</title></rect>`;
  }
  for (const h of [0, 6, 12, 18, 24]) s += `<text x="${x(h * 60)}" y="${H - 4}" font-size="8" text-anchor="${h === 0 ? 'start' : h === 24 ? 'end' : 'middle'}" fill="#666">${h}</text>`;
  return s + '</svg>';
}

export function tagesablaufHtml(a: Antwort): string {
  const p = a.person;
  const kopf = p ? `<p class="lage">${p.geschlecht === 2 ? '♀' : '♂'} ${p.alter} Jahre, ${esc(STATUS[p.status] ?? p.status)}${p.betrieb >= 0 ? `, Betrieb ${p.betrieb}` : ''}</p>` : '';
  const genutzt = [...new Set(a.wege.map((w) => w.modus))];
  const zeilen: string[] = [];
  let wi = 0;
  for (const akt of a.plan) {
    const e = akt.ende_min < 0 ? null : akt.ende_min;
    zeilen.push(`<tr><td>${uhr(akt.beginn_min)}${e != null ? '–' + uhr(e) : ''}</td><td>${esc(AKTIVITAET[akt.aktivitaet] ?? akt.aktivitaet)}${akt.lon == null ? ' (außerhalb)' : ''}</td></tr>`);
    const w = a.wege[wi];
    if (w && e != null) {
      zeilen.push(`<tr class="klein"><td></td><td><i class="punkt" style="background:${MODUS[w.modus]?.[1] ?? '#666'}"></i>${esc(MODUS[w.modus]?.[0] ?? w.modus)}, ${w.dauer_min} min, ${w.luftlinie_km.toLocaleString('de-AT', { maximumFractionDigits: 1 })} km Luftlinie${w.route ? ', simulierte Route' : ''}</td></tr>`);
      wi++;
    }
  }
  return `${kopf}<h4>Tagesablauf (Werktag)</h4>${zeitleiste(a)}
    <div class="leg-reihe">${genutzt.map((m) => `<span><i style="background:${MODUS[m]?.[1] ?? '#666'}"></i>${esc(MODUS[m]?.[0] ?? m)}</span>`).join('')}</div>
    <table class="tab">${zeilen.join('')}</table>
    <p class="klein">Aktivitätenkette und Verkehrsmittelwahl aus Phase D (synthetisch). Wege ohne Auto als gerade Linie zwischen den Orten.</p>`;
}

/** Orte und Wege einer Person auf der Karte (Ebenen „pers-…“), vorige Person wird ersetzt. */
export function tagesablaufKarte(karte: Karte, a: Antwort) {
  entfernen(karte, 'pers');
  const wege = a.wege.filter((w) => w.route || (w.von && w.nach)).map((w) => ({ type: 'Feature' as const,
    geometry: { type: 'LineString' as const, coordinates: w.route ?? [w.von!, w.nach!] }, properties: { m: w.modus, r: !!w.route } }));
  const orte = a.plan.filter((p) => p.lon != null).map((p) => ({ type: 'Feature' as const,
    geometry: { type: 'Point' as const, coordinates: [p.lon!, p.lat!] }, properties: { a: p.aktivitaet } }));
  quelle(karte, 'pers', { type: 'geojson', data: { type: 'FeatureCollection', features: [...wege, ...orte] } });
  const farbe = ['match', ['get', 'm'], ...Object.entries(MODUS).flatMap(([k, v]) => [k, v[1]]), '#666'];
  karte.addLayer({ id: 'pers-ring', type: 'line', source: 'pers', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#fff', 'line-width': 7 } });
  karte.addLayer({ id: 'pers-route', type: 'line', source: 'pers', filter: ['all', ['==', ['geometry-type'], 'LineString'], ['get', 'r']],
    paint: { 'line-color': farbe as never, 'line-width': 3.5 } });
  karte.addLayer({ id: 'pers-weg', type: 'line', source: 'pers', filter: ['all', ['==', ['geometry-type'], 'LineString'], ['!', ['get', 'r']]],
    paint: { 'line-color': farbe as never, 'line-width': 3, 'line-dasharray': [2, 1.5] } });
  karte.addLayer({ id: 'pers-ort', type: 'circle', source: 'pers', filter: ['==', ['geometry-type'], 'Point'],
    paint: { 'circle-radius': 9, 'circle-color': '#22262b', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
  karte.addLayer({ id: 'pers-text', type: 'symbol', source: 'pers', filter: ['==', ['geometry-type'], 'Point'],
    layout: { 'text-field': ['get', 'a'], 'text-size': 11, 'text-font': ['Noto Sans Bold'], 'text-allow-overlap': true }, paint: { 'text-color': '#fff' } });
}
