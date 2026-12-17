// Zuschaltbare Ebenen über jeder Ansicht: Gebäude (3D), Grenzen, Barrieren, Widmung.
import type { Map as Karte, MapLayerMouseEvent } from 'maplibre-gl';
import { modellPfad, absolut, gebaeudeDetail, type ModellMeta } from '../daten';
import { KAT, WIDMUNG } from '../farben';
import { quelle, entfernen, unterBeschriftung, esc } from './basis';
import { personLaden, tagesablaufHtml, tagesablaufKarte } from '../tagesablauf';

export interface Overlay { id: string; titel: string; ebene: string; an: (karte: Karte, m: ModellMeta, info: (t: string, h: string) => void) => void; aus: (karte: Karte) => void }

const pm = (m: ModellMeta, datei: string) => 'pmtiles://' + absolut(modellPfad(m.id, datei));
const NUTZFARBE = ['match', ['get', 'nutzung'], ...Object.entries(KAT).flatMap(([k, v]) => [k, v.farbe]), '#b8b8b8'];
const TYP: Record<string, string> = { allein: 'Alleinlebend', paar: 'Paar', paar_kinder: 'Paar mit Kindern', alleinerziehend: 'Alleinerziehend',
  mehrpersonen: 'Mehrpersonenhaushalt', anstalt: 'Anstalt (Heim)' };
const ROLLE: Record<string, string> = { elternteil: 'Elternteil', kind: 'Kind', partner: 'Partner/in', angehoerig: 'Angehörige/r', mitglied: 'Mitglied', allein: '', anstalt: '' };
const HQ: Record<string, string> = { gemessen: 'gemessen (Laserscan/Overture)', geschosse: 'aus Geschoßangabe', geschaetzt: 'aus der Grundfläche geschätzt', fehlt: 'unbekannt' };

