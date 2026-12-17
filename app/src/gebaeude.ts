// Gebäude: Darstellung der (Misch-)Nutzung in 3D und Inspektor mit Adresse, Nutzungen und Haushalten.
// Mischnutzung: zwei Körper je Gebäude, unten die Nichtwohnnutzung (Gruppenfarbe), darüber der Wohnanteil.
import type { Map as Karte, MapLayerMouseEvent, ExpressionSpecification } from 'maplibre-gl';
import { gebaeudeDetail, type ModellMeta } from './daten';
import { esc, entfernen } from './ansichten/basis';
import { personLaden, tagesablaufHtml, tagesablaufKarte } from './tagesablauf';

export interface Gruppe { titel: string; farbe: string }
const STANDARD: Record<string, Gruppe> = { wohnen: { titel: 'Wohnen', farbe: '#f2a600' } };
export const gruppen = (m: ModellMeta): Record<string, Gruppe> => (m as unknown as { gebaeude_gruppen?: Record<string, Gruppe> }).gebaeude_gruppen ?? STANDARD;

const TYP: Record<string, string> = { allein: 'Alleinlebend', paar: 'Paar', paar_kinder: 'Paar mit Kindern', alleinerziehend: 'Alleinerziehend',
  mehrpersonen: 'Mehrpersonenhaushalt', anstalt: 'Anstalt (Heim)' };
const ROLLE: Record<string, string> = { elternteil: 'Elternteil', kind: 'Kind', partner: 'Partner/in', angehoerig: 'Angehörige/r', mitglied: 'Mitglied', allein: '', anstalt: '' };
const HQ: Record<string, string> = { gemessen: 'gemessen', geschosse: 'aus Geschoßen', geschaetzt: 'geschätzt', fehlt: 'unbekannt' };
const NEUTRAL = '#c9c9c9';

/** Zwei Extrusionsebenen (Nichtwohnen unten, Wohnen oben) auf einer Vektorquelle mit der Ebene „gebaeude“. */
export function gebaeudeEbenen(karte: Karte, m: ModellMeta, quelle: string, praefix: string, filter?: ExpressionSpecification, vor?: string) {
  const gr = gruppen(m);
  const farbeNw = ['match', ['get', 'gruppe_nw'], ...Object.entries(gr).flatMap(([k, v]) => [k, v.farbe]), NEUTRAL] as unknown as ExpressionSpecification;
  const h = ['coalesce', ['get', 'hoehe_m'], 3] as unknown as ExpressionSpecification;
  const w = ['coalesce', ['get', 'anteil_wohnen'], 0] as unknown as ExpressionSpecification;
  const grenze = ['*', h, ['-', 1, w]] as unknown as ExpressionSpecification;   // Höhe, bis zu der die Nichtwohnnutzung reicht
  const sichtbar = filter ?? (['literal', true] as unknown as ExpressionSpecification);
  karte.addLayer({ id: `${praefix}-nw`, type: 'fill-extrusion', source: quelle, 'source-layer': 'gebaeude', minzoom: 13,
    filter: ['all', ['<', w, 0.999], sichtbar] as unknown as ExpressionSpecification,
    paint: { 'fill-extrusion-color': farbeNw, 'fill-extrusion-height': grenze, 'fill-extrusion-opacity': 0.9 } }, vor);
  karte.addLayer({ id: `${praefix}-w`, type: 'fill-extrusion', source: quelle, 'source-layer': 'gebaeude', minzoom: 13,
    filter: ['all', ['>', w, 0.001], sichtbar] as unknown as ExpressionSpecification,
    paint: { 'fill-extrusion-color': gr.wohnen?.farbe ?? '#f2a600', 'fill-extrusion-base': grenze, 'fill-extrusion-height': h, 'fill-extrusion-opacity': 0.9 } }, vor);
  return [`${praefix}-nw`, `${praefix}-w`];
}

