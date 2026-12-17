// Zuschaltbare Ebenen über jeder Ansicht: Gebäude (3D), Grenzen, Barrieren, Widmung.
import type { Map as Karte, MapLayerMouseEvent } from 'maplibre-gl';
import { modellPfad, absolut, type ModellMeta } from '../daten';
import { gebaeudeEbenen, gebaeudeKlick } from '../gebaeude';
import { WIDMUNG } from '../farben';
import { quelle, entfernen, unterBeschriftung, esc } from './basis';

export interface Overlay { id: string; titel: string; ebene: string; an: (karte: Karte, m: ModellMeta, info: (t: string, h: string) => void) => void; aus: (karte: Karte) => void }

const pm = (m: ModellMeta, datei: string) => 'pmtiles://' + absolut(modellPfad(m.id, datei));

export const OVERLAYS: Overlay[] = [
  {
    id: 'gebaeude', titel: 'Gebäude (3D)', ebene: 'gebaeude',
    an(karte, m, info) {
      karte.addSource('ov-geb', { type: 'vector', url: pm(m, 'gebaeude.pmtiles') });
      gebaeudeKlick(karte, m, info, gebaeudeEbenen(karte, m, 'ov-geb', 'ov-geb'));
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