export const OVERLAYS: Overlay[] = [
  {
    id: 'gebaeude', titel: 'Gebäude (3D)', ebene: 'gebaeude',
    an(karte, m, info) {
      karte.addSource('ov-geb', { type: 'vector', url: pm(m, 'gebaeude.pmtiles') });
      karte.addLayer({ id: 'ov-geb', type: 'fill-extrusion', source: 'ov-geb', 'source-layer': 'gebaeude', minzoom: 13,
        paint: { 'fill-extrusion-color': NUTZFARBE as never, 'fill-extrusion-height': ['coalesce', ['get', 'hoehe_m'], 3], 'fill-extrusion-opacity': 0.85 } });
      karte.on('click', 'ov-geb', async (e: MapLayerMouseEvent) => {
        const p = e.features?.[0]?.properties; if (!p) return;
        const kopf = `<table class="tab">
          <tr><td>Höhe</td><td>${Number(p.hoehe_m).toFixed(1)} m (${esc(HQ[p.hoehe_quelle] ?? p.hoehe_quelle)})</td></tr>
          <tr><td>Geschoße</td><td>${p.geschosse}</td></tr>
          <tr><td>Nutzung</td><td>${esc(KAT[p.nutzung]?.titel ?? (p.nutzung || '–'))}${p.bauform ? ', ' + esc(KAT[p.bauform]?.titel ?? p.bauform) : ''}</td></tr>
          <tr><td>Wohnungen</td><td>${p.wohnungen ?? 0}</td></tr><tr><td>Einwohner</td><td>${p.einwohner ?? 0}</td></tr></table>`;
        info(`Gebäude ${p.id}`, kopf + '<p class="klein">Haushalte werden geladen …</p>');
        const hh = await gebaeudeDetail(m.id, Number(p.id));
        if (hh === null) { info(`Gebäude ${p.id}`, kopf + '<p class="klein">Haushalte und Personen zeigt die App mit dem lokalen Server (stadtsim-server).</p>'); return; }
        const liste = hh.length ? hh.map((h) => `<div class="modell"><b>${esc(TYP[h.typ] ?? h.typ)}</b>, ${h.groesse} Pers.<div class="klein">${h.personen
          .map((x) => `<button type="button" class="person" data-person="${x.id}" title="Tagesablauf zeigen">${x.geschlecht === 2 ? '♀' : '♂'} ${x.alter}${ROLLE[x.rolle] ? ' (' + esc(ROLLE[x.rolle]) + ')' : ''}</button>`).join(' ')}</div></div>`).join('')
          : '<p class="klein">Keine Haushalte (Nichtwohngebäude oder leerstehend).</p>';
        const frei = Number(p.wohnungen ?? 0) - hh.filter((h) => h.typ !== 'anstalt').length;
        const gebaeudeHtml = kopf + `<h4>Haushalte (synthetisch)</h4>${liste}${frei > 0 ? `<p class="klein">${frei} Wohnung${frei > 1 ? 'en' : ''} leer oder Nebenwohnsitz.</p>` : ''}`
          + (hh.length ? '<p class="klein">Person anklicken: Tagesablauf mit Wegen und Routen.</p>' : '');
        const zeigen = () => {
          info(`Gebäude ${p.id}`, gebaeudeHtml);
          document.querySelectorAll<HTMLButtonElement>('#inspektor button.person').forEach((b) => (b.onclick = async () => {
            const a = await personLaden(m.id, Number(b.dataset.person));
            if (!a) { info(`Person ${b.dataset.person}`, '<p class="klein">Kein Tagesablauf (Server ohne Verkehrsdaten).</p>'); return; }
            info(`Person ${b.dataset.person}`, '<p><button type="button" class="zurueck">← Gebäude</button></p>' + tagesablaufHtml(a));
            tagesablaufKarte(karte, a);
            document.querySelector<HTMLButtonElement>('#inspektor button.zurueck')!.onclick = () => { entfernen(karte, 'pers'); zeigen(); };
          }));
        };
        zeigen();
      });
    },
    aus(karte) { entfernen(karte, 'ov-geb'); },
  },
  {
    id: 'grenzen', titel: 'Grenzen', ebene: 'grenzen',
    an(karte, m) {
      quelle(karte, 'ov-gr', { type: 'geojson', data: absolut(modellPfad(m.id, 'grenzen.geojson')) });
      karte.addLayer({ id: 'ov-gr-st', type: 'line', source: 'ov-gr', filter: ['==', ['get', 'kind'], 'stadtteil'], paint: { 'line-color': '#6a7682', 'line-width': 1, 'line-dasharray': [3, 3] } });
      karte.addLayer({ id: 'ov-gr-gem', type: 'line', source: 'ov-gr', filter: ['==', ['get', 'kind'], 'gemeinde'], paint: { 'line-color': '#53606d', 'line-width': 2 } });
      karte.addLayer({ id: 'ov-gr-name', type: 'symbol', source: 'ov-gr', filter: ['==', ['get', 'kind'], 'beschriftung'],
        layout: { 'text-field': ['get', 'name'], 'text-size': 12, 'text-font': ['Noto Sans Bold'] }, paint: { 'text-color': '#3b4550', 'text-halo-color': '#fff', 'text-halo-width': 1.5 } });
    },
    aus(karte) { entfernen(karte, 'ov-gr'); },
  },
  {
    id: 'barrieren', titel: 'Barrieren', ebene: 'barrieren',
    an(karte, m) {
      quelle(karte, 'ov-ba', { type: 'geojson', data: absolut(modellPfad(m.id, 'barrieren.geojson')) });
      karte.addLayer({ id: 'ov-ba', type: 'line', source: 'ov-ba', paint: {
        'line-color': ['match', ['get', 'kind'], 'river', '#4d5e6e', '#3d4249'],
        'line-width': ['match', ['get', 'kind'], 'river', 5, 'motorway', 3.5, 2], 'line-opacity': 0.7 } });
    },
    aus(karte) { entfernen(karte, 'ov-ba'); },
  },
  {
    id: 'widmung', titel: 'Flächenwidmung', ebene: 'widmung',
    an(karte, m, info) {
      karte.addSource('ov-wi', { type: 'vector', url: pm(m, 'widmung.pmtiles') });
      karte.addLayer({ id: 'ov-wi', type: 'fill', source: 'ov-wi', 'source-layer': 'widmung',
        paint: { 'fill-color': ['match', ['get', 'kat'], ...Object.entries(WIDMUNG).flatMap(([k, v]) => [k, v[1]]), '#ccc'] as never, 'fill-opacity': 0.5 } }, unterBeschriftung(karte));
      karte.on('click', 'ov-wi', (e: MapLayerMouseEvent) => {
        const p = e.features?.[0]?.properties; if (!p) return;
        info(WIDMUNG[p.kat]?.[0] ?? 'Widmung', `<p>${esc(p.w)}</p>${p.f ? `<p class="klein">${esc(p.f)}</p>` : ''}<p class="klein">Amtliche Flächenwidmung (nicht rechtsverbindlich).</p>`);
      });
    },
    aus(karte) { entfernen(karte, 'ov-wi'); },
  },
];