/** Nutzungen als Chips mit Gruppenfarbe (die Gruppe steht im Titel, nicht nur in der Farbe). */
export function nutzungenHtml(m: ModellMeta, p: Record<string, unknown>): string {
  const n = String(p.nutzungen ?? ''); if (!n) return '<p class="klein">Keine Nutzung bekannt (Nebengebäude, Garage o. Ä.).</p>';
  const kat = (m as unknown as { gebaeude_kategorien?: Record<string, [string, number]> }).gebaeude_kategorien ?? {};
  const gr = gruppen(m);
  return '<div class="chips">' + n.split(' · ').map((t) => {
    const k = t.replace(/ \d+ %$/, ''); const g = k === 'Wohnen' ? 'wohnen' : kat[k]?.[0];
    const f = g ? gr[g] : undefined;
    return `<span class="chip" title="${esc(f?.titel ?? '')}"><i style="background:${f?.farbe ?? NEUTRAL}"></i>${esc(t)}</span>`;
  }).join('') + '</div>';
}

export function titel(p: Record<string, unknown>): string {
  const a = String(p.adresse ?? '');
  return a && !a.startsWith('nahe ') ? a : a ? `Gebäude ${a}` : `Gebäude ${p.id}`;
}

/** Inspektor eines Gebäudes: Adresse, Nutzungen, Kennzahlen; mit Server die Haushalte und Tagesabläufe der Personen. */
export function gebaeudeKlick(karte: Karte, m: ModellMeta, info: (t: string, h: string) => void, ebenen: string[]) {
  for (const id of ebenen) karte.on('click', id, async (e: MapLayerMouseEvent) => {
    const p = e.features?.[0]?.properties as Record<string, unknown> | undefined; if (!p) return;
    const t = titel(p);
    const kopf = `${nutzungenHtml(m, p)}<table class="tab">
      <tr><td>Höhe</td><td>${Number(p.hoehe_m).toFixed(1)} m (${esc(HQ[String(p.hoehe_quelle)] ?? p.hoehe_quelle)}), ${p.geschosse} Geschoße</td></tr>
      <tr><td>Wohnungen</td><td>${p.wohnungen ?? 0}</td></tr><tr><td>Einwohner</td><td>${p.einwohner ?? 0}</td></tr></table>`;
    info(t, kopf + '<p class="klein">Haushalte werden geladen …</p>');
    const hh = await gebaeudeDetail(m.id, Number(p.id));
    if (hh === null) { info(t, kopf + '<p class="klein">Haushalte und Personen zeigt die App mit dem lokalen Server (stadtsim-server).</p>'); return; }
    const liste = hh.length ? hh.map((h) => `<div class="modell"><b>${esc(TYP[h.typ] ?? h.typ)}</b>, ${h.groesse} Pers.<div class="klein">${h.personen
      .map((x) => `<button type="button" class="person" data-person="${x.id}" title="Tagesablauf zeigen">${x.geschlecht === 2 ? '♀' : '♂'} ${x.alter}${ROLLE[x.rolle] ? ' (' + esc(ROLLE[x.rolle]) + ')' : ''}</button>`).join(' ')}</div></div>`).join('')
      : '<p class="klein">Keine Haushalte (Nichtwohngebäude oder leerstehend).</p>';
    const html = kopf + (hh.length ? `<h4>Haushalte (synthetisch)</h4>${liste}<p class="klein">Person anklicken: Tagesablauf mit Wegen und Routen.</p>` : liste);
    const zeigen = () => {
      info(t, html);
      document.querySelectorAll<HTMLButtonElement>('#inspektor button.person').forEach((bt) => (bt.onclick = async () => {
        const a = await personLaden(m.id, Number(bt.dataset.person));
        if (!a) { info(`Person ${bt.dataset.person}`, '<p class="klein">Kein Tagesablauf (Server ohne Verkehrsdaten).</p>'); return; }
        info(`Person ${bt.dataset.person}`, `<p><button type="button" class="zurueck">← ${esc(t)}</button></p>` + tagesablaufHtml(a));
        tagesablaufKarte(karte, a);
        document.querySelector<HTMLButtonElement>('#inspektor button.zurueck')!.onclick = () => { entfernen(karte, 'pers'); zeigen(); };
      }));
    };
    zeigen();
  });
}
